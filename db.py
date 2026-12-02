import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.environ.get("PONG_DB", Path(__file__).resolve().with_name("pong.db")))

ROOM_STATUSES = ("waiting", "playing", "finished", "closed")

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
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id INTEGER NOT NULL REFERENCES rooms(id),
    left_player_id INTEGER NOT NULL REFERENCES players(id),
    right_player_id INTEGER NOT NULL REFERENCES players(id),
    left_score INTEGER NOT NULL,
    right_score INTEGER NOT NULL,
    winner_id INTEGER NOT NULL REFERENCES players(id),
    forfeit INTEGER NOT NULL DEFAULT 0,
    finished_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_matches_left_player ON matches(left_player_id);
CREATE INDEX IF NOT EXISTS idx_matches_right_player ON matches(right_player_id);
CREATE INDEX IF NOT EXISTS idx_matches_winner ON matches(winner_id);
"""


def connect(path=None):
    conn = sqlite3.connect(str(path or DB_PATH), timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def session(path=None):
    conn = connect(path)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(path=None):
    with session(path) as conn:
        conn.executescript(SCHEMA)


def get_or_create_player(name, path=None):
    with session(path) as conn:
        conn.execute("INSERT OR IGNORE INTO players (name) VALUES (?)", (name,))
        row = conn.execute("SELECT id FROM players WHERE name = ?", (name,)).fetchone()
        return row["id"]


def get_or_create_room(code, path=None):
    with session(path) as conn:
        conn.execute("INSERT OR IGNORE INTO rooms (code) VALUES (?)", (code,))
        row = conn.execute("SELECT id FROM rooms WHERE code = ?", (code,)).fetchone()
        return row["id"]


def set_room_status(room_id, status, path=None):
    if status not in ROOM_STATUSES:
        raise ValueError(f"invalid room status: {status!r}")
    with session(path) as conn:
        conn.execute(
            "UPDATE rooms SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, room_id),
        )


def close_stale_rooms(path=None):
    with session(path) as conn:
        conn.execute(
            "UPDATE rooms SET status = 'closed', updated_at = CURRENT_TIMESTAMP "
            "WHERE status IN ('waiting', 'playing', 'finished')"
        )


def record_match(
    room_id,
    left_player_id,
    right_player_id,
    left_score,
    right_score,
    winner_id,
    forfeit=False,
    path=None,
):
    if winner_id not in (left_player_id, right_player_id):
        raise ValueError("winner must be one of the players")
    with session(path) as conn:
        cursor = conn.execute(
            "INSERT INTO matches "
            "(room_id, left_player_id, right_player_id, left_score, right_score, winner_id, forfeit) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (room_id, left_player_id, right_player_id, left_score, right_score, winner_id, int(forfeit)),
        )
        return cursor.lastrowid


def open_rooms(limit=10, path=None):
    with session(path) as conn:
        rows = conn.execute(
            "SELECT code, status, updated_at FROM rooms "
            "WHERE status = 'waiting' ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]


def leaderboard(limit=10, path=None):
    with session(path) as conn:
        rows = conn.execute(
            """
            SELECT
                p.name AS name,
                COUNT(m.id) AS played,
                SUM(CASE WHEN m.winner_id = p.id THEN 1 ELSE 0 END) AS wins,
                SUM(CASE WHEN m.winner_id != p.id THEN 1 ELSE 0 END) AS losses
            FROM players p
            JOIN matches m ON m.left_player_id = p.id OR m.right_player_id = p.id
            GROUP BY p.id
            ORDER BY wins DESC, losses ASC, p.name ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]


def recent_matches(limit=10, path=None):
    with session(path) as conn:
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
            ORDER BY m.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row, forfeit=bool(row["forfeit"])) for row in rows]
