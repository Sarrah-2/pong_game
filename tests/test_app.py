import tempfile
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

import db
from protocol import normalize_room

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


class LobbyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.original_path = db.DB_PATH
        db.DB_PATH = Path(self.tmp.name) / "test.db"
        db.init_db()
        self.app = AppTest.from_file(APP_PATH).run(timeout=30)

    def tearDown(self):
        db.DB_PATH = self.original_path
        self.tmp.cleanup()

    def button(self, label):
        return next(b for b in self.app.button if b.label == label)

    def set_name(self, name):
        self.app.text_input(key="name_input").set_value(name)

    def join(self, code):
        self.app.text_input[1].set_value(code)
        self.button("Join room").click()
        self.app.run(timeout=30)

    def errors(self):
        return [e.value for e in self.app.error]

    def test_lobby_renders(self):
        self.assertFalse(self.app.exception)
        self.assertIn("Create room", [b.label for b in self.app.button])
        self.assertIn("Join room", [b.label for b in self.app.button])

    def test_create_room_stores_name_and_room(self):
        self.set_name("  Alice  ")
        self.button("Create room").click()
        self.app.run(timeout=30)
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.session_state["name"], "Alice")
        code = self.app.session_state["room"]
        self.assertEqual(normalize_room(code), code)
        self.assertEqual(db.get_room(code)["status"], "waiting")
        self.assertIn("Leave room", [b.label for b in self.app.button])

    def test_create_room_requires_a_valid_name(self):
        self.button("Create room").click()
        self.app.run(timeout=30)
        self.assertNotIn("room", self.app.session_state)
        self.assertTrue(self.errors())

    def test_join_existing_room_by_code(self):
        db.create_room("WXYZ")
        db.join_room("WXYZ", "Alice")
        self.set_name("Bob")
        self.join("wxyz")
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.session_state["name"], "Bob")
        self.assertEqual(self.app.session_state["room"], "WXYZ")

    def test_join_rejects_unknown_full_and_duplicate_rooms(self):
        self.set_name("Bob")
        self.join("NOPE")
        self.assertIn("No open room with code NOPE.", self.errors())

        db.create_room("FULL")
        db.join_room("FULL", "Alice")
        db.join_room("FULL", "Carol")
        self.join("FULL")
        self.assertIn("Room FULL is full.", self.errors())

        db.create_room("DUPE")
        db.join_room("DUPE", "bob")
        self.join("DUPE")
        self.assertIn("Bob is already in room DUPE. Pick another name.", self.errors())

        self.join("AB1")
        self.assertIn("Room codes are 4 letters.", self.errors())
        self.assertNotIn("room", self.app.session_state)

    def test_waiting_rooms_have_join_buttons(self):
        db.create_room("OPEN")
        db.join_room("OPEN", "Alice")
        self.app.run(timeout=30)
        self.set_name("Bob")
        self.app.button(key="join_OPEN").click()
        self.app.run(timeout=30)
        self.assertEqual(self.app.session_state["room"], "OPEN")

    def game_frames(self):
        return [element.proto.srcdoc for element in self.app.get("iframe")]

    def test_lobby_does_not_embed_the_game(self):
        self.assertEqual(self.game_frames(), [])

    def test_game_component_is_embedded_after_joining(self):
        self.set_name("Alice")
        self.button("Create room").click()
        self.app.run(timeout=30)
        [html] = self.game_frames()
        room = self.app.session_state["room"]
        self.assertIn('<canvas id="board"', html)
        self.assertIn(f'"room": "{room}"', html)
        self.assertIn('"name": "Alice"', html)
        self.assertIn('"serverUrl": "ws://', html)
        self.assertNotIn("__PONG_SETTINGS__", html)

    def test_game_view_reopens_room_closed_while_away(self):
        self.set_name("Alice")
        self.button("Create room").click()
        self.app.run(timeout=30)
        code = self.app.session_state["room"]
        db.set_room_status(db.get_room(code)["id"], "closed")
        self.app.run(timeout=30)
        self.assertEqual(db.get_room(code)["status"], "waiting")

    def test_lobby_no_longer_shows_stats_tables(self):
        self.assertEqual(len(self.app.dataframe), 0)

    def test_leave_room_returns_to_lobby_and_keeps_name(self):
        self.set_name("Alice")
        self.button("Create room").click()
        self.app.run(timeout=30)
        self.button("Leave room").click()
        self.app.run(timeout=30)
        self.assertNotIn("room", self.app.session_state)
        self.assertEqual(self.app.session_state["name"], "Alice")
        self.assertEqual(self.app.text_input(key="name_input").value, "Alice")


if __name__ == "__main__":
    unittest.main()
