import asyncio
import json
import logging
import os
import random
from urllib.parse import parse_qs, urlparse

import websockets

import db
import game
from protocol import DIRECTIONS, INPUT_READY, normalize_name, normalize_room

HOST = os.environ.get("PONG_HOST", "localhost")
PORT = int(os.environ.get("PONG_PORT", "8765"))
TICK_RATE = 60
BROADCAST_RATE = 30
TICK = 1 / TICK_RATE
TICKS_PER_BROADCAST = TICK_RATE // BROADCAST_RATE
MAX_LAG = 0.25
MAX_MESSAGE_SIZE = 256
PING_INTERVAL = 5
PING_TIMEOUT = 5

POLICY_VIOLATION = 1008
TRY_AGAIN_LATER = 1013

log = logging.getLogger("pong.game_server")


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
        self.cancelled = False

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

    def status(self):
        if self.running:
            return "countdown" if self.game.countdown > 0 else "playing"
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
            "game": game.to_dict(self.game) if self.game is not None else None,
        }


class GameServer:
    def __init__(self, winning_score=game.WINNING_SCORE, countdown=game.COUNTDOWN_SECONDS):
        self.rooms = {}
        self.winning_score = winning_score
        self.countdown = countdown

    def broadcast(self, room):
        message = json.dumps(room.snapshot())
        websockets.broadcast([seat.websocket for seat in room.seats.values()], message)

    async def handler(self, websocket):
        name, code, error = parse_join(request_path(websocket))
        if error:
            await reject(websocket, POLICY_VIOLATION, error)
            return
        room = self.rooms.get(code)
        side = room.free_side() if room is not None else game.LEFT
        if side is None:
            await reject(websocket, TRY_AGAIN_LATER, f"Room {code} is full")
            return
        try:
            joined = db.join_room(code, name, side=side)
        except db.RoomFullError as exc:
            await reject(websocket, TRY_AGAIN_LATER, str(exc))
            return
        except db.RoomError as exc:
            await reject(websocket, POLICY_VIOLATION, str(exc))
            return
        if room is None:
            room = Room(code, joined["room_id"])
            self.rooms[code] = room
        elif not room.running:
            room.game = None
        room.seats[side] = Seat(websocket, joined["player_id"], name)
        log.info("%s joined room %s as %s", name, code, side)

        try:
            await websocket.send(
                json.dumps(
                    {
                        "type": "welcome",
                        "side": side,
                        "room": code,
                        "config": game.config(),
                        "winning_score": self.winning_score,
                    }
                )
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
            room.game = game.set_direction(room.game, side, DIRECTIONS[key])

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
        room.game = game.new_game(
            winning_score=self.winning_score,
            serve_direction=random.choice((-1, 1)),
            countdown=self.countdown,
        )
        room.match_players = {side: seat.player_id for side, seat in room.seats.items()}
        room.cancelled = False
        db.set_room_status(room.room_id, "playing")
        room.task = asyncio.create_task(self.run_match(room))
        log.info("match started in room %s", room.code)

    async def run_match(self, room):
        loop = asyncio.get_running_loop()
        next_tick = loop.time()
        ticks = 0
        try:
            self.broadcast(room)
            while not room.game.is_over and not room.cancelled:
                room.game = game.step(room.game, TICK, random_serve_angle())
                ticks += 1
                if ticks % TICKS_PER_BROADCAST == 0:
                    self.broadcast(room)
                next_tick += TICK
                now = loop.time()
                if now - next_tick > MAX_LAG:
                    next_tick = now
                await asyncio.sleep(max(0.0, next_tick - now))
            if room.cancelled:
                room.game = None
                log.info("match cancelled in room %s before it started", room.code)
            else:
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
        match_id = db.save_match(
            room.room_id,
            players[game.LEFT],
            players[game.RIGHT],
            match.left_score,
            match.right_score,
            players[match.winner],
            forfeit=match.forfeited,
        )
        log.info(
            "match %s saved for room %s: %s-%s, %s won%s",
            match_id,
            room.code,
            match.left_score,
            match.right_score,
            match.winner,
            " by forfeit" if match.forfeited else "",
        )

    def leave(self, room, side):
        seat = room.seats.pop(side, None)
        if seat is None:
            return
        log.info("%s left room %s", seat.name, room.code)
        db.leave_room(room.room_id, seat.player_id)
        for remaining in room.seats.values():
            remaining.ready = False
        result = self.end_match_for(room, side)
        self.notify_opponent_left(room, seat, side, result)
        if room.running:
            return
        if room.is_empty:
            self.close_room(room)
        else:
            self.broadcast(room)

    def end_match_for(self, room, side):
        if not room.running or room.game.is_over:
            return "none"
        if room.cancelled or room.game.countdown > 0:
            room.cancelled = True
            return "cancelled"
        room.game = game.forfeit(room.game, side)
        return "forfeit"

    def notify_opponent_left(self, room, seat, side, result):
        if room.is_empty:
            return
        log.info("telling room %s that %s left (%s)", room.code, seat.name, result)
        message = json.dumps({"type": "opponent_left", "name": seat.name, "side": side, "result": result})
        websockets.broadcast([remaining.websocket for remaining in room.seats.values()], message)

    def close_room(self, room):
        if self.rooms.get(room.code) is room:
            del self.rooms[room.code]
        db.set_room_status(room.room_id, "closed")
        log.info("room %s closed", room.code)


def random_serve_angle():
    return random.uniform(-game.MAX_SERVE_ANGLE, game.MAX_SERVE_ANGLE)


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


async def start(host=HOST, port=PORT, **options):
    server = GameServer(**options)
    ws_server = await websockets.serve(
        server.handler,
        host,
        port,
        max_size=MAX_MESSAGE_SIZE,
        ping_interval=PING_INTERVAL,
        ping_timeout=PING_TIMEOUT,
    )
    return server, ws_server


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    db.init_db()
    db.close_stale_rooms()
    _, ws_server = await start()
    log.info("game server listening on ws://%s:%s (%s ticks/s, %s updates/s)", HOST, PORT, TICK_RATE, BROADCAST_RATE)
    try:
        await asyncio.Future()
    finally:
        ws_server.close()
        await ws_server.wait_closed()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
