import unittest

from protocol import ROOM_CODE_ALPHABET, ROOM_CODE_LENGTH, generate_room_code, normalize_name, normalize_room


class ProtocolTest(unittest.TestCase):
    def test_generated_codes_are_four_letters(self):
        for _ in range(200):
            code = generate_room_code()
            self.assertEqual(len(code), ROOM_CODE_LENGTH)
            self.assertTrue(set(code) <= set(ROOM_CODE_ALPHABET))
            self.assertEqual(normalize_room(code), code)

    def test_normalize_room(self):
        self.assertEqual(normalize_room(" abcd "), "ABCD")
        for bad in ("", "ABC", "ABCDE", "AB1D", "AB D", None):
            self.assertIsNone(normalize_room(bad), bad)

    def test_normalize_name(self):
        self.assertEqual(normalize_name("  Alice   Smith "), "Alice Smith")
        self.assertEqual(normalize_name("player_1-x"), "player_1-x")
        for bad in ("", "   ", "<script>", "x" * 21, None):
            self.assertIsNone(normalize_name(bad), bad)


if __name__ == "__main__":
    unittest.main()
