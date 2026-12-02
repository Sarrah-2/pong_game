import ast
import unittest
from pathlib import Path

import game
from game import LEFT, RIGHT, PongGame

FORBIDDEN_MODULES = {"websockets", "asyncio", "sqlite3", "db", "server", "streamlit", "socket", "http", "urllib", "requests"}


def run_until_served(match):
    while match.serve_timer > 0:
        match.step(1 / 60)


class GameModulePurityTest(unittest.TestCase):
    def test_game_has_no_networking_or_db_imports(self):
        source = Path(game.__file__).read_text(encoding="utf-8")
        imported = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertFalse(imported & FORBIDDEN_MODULES, imported & FORBIDDEN_MODULES)


class PaddleTest(unittest.TestCase):
    def test_paddle_moves_and_clamps_to_board(self):
        match = PongGame(seed=1)
        start = match.paddles[LEFT].y
        match.set_direction(LEFT, -1)
        match.step(0.1)
        self.assertLess(match.paddles[LEFT].y, start)
        for _ in range(200):
            match.step(1 / 60)
        self.assertEqual(match.paddles[LEFT].y, 0)
        match.set_direction(LEFT, 1)
        for _ in range(200):
            match.step(1 / 60)
        self.assertEqual(match.paddles[LEFT].y, game.HEIGHT - game.PADDLE_HEIGHT)

    def test_invalid_input_is_rejected(self):
        match = PongGame(seed=1)
        with self.assertRaises(ValueError):
            match.set_direction("middle", 1)
        with self.assertRaises(ValueError):
            match.set_direction(LEFT, 5)


class BallTest(unittest.TestCase):
    def test_ball_waits_for_serve_then_moves(self):
        match = PongGame(seed=2)
        start = match.ball.to_dict()
        match.step(game.START_DELAY / 2)
        self.assertEqual(match.ball.to_dict(), start)
        run_until_served(match)
        match.step(1 / 60)
        self.assertNotEqual(match.ball.to_dict(), start)

    def test_ball_bounces_off_top_wall(self):
        match = PongGame(seed=3)
        match.serve_timer = 0
        match.ball.x, match.ball.y = 400.0, 2.0
        match.ball.vx, match.ball.vy = 0.0, -300.0
        match.step(1 / 30)
        self.assertGreaterEqual(match.ball.y, 0)
        self.assertGreater(match.ball.vy, 0)

    def test_ball_bounces_off_paddle_and_speeds_up(self):
        match = PongGame(seed=4)
        match.serve_timer = 0
        paddle = match.paddles[LEFT]
        face = paddle.x + game.PADDLE_WIDTH
        match.ball.x = face + 2
        match.ball.y = paddle.y + game.PADDLE_HEIGHT / 2 - game.BALL_SIZE / 2
        match.ball.vx, match.ball.vy = -600.0, 0.0
        match.step(1 / 60)
        self.assertGreater(match.ball.vx, 0)
        self.assertGreater(match.ball.speed, 600.0)
        self.assertEqual(match.score(RIGHT), 0)

    def test_fast_ball_does_not_tunnel_through_paddle(self):
        match = PongGame(seed=5)
        match.serve_timer = 0
        paddle = match.paddles[RIGHT]
        match.ball.x = paddle.x - game.BALL_SIZE - 1
        match.ball.y = paddle.y + 10
        match.ball.vx, match.ball.vy = game.BALL_MAX_SPEED * 3, 0.0
        match.step(1 / 60)
        self.assertLess(match.ball.vx, 0)

    def test_missed_ball_scores_for_opponent_and_resets(self):
        match = PongGame(seed=6)
        match.serve_timer = 0
        match.paddles[LEFT].y = 0
        match.ball.x, match.ball.y = 5.0, game.HEIGHT - 20.0
        match.ball.vx, match.ball.vy = -600.0, 0.0
        for _ in range(10):
            match.step(1 / 60)
        self.assertEqual(match.score(RIGHT), 1)
        self.assertEqual(match.score(LEFT), 0)
        self.assertGreater(match.serve_timer, 0)
        self.assertEqual(match.serve_direction, -1)


class MatchTest(unittest.TestCase):
    def test_reaching_winning_score_ends_match(self):
        match = PongGame(winning_score=2, seed=7)
        match.paddles[LEFT].score = 1
        match.serve_timer = 0
        match.ball.x, match.ball.y = game.WIDTH - 2.0, 10.0
        match.paddles[RIGHT].y = game.HEIGHT - game.PADDLE_HEIGHT
        match.ball.vx, match.ball.vy = 600.0, 0.0
        match.step(1 / 60)
        self.assertTrue(match.is_over)
        self.assertEqual(match.winner, LEFT)
        frozen = match.to_dict()
        match.step(1)
        self.assertEqual(match.to_dict(), frozen)

    def test_forfeit_awards_win_to_other_side(self):
        match = PongGame(seed=8)
        match.forfeit(LEFT)
        self.assertEqual(match.winner, RIGHT)
        self.assertTrue(match.forfeited)

    def test_full_simulation_terminates_with_a_winner(self):
        match = PongGame(winning_score=3, seed=9)
        for _ in range(60 * 60 * 5):
            if match.is_over:
                break
            match.step(1 / 60)
        self.assertTrue(match.is_over)
        self.assertEqual(max(match.score(LEFT), match.score(RIGHT)), 3)

    def test_to_dict_is_json_friendly(self):
        import json

        json.dumps(PongGame(seed=10).to_dict())


if __name__ == "__main__":
    unittest.main()
