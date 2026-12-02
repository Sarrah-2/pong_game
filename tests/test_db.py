import sqlite3
import tempfile
import unittest
from pathlib import Path

import db


class DatabaseTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "test.db"
        db.init_db(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def room_row(self, code):
        with db.reader(self.path) as conn:
            return dict(conn.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone())


class SchemaTest(DatabaseTestCase):
    def test_schema_has_only_players_rooms_and_matches(self):
        with db.reader(self.path) as conn:
            tables = {
                row["name"]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
            }
        self.assertEqual(tables, {"players", "rooms", "matches"})

    def test_init_db_is_idempotent(self):
        db.init_db(self.path)
        db.init_db(self.path)

    def test_players_are_unique_case_insensitively(self):
        first = db.get_or_create_player("Alice", self.path)
        self.assertEqual(db.get_or_create_player("alice", self.path), first)
        self.assertNotEqual(db.get_or_create_player("Bob", self.path), first)


class CreateRoomTest(DatabaseTestCase):
    def test_create_room_starts_waiting_and_empty(self):
        room_id = db.create_room("ABC12", self.path)
        row = self.room_row("ABC12")
        self.assertEqual(row["id"], room_id)
        self.assertEqual(row["status"], "waiting")
        self.assertIsNone(row["left_player_id"])
        self.assertIsNone(row["right_player_id"])

    def test_create_room_rejects_active_duplicate(self):
        db.create_room("ABC12", self.path)
        with self.assertRaises(db.RoomExistsError):
            db.create_room("ABC12", self.path)

    def test_create_room_reopens_closed_room_with_same_id(self):
        room_id = db.create_room("ABC12", self.path)
        joined = db.join_room("ABC12", "Alice", self.path)
        db.leave_room(room_id, joined["player_id"], self.path)
        self.assertEqual(self.room_row("ABC12")["status"], "closed")
        self.assertEqual(db.create_room("ABC12", self.path), room_id)
        self.assertEqual(self.room_row("ABC12")["status"], "waiting")


class JoinRoomTest(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.room_id = db.create_room("ROOM1", self.path)

    def test_first_two_players_get_left_then_right(self):
        alice = db.join_room("ROOM1", "Alice", self.path)
        bob = db.join_room("ROOM1", "Bob", self.path)
        self.assertEqual((alice["side"], bob["side"]), ("left", "right"))
        self.assertEqual(alice["room_id"], self.room_id)
        row = self.room_row("ROOM1")
        self.assertEqual((row["left_player_id"], row["right_player_id"]), (alice["player_id"], bob["player_id"]))

    def test_join_specific_side(self):
        bob = db.join_room("ROOM1", "Bob", self.path, side="right")
        self.assertEqual(bob["side"], "right")
        with self.assertRaises(db.RoomFullError):
            db.join_room("ROOM1", "Carol", self.path, side="right")
        self.assertEqual(db.join_room("ROOM1", "Alice", self.path, side="left")["side"], "left")
        with self.assertRaises(ValueError):
            db.join_room("ROOM1", "Dan", self.path, side="middle")

    def test_third_player_is_rejected(self):
        db.join_room("ROOM1", "Alice", self.path)
        db.join_room("ROOM1", "Bob", self.path)
        with self.assertRaises(db.RoomFullError):
            db.join_room("ROOM1", "Carol", self.path)

    def test_same_player_cannot_take_both_slots(self):
        db.join_room("ROOM1", "Alice", self.path)
        with self.assertRaises(db.AlreadyInRoomError):
            db.join_room("ROOM1", "ALICE", self.path)

    def test_unknown_or_closed_room_is_rejected(self):
        with self.assertRaises(db.RoomNotFoundError):
            db.join_room("NOPE", "Alice", self.path)
        db.set_room_status(self.room_id, "closed", self.path)
        with self.assertRaises(db.RoomNotFoundError):
            db.join_room("ROOM1", "Alice", self.path)

    def test_failed_join_does_not_create_partial_state(self):
        db.join_room("ROOM1", "Alice", self.path)
        db.join_room("ROOM1", "Bob", self.path)
        with self.assertRaises(db.RoomFullError):
            db.join_room("ROOM1", "Carol", self.path)
        with db.reader(self.path) as conn:
            names = [row["name"] for row in conn.execute("SELECT name FROM players ORDER BY id")]
        self.assertEqual(names, ["Alice", "Bob"])

    def test_leaving_frees_the_slot_for_someone_else(self):
        alice = db.join_room("ROOM1", "Alice", self.path)
        db.join_room("ROOM1", "Bob", self.path)
        self.assertEqual(db.leave_room(self.room_id, alice["player_id"], self.path), "waiting")
        carol = db.join_room("ROOM1", "Carol", self.path)
        self.assertEqual(carol["side"], "left")

    def test_open_rooms_lists_rooms_with_one_player(self):
        db.join_room("ROOM1", "Alice", self.path)
        self.assertEqual([(r["code"], r["waiting_player"]) for r in db.open_rooms(path=self.path)], [("ROOM1", "Alice")])
        db.join_room("ROOM1", "Bob", self.path)
        self.assertEqual(db.open_rooms(path=self.path), [])

    def test_close_stale_rooms_clears_everything(self):
        db.join_room("ROOM1", "Alice", self.path)
        db.close_stale_rooms(self.path)
        row = self.room_row("ROOM1")
        self.assertEqual(row["status"], "closed")
        self.assertIsNone(row["left_player_id"])

    def test_invalid_status_is_rejected(self):
        with self.assertRaises(ValueError):
            db.set_room_status(self.room_id, "exploded", self.path)


class MatchTest(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.room_id = db.create_room("ROOM1", self.path)
        self.alice = db.join_room("ROOM1", "Alice", self.path)["player_id"]
        self.bob = db.join_room("ROOM1", "Bob", self.path)["player_id"]

    def test_save_match_and_leaderboard(self):
        db.save_match(self.room_id, self.alice, self.bob, 5, 3, self.alice, path=self.path)
        db.save_match(self.room_id, self.alice, self.bob, 2, 5, self.bob, path=self.path)
        db.save_match(self.room_id, self.bob, self.alice, 1, 4, self.bob, forfeit=True, path=self.path)

        board = db.get_leaderboard(path=self.path)
        self.assertEqual([row["name"] for row in board], ["Bob", "Alice"])
        bob, alice = board
        self.assertEqual((bob["wins"], bob["losses"], bob["played"]), (2, 1, 3))
        self.assertEqual((bob["points_for"], bob["points_against"]), (9, 11))
        self.assertEqual((alice["wins"], alice["losses"], alice["played"]), (1, 2, 3))
        self.assertEqual((alice["points_for"], alice["points_against"]), (11, 9))

    def test_leaderboard_respects_limit_and_skips_players_without_matches(self):
        db.get_or_create_player("Idle", self.path)
        db.save_match(self.room_id, self.alice, self.bob, 5, 0, self.alice, path=self.path)
        self.assertEqual(len(db.get_leaderboard(path=self.path)), 2)
        self.assertEqual([row["name"] for row in db.get_leaderboard(limit=1, path=self.path)], ["Alice"])

    def test_leaderboard_without_limit_returns_everyone(self):
        for index in range(12):
            other = db.get_or_create_player(f"P{index}", self.path)
            db.save_match(self.room_id, self.alice, other, 7, 0, self.alice, path=self.path)
        self.assertEqual(len(db.get_leaderboard(path=self.path)), 10)
        self.assertEqual(len(db.get_leaderboard(limit=None, path=self.path)), 13)

    def test_recent_matches_filtered_by_player(self):
        carol = db.get_or_create_player("Carol", self.path)
        db.save_match(self.room_id, self.alice, self.bob, 7, 1, self.alice, path=self.path)
        db.save_match(self.room_id, self.bob, carol, 7, 2, self.bob, path=self.path)
        self.assertEqual(len(db.recent_matches(player="Bob", path=self.path)), 2)
        self.assertEqual([m["winner"] for m in db.recent_matches(player="Carol", path=self.path)], ["Bob"])
        self.assertEqual(db.recent_matches(player="Nobody", path=self.path), [])
        self.assertEqual(len(db.recent_matches(limit=None, path=self.path)), 2)

    def test_recent_matches_newest_first(self):
        db.save_match(self.room_id, self.alice, self.bob, 5, 3, self.alice, path=self.path)
        db.save_match(self.room_id, self.alice, self.bob, 0, 2, self.bob, forfeit=True, path=self.path)
        recent = db.recent_matches(path=self.path)
        self.assertEqual([row["winner"] for row in recent], ["Bob", "Alice"])
        self.assertTrue(recent[0]["forfeit"])
        self.assertFalse(recent[1]["forfeit"])
        self.assertEqual(recent[0]["room"], "ROOM1")

    def test_save_match_validates_players(self):
        carol = db.get_or_create_player("Carol", self.path)
        with self.assertRaises(ValueError):
            db.save_match(self.room_id, self.alice, self.bob, 5, 0, carol, path=self.path)
        with self.assertRaises(ValueError):
            db.save_match(self.room_id, self.alice, self.alice, 5, 0, self.alice, path=self.path)

    def test_save_match_enforces_foreign_keys_and_scores(self):
        with self.assertRaises(sqlite3.IntegrityError):
            db.save_match(999, self.alice, self.bob, 5, 0, self.alice, path=self.path)
        with self.assertRaises(sqlite3.IntegrityError):
            db.save_match(self.room_id, self.alice, self.bob, -1, 5, self.bob, path=self.path)


if __name__ == "__main__":
    unittest.main()
