import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.environ.get("PONG_DB", Path(__file__).resolve().with_name("pong.db")))

ROOM_STATUSES = ("waiting", "playing", "finished", "closed")
SLOTS = (("left", "left_player_id"), ("right", "right_player_id"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'playing', 'finished', 'closed')),
    left_player_id INTEGER REFERENCES players(id),
    right_player_id INTEGER REFERENCES players(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id INTEGER NOT NULL REFERENCES rooms(id),
    left_player_id INTEGER NOT NULL REFERENCES players(id),
    right_player_id INTEGER NOT NULL REFERENCES players(id),
    left_score INTEGER NOT NULL CHECK (left_score >= 0),
    right_score INTEGER NOT NULL CHECK (right_score >= 0),
    winner_id INTEGER NOT NULL REFERENCES players(id),
    forfeit INTEGER NOT NULL DEFAULT 0,
    finished_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_matches_left_player ON matches(left_player_id);
CREATE INDEX IF NOT EXISTS idx_matches_right_player ON matches(right_player_id);
CREATE INDEX IF NOT EXISTS idx_matches_winner ON matches(winner_id);
"""


class RoomError(Exception):
    pass


class RoomExistsError(RoomError):
    pass


class RoomNotFoundError(RoomError):
    pass


class RoomFullError(RoomError):
    pass


class AlreadyInRoomError(RoomError):
    pass


def connect(path=None):
    conn = sqlite3.connect(str(path or DB_PATH), timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(path=None):
    conn = connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


@contextmanager
def reader(path=None):
    conn = connect(path)
    try:
        yield conn
    finally:
        conn.close()


def init_db(path=None):
    with reader(path) as conn:
        conn.executescript(SCHEMA)


def _player_id(conn, name):
    conn.execute("INSERT OR IGNORE INTO players (name) VALUES (?)", (name,))
    return conn.execute("SELECT id FROM players WHERE name = ?", (name,)).fetchone()["id"]


def _room(conn, code):
    return conn.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()


def get_room(code, path=None):
    with reader(path) as conn:
        row = conn.execute(
            """
            SELECT r.id AS id, r.code AS code, r.status AS status,
                   lp.name AS left_player, rp.name AS right_player
            FROM rooms r
            LEFT JOIN players lp ON lp.id = r.left_player_id
            LEFT JOIN players rp ON rp.id = r.right_player_id
            WHERE r.code = ?
            """,
            (code,),
        ).fetchone()
        return dict(row) if row is not None else None


def _sql_limit(limit):
    return -1 if limit is None else limit


def get_or_create_player(name, path=None):
    with transaction(path) as conn:
        return _player_id(conn, name)


def create_room(code, path=None):
    with transaction(path) as conn:
        room = _room(conn, code)
        if room is None:
            return conn.execute("INSERT INTO rooms (code) VALUES (?)", (code,)).lastrowid
        if room["status"] != "closed":
            raise RoomExistsError(f"Room {code} already exists")
        conn.execute(
            "UPDATE rooms SET status = 'waiting', left_player_id = NULL, right_player_id = NULL, "
            "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (room["id"],),
        )
        return room["id"]


def join_room(code, player_name, path=None, side=None):
    slots = [slot for slot in SLOTS if side is None or slot[0] == side]
    if not slots:
        raise ValueError(f"unknown side: {side!r}")
    with transaction(path) as conn:
        room = _room(conn, code)
        if room is None or room["status"] == "closed":
            raise RoomNotFoundError(f"Room {code} does not exist")
        player_id = _player_id(conn, player_name)
        if player_id in (room["left_player_id"], room["right_player_id"]):
            raise AlreadyInRoomError(f"{player_name} is already in room {code}")
        for side, column in slots:
            if room[column] is None:
                conn.execute(
                    f"UPDATE rooms SET {column} = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (player_id, room["id"]),
                )
                return {"room_id": room["id"], "player_id": player_id, "side": side}
        raise RoomFullError(f"Room {code} is full")


def leave_room(room_id, player_id, path=None):
    with transaction(path) as conn:
        room = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if room is None:
            raise RoomNotFoundError(f"Room {room_id} does not exist")
        for _, column in SLOTS:
            if room[column] == player_id:
                conn.execute(f"UPDATE rooms SET {column} = NULL WHERE id = ?", (room_id,))
        remaining = conn.execute(
            "SELECT left_player_id, right_player_id FROM rooms WHERE id = ?", (room_id,)
        ).fetchone()
        status = "closed" if remaining[0] is None and remaining[1] is None else "waiting"
        conn.execute(
            "UPDATE rooms SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, room_id),
        )
        return status


def set_room_status(room_id, status, path=None):
    if status not in ROOM_STATUSES:
        raise ValueError(f"invalid room status: {status!r}")
    with transaction(path) as conn:
        conn.execute(
            "UPDATE rooms SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, room_id),
        )


def close_stale_rooms(path=None):
    with transaction(path) as conn:
        conn.execute(
            "UPDATE rooms SET status = 'closed', left_player_id = NULL, right_player_id = NULL, "
            "updated_at = CURRENT_TIMESTAMP WHERE status != 'closed'"
        )


def save_match(
    room_id,
    left_player_id,
    right_player_id,
    left_score,
    right_score,
    winner_id,
    forfeit=False,
    path=None,
):
    if left_player_id == right_player_id:
        raise ValueError("a match needs two different players")
    if winner_id not in (left_player_id, right_player_id):
        raise ValueError("winner must be one of the players")
    with transaction(path) as conn:
        return conn.execute(
            "INSERT INTO matches "
            "(room_id, left_player_id, right_player_id, left_score, right_score, winner_id, forfeit) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (room_id, left_player_id, right_player_id, left_score, right_score, winner_id, int(forfeit)),
        ).lastrowid


def get_leaderboard(limit=10, path=None):
    with reader(path) as conn:
        rows = conn.execute(
            """
            SELECT
                p.name AS name,
                SUM(CASE WHEN m.winner_id = p.id THEN 1 ELSE 0 END) AS wins,
                SUM(CASE WHEN m.winner_id != p.id THEN 1 ELSE 0 END) AS losses,
                COUNT(m.id) AS played,
                SUM(CASE WHEN m.left_player_id = p.id THEN m.left_score ELSE m.right_score END) AS points_for,
                SUM(CASE WHEN m.left_player_id = p.id THEN m.right_score ELSE m.left_score END) AS points_against
            FROM players p
            JOIN matches m ON m.left_player_id = p.id OR m.right_player_id = p.id
            GROUP BY p.id
            ORDER BY wins DESC, losses ASC, points_for - points_against DESC, p.name ASC
            LIMIT ?
            """,
            (_sql_limit(limit),),
        ).fetchall()
        return [dict(row) for row in rows]


def open_rooms(limit=10, path=None):
    with reader(path) as conn:
        rows = conn.execute(
            """
            SELECT r.code AS code, COALESCE(lp.name, rp.name) AS waiting_player, r.updated_at AS updated_at
            FROM rooms r
            LEFT JOIN players lp ON lp.id = r.left_player_id
            LEFT JOIN players rp ON rp.id = r.right_player_id
            WHERE r.status = 'waiting'
              AND (r.left_player_id IS NULL) != (r.right_player_id IS NULL)
            ORDER BY r.updated_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]


def recent_matches(limit=10, player=None, path=None):
    with reader(path) as conn:
        rows = conn.execute(
            """
            SELECT
                m.id AS id,
                r.code AS room,
                lp.name AS left_player,
                m.left_score AS left_score,
                m.right_score AS right_score,
                rp.name AS right_player,
                wp.name AS winner,
                m.forfeit AS forfeit,
                m.finished_at AS finished_at
            FROM matches m
            JOIN rooms r ON r.id = m.room_id
            JOIN players lp ON lp.id = m.left_player_id
            JOIN players rp ON rp.id = m.right_player_id
            JOIN players wp ON wp.id = m.winner_id
            WHERE ? IS NULL OR lp.name = ? OR rp.name = ?
            ORDER BY m.id DESC
            LIMIT ?
            """,
            (player, player, player, _sql_limit(limit)),
        ).fetchall()
        return [dict(row, forfeit=bool(row["forfeit"])) for row in rows]
