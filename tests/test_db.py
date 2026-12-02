import sqlite3
import tempfile
import unittest
from pathlib import Path

import db


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "test.db"
        db.init_db(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_schema_has_only_players_rooms_and_matches(self):
        with db.session(self.path) as conn:
            tables = {
                row["name"]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
            }
        self.assertEqual(tables, {"players", "rooms", "matches"})

    def test_players_are_unique_case_insensitively(self):
        first = db.get_or_create_player("Alice", self.path)
        second = db.get_or_create_player("alice", self.path)
        other = db.get_or_create_player("Bob", self.path)
        self.assertEqual(first, second)
        self.assertNotEqual(first, other)

    def test_room_status_lifecycle(self):
        room_id = db.get_or_create_room("ABC12", self.path)
        self.assertEqual(db.get_or_create_room("ABC12", self.path), room_id)
        self.assertEqual([room["code"] for room in db.open_rooms(path=self.path)], ["ABC12"])
        db.set_room_status(room_id, "playing", self.path)
        self.assertEqual(db.open_rooms(path=self.path), [])
        db.set_room_status(room_id, "waiting", self.path)
        db.close_stale_rooms(self.path)
        self.assertEqual(db.open_rooms(path=self.path), [])
        with self.assertRaises(ValueError):
            db.set_room_status(room_id, "exploded", self.path)

    def test_record_match_and_stats(self):
        room_id = db.get_or_create_room("ROOM1", self.path)
        alice = db.get_or_create_player("Alice", self.path)
        bob = db.get_or_create_player("Bob", self.path)
        db.record_match(room_id, alice, bob, 5, 3, alice, path=self.path)
        db.record_match(room_id, alice, bob, 2, 5, bob, path=self.path)
        db.record_match(room_id, bob, alice, 1, 4, bob, forfeit=True, path=self.path)

        board = {row["name"]: row for row in db.leaderboard(path=self.path)}
        self.assertEqual((board["Bob"]["wins"], board["Bob"]["losses"], board["Bob"]["played"]), (2, 1, 3))
        self.assertEqual((board["Alice"]["wins"], board["Alice"]["losses"], board["Alice"]["played"]), (1, 2, 3))
        self.assertEqual(db.leaderboard(path=self.path)[0]["name"], "Bob")

        recent = db.recent_matches(path=self.path)
        self.assertEqual(len(recent), 3)
        self.assertEqual(recent[0]["winner"], "Bob")
        self.assertTrue(recent[0]["forfeit"])
        self.assertEqual(recent[0]["room"], "ROOM1")

    def test_record_match_rejects_outside_winner(self):
        room_id = db.get_or_create_room("ROOM2", self.path)
        alice = db.get_or_create_player("Alice", self.path)
        bob = db.get_or_create_player("Bob", self.path)
        carol = db.get_or_create_player("Carol", self.path)
        with self.assertRaises(ValueError):
            db.record_match(room_id, alice, bob, 5, 0, carol, path=self.path)

    def test_foreign_keys_are_enforced(self):
        alice = db.get_or_create_player("Alice", self.path)
        with self.assertRaises(sqlite3.IntegrityError):
            db.record_match(999, alice, alice, 5, 0, alice, path=self.path)


if __name__ == "__main__":
    unittest.main()
