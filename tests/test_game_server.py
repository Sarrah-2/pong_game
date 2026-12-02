import asyncio
import json
import os
import statistics

import pytest
import websockets

import db
import game
import game_server

ROOM = "GAME"


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.create_room(ROOM)


ACTIVE = ("countdown", "playing")


def run_with_server(scenario, **options):
    async def main():
        server, ws_server = await game_server.start("127.0.0.1", 0, **options)
        port = next(iter(ws_server.sockets)).getsockname()[1]
        try:
            return await asyncio.wait_for(scenario(server, f"ws://127.0.0.1:{port}"), timeout=15)
        finally:
            ws_server.close()
            await ws_server.wait_closed()

    return asyncio.run(main())


async def connect(url, name, room=ROOM):
    ws = await websockets.connect(f"{url}/?name={name}&room={room}", max_queue=None)
    return ws, json.loads(await ws.recv())


async def next_state(ws, predicate=lambda state: True):
    while True:
        message = json.loads(await ws.recv())
        if message["type"] == "state" and predicate(message):
            return message


async def start_match(url):
    left, _ = await connect(url, "Alice")
    right, _ = await connect(url, "Bob")
    await left.send(json.dumps({"input": "ready"}))
    await right.send(json.dumps({"input": "ready"}))
    state = await next_state(left, lambda s: s["status"] in ACTIVE)
    return left, right, state


def test_rates_and_port():
    assert game_server.TICK_RATE == 60
    assert game_server.BROADCAST_RATE == 30
    if "PONG_PORT" not in os.environ:
        assert game_server.PORT == 8765


def test_first_player_is_left_second_is_right_third_is_rejected():
    async def scenario(server, url):
        alice, welcome_a = await connect(url, "Alice")
        bob, welcome_b = await connect(url, "Bob")
        carol, rejected = await connect(url, "Carol")
        assert welcome_a["side"] == game.LEFT
        assert welcome_a["winning_score"] == 7
        assert welcome_b["side"] == game.RIGHT
        assert rejected == {"type": "error", "message": f"Room {ROOM} is full"}
        assert set(server.rooms) == {ROOM}
        assert {side: seat.name for side, seat in server.rooms[ROOM].seats.items()} == {"left": "Alice", "right": "Bob"}
        for ws in (alice, bob, carol):
            await ws.close()

    run_with_server(scenario)


def test_left_seat_is_reused_after_first_player_leaves():
    async def scenario(server, url):
        alice, _ = await connect(url, "Alice")
        bob, _ = await connect(url, "Bob")
        await alice.close()
        await next_state(bob, lambda s: s["players"]["left"] is None)
        carol, welcome = await connect(url, "Carol")
        assert welcome["side"] == game.LEFT
        await bob.close()
        await carol.close()

    run_with_server(scenario)


def test_unknown_room_and_bad_names_are_rejected():
    async def scenario(server, url):
        ws, message = await connect(url, "Alice", room="NOPE")
        assert message == {"type": "error", "message": "Room NOPE does not exist"}
        ws, message = await connect(url, "%3Cbad%3E")
        assert message == {"type": "error", "message": "Invalid player name"}
        assert server.rooms == {}

    run_with_server(scenario)


def test_up_and_down_input_moves_the_right_paddles():
    async def scenario(server, url):
        left, right, state = await start_match(url)
        start_y = state["game"]["paddles"]["left"]["y"]
        await left.send(json.dumps({"input": "up"}))
        await right.send(json.dumps({"input": "down"}))
        await left.send(json.dumps({"input": "teleport"}))
        await left.send("not json")
        moved = await next_state(
            left,
            lambda s: s["game"]["paddles"]["left"]["y"] < start_y - 30 and s["game"]["paddles"]["right"]["y"] > start_y + 30,
        )
        assert moved["status"] in ACTIVE
        await left.send(json.dumps({"input": "none"}))
        await asyncio.sleep(0.1)
        stopped = server.rooms[ROOM].game.left.y
        await asyncio.sleep(0.1)
        assert server.rooms[ROOM].game.left.y == stopped
        await left.close()
        await right.close()

    run_with_server(scenario)


def test_server_ticks_at_60_and_broadcasts_at_30_per_second():
    async def scenario(server, url):
        left, right, _ = await start_match(url)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 1.0
        states = []
        while loop.time() < deadline:
            states.append(await next_state(left))
        assert all(s["status"] == "countdown" for s in states)
        timers = [s["game"]["countdown"] for s in states]
        deltas = [a - b for a, b in zip(timers, timers[1:])]
        assert 24 <= len(states) <= 36
        assert statistics.median(deltas) == pytest.approx(2 / 60, abs=0.006)
        assert timers[0] - timers[-1] == pytest.approx(len(deltas) * 2 / 60, abs=0.15)
        await left.close()
        await right.close()

    run_with_server(scenario)


def test_both_players_receive_the_same_state():
    async def scenario(server, url):
        left, right, _ = await start_match(url)
        a = await next_state(left)
        b = await next_state(right, lambda s: s["status"] in ACTIVE and s["game"]["countdown"] <= a["game"]["countdown"])
        assert b["game"]["countdown"] == a["game"]["countdown"]
        assert b == a
        await left.close()
        await right.close()

    run_with_server(scenario)


def test_leaving_mid_match_forfeits_and_saves_result():
    async def scenario(server, url):
        left, right, _ = await start_match(url)
        await right.close()
        final = await next_state(left, lambda s: s["status"] == "waiting" and s["game"]["winner"])
        assert final["game"]["winner"] == game.LEFT
        assert final["game"]["forfeited"] is True
        await left.close()
        for _ in range(50):
            if ROOM not in server.rooms:
                break
            await asyncio.sleep(0.02)
        assert ROOM not in server.rooms

    run_with_server(scenario)
    [match] = db.recent_matches()
    assert (match["left_player"], match["right_player"], match["winner"], match["forfeit"]) == ("Alice", "Bob", "Alice", True)
    assert db.get_room(ROOM)["status"] == "closed"


def test_match_starts_with_three_second_countdown_to_seven():
    async def scenario(server, url):
        left, right, state = await start_match(url)
        assert state["status"] == "countdown"
        assert state["game"]["countdown"] == pytest.approx(3.0, abs=0.1)
        assert state["game"]["winning_score"] == 7
        assert state["game"]["ball"] == {"x": game.BALL_START_X, "y": game.BALL_START_Y}
        live = await next_state(left, lambda s: s["status"] == "playing")
        assert live["game"]["countdown"] == 0
        await left.close()
        await right.close()

    run_with_server(scenario)


def test_winner_rematch_and_results_are_saved(monkeypatch):
    monkeypatch.setattr(game_server, "random_serve_angle", lambda: 0.0)

    async def play_to_finish(left, right):
        await left.send(json.dumps({"input": "up"}))
        await right.send(json.dumps({"input": "up"}))
        return await next_state(left, lambda s: s["status"] == "finished")

    async def scenario(server, url):
        left, right, _ = await start_match(url)
        first = await play_to_finish(left, right)
        winner = first["game"]["winner"]
        assert winner in (game.LEFT, game.RIGHT)
        assert first["game"]["paddles"][winner]["score"] == 1
        assert first["players"]["left"]["ready"] is False
        assert len(db.recent_matches()) == 1

        await next_state(right, lambda s: s["status"] == "finished")
        await left.send(json.dumps({"input": "ready"}))
        waiting = await next_state(right, lambda s: s["players"]["left"]["ready"])
        assert waiting["status"] == "finished"
        await left.send(json.dumps({"input": "up"}))
        await asyncio.sleep(0.1)
        assert server.rooms[ROOM].status() == "finished"

        await right.send(json.dumps({"input": "ready"}))
        rematch = await next_state(left, lambda s: s["status"] == "countdown")
        assert rematch["game"]["paddles"]["left"]["score"] == 0
        assert rematch["game"]["paddles"]["right"]["score"] == 0
        assert rematch["game"]["winner"] is None

        second = await play_to_finish(left, right)
        assert second["game"]["winner"] in (game.LEFT, game.RIGHT)
        await left.close()
        await right.close()
        return first, second

    first, second = run_with_server(scenario, winning_score=1, countdown=0.2)
    matches = list(reversed(db.recent_matches()))
    assert len(matches) == 2
    for saved, state in zip(matches, (first, second)):
        names = {"left": "Alice", "right": "Bob"}
        assert (saved["left_player"], saved["right_player"]) == ("Alice", "Bob")
        assert saved["winner"] == names[state["game"]["winner"]]
        assert (saved["left_score"], saved["right_score"]) == (
            state["game"]["paddles"]["left"]["score"],
            state["game"]["paddles"]["right"]["score"],
        )
        assert saved["forfeit"] is False
    board = {row["name"]: row for row in db.get_leaderboard()}
    assert sum(row["wins"] for row in board.values()) == 2
    assert board["Alice"]["played"] == board["Bob"]["played"] == 2
