import asyncio
import json
import logging
import os
from urllib.parse import parse_qs, urlparse

import websockets

import db
import game
from protocol import DIRECTIONS, INPUT_READY, normalize_name, normalize_room

HOST = os.environ.get("PONG_HOST", "localhost")
PORT = int(os.environ.get("PONG_PORT", "8765"))
TICK_RATE = 60
TICK = 1 / TICK_RATE
MAX_MESSAGE_SIZE = 256

POLICY_VIOLATION = 1008
TRY_AGAIN_LATER = 1013

log = logging.getLogger("pong.server")


class Seat:
    def __init__(self, websocket, player_id, name):
        self.websocket = websocket
        self.player_id = player_id
        self.name = name
        self.ready = False


class Room:
    def __init__(self, code, room_id):
        self.code = code
        self.room_id = room_id
        self.seats = {}
        self.game = None
        self.match_players = None
        self.task = None

    @property
    def running(self):
        return self.task is not None and not self.task.done()

    @property
    def is_empty(self):
        return not self.seats

    def free_side(self):
        for side in game.SIDES:
            if side not in self.seats:
                return side
        return None

    def has_name(self, name):
        return any(seat.name.lower() == name.lower() for seat in self.seats.values())

    def status(self):
        if self.running:
            return "playing"
        if len(self.seats) < 2:
            return "waiting"
        if self.game is not None and self.game.is_over:
            return "finished"
        return "ready_check"

    def snapshot(self):
        return {
            "type": "state",
            "room": self.code,
            "status": self.status(),
            "players": {
                side: (
                    {"name": self.seats[side].name, "ready": self.seats[side].ready}
                    if side in self.seats
                    else None
                )
                for side in game.SIDES
            },
            "game": self.game.to_dict() if self.game is not None else None,
        }


class PongServer:
    def __init__(self):
        self.rooms = {}

    def broadcast(self, room):
        message = json.dumps(room.snapshot())
        websockets.broadcast([seat.websocket for seat in room.seats.values()], message)

    async def handler(self, websocket):
        name, code, error = parse_join(request_path(websocket))
        if error:
            await reject(websocket, POLICY_VIOLATION, error)
            return
        room = self.rooms.get(code)
        if room is not None and room.has_name(name):
            await reject(websocket, POLICY_VIOLATION, f"{name} is already in room {code}")
            return
        if room is not None and room.free_side() is None:
            await reject(websocket, TRY_AGAIN_LATER, f"Room {code} is full")
            return

        player_id = db.get_or_create_player(name)
        if room is None:
            room = Room(code, db.get_or_create_room(code))
            self.rooms[code] = room
            db.set_room_status(room.room_id, "waiting")
        side = room.free_side()
        room.seats[side] = Seat(websocket, player_id, name)
        log.info("%s joined room %s as %s", name, code, side)

        try:
            await websocket.send(
                json.dumps({"type": "welcome", "side": side, "room": code, "config": game.config()})
            )
            self.broadcast(room)
            async for message in websocket:
                self.handle_input(room, side, message)
        except websockets.ConnectionClosed:
            pass
        finally:
            self.leave(room, side)

    def handle_input(self, room, side, message):
        try:
            data = json.loads(message)
        except (TypeError, ValueError):
            return
        if not isinstance(data, dict):
            return
        key = data.get("input")
        if key == INPUT_READY:
            self.mark_ready(room, side)
        elif key in DIRECTIONS and room.running:
            room.game.set_direction(side, DIRECTIONS[key])

    def mark_ready(self, room, side):
        if room.running or side not in room.seats:
            return
        room.seats[side].ready = True
        if len(room.seats) == 2 and all(seat.ready for seat in room.seats.values()):
            self.start_match(room)
        else:
            self.broadcast(room)

    def start_match(self, room):
        for seat in room.seats.values():
            seat.ready = False
        room.game = game.PongGame()
        room.match_players = {side: seat.player_id for side, seat in room.seats.items()}
        db.set_room_status(room.room_id, "playing")
        room.task = asyncio.create_task(self.run_match(room))
        log.info("match started in room %s", room.code)

    async def run_match(self, room):
        loop = asyncio.get_running_loop()
        match = room.game
        next_tick = loop.time()
        try:
            while not match.is_over:
                match.step(TICK)
                self.broadcast(room)
                next_tick += TICK
                await asyncio.sleep(max(0.0, next_tick - loop.time()))
            self.finish_match(room)
        except Exception:
            log.exception("match loop crashed in room %s", room.code)
        finally:
            room.task = None
            if room.is_empty:
                self.close_room(room)
            else:
                db.set_room_status(room.room_id, "finished" if len(room.seats) == 2 else "waiting")
                self.broadcast(room)

    def finish_match(self, room):
        match = room.game
        players = room.match_players
        match_id = db.record_match(
            room.room_id,
            players[game.LEFT],
            players[game.RIGHT],
            match.score(game.LEFT),
            match.score(game.RIGHT),
            players[match.winner],
            forfeit=match.forfeited,
        )
        log.info("match %s finished in room %s, %s won", match_id, room.code, match.winner)

    def leave(self, room, side):
        seat = room.seats.pop(side, None)
        if seat is None:
            return
        log.info("%s left room %s", seat.name, room.code)
        for remaining in room.seats.values():
            remaining.ready = False
        if room.running:
            room.game.forfeit(side)
            return
        if room.is_empty:
            self.close_room(room)
        else:
            db.set_room_status(room.room_id, "waiting")
            self.broadcast(room)

    def close_room(self, room):
        if self.rooms.get(room.code) is room:
            del self.rooms[room.code]
        db.set_room_status(room.room_id, "closed")
        log.info("room %s closed", room.code)


def request_path(websocket):
    request = getattr(websocket, "request", None)
    if request is not None:
        return request.path
    return getattr(websocket, "path", "") or ""


def parse_join(path):
    query = parse_qs(urlparse(path).query)
    name = normalize_name(query.get("name", [""])[0])
    code = normalize_room(query.get("room", [""])[0])
    if name is None:
        return None, None, "Invalid player name"
    if code is None:
        return None, None, "Invalid room code"
    return name, code, None


async def reject(websocket, code, reason):
    try:
        await websocket.send(json.dumps({"type": "error", "message": reason}))
    finally:
        await websocket.close(code, reason)


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    db.init_db()
    db.close_stale_rooms()
    server = PongServer()
    async with websockets.serve(server.handler, HOST, PORT, max_size=MAX_MESSAGE_SIZE):
        log.info("pong server listening on ws://%s:%s", HOST, PORT)
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
