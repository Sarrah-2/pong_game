import ast
import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

import game
from game import (
    BALL_SIZE,
    HEIGHT,
    LEFT,
    PADDLE_HEIGHT,
    PADDLE_WIDTH,
    RIGHT,
    WIDTH,
    Ball,
    Paddle,
    award_point,
    bounce_off_paddle,
    bounce_off_walls,
    collide_with_paddles,
    forfeit,
    move_ball,
    move_paddle,
    new_game,
    scoring_side,
    serve_ball,
    set_direction,
    step,
    to_dict,
)

DT = 1 / 60


def in_play(state=None, **ball):
    state = state or new_game()
    return replace(state, countdown=0.0, serve_timer=0.0, ball=Ball(**ball))


def test_game_module_has_no_networking_or_db_imports():
    forbidden = {"websockets", "asyncio", "sqlite3", "db", "server", "game_server", "streamlit", "socket", "http", "urllib"}
    tree = ast.parse(Path(game.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not imported & forbidden


def test_state_is_immutable_and_functions_do_not_mutate_input():
    state = new_game()
    with pytest.raises(FrozenInstanceError):
        state.left_score = 3
    before = to_dict(state)
    step(set_direction(state, LEFT, -1), 0.5)
    assert to_dict(state) == before


def test_new_game_starts_centered_with_zero_score():
    state = new_game(winning_score=3)
    assert (state.left_score, state.right_score) == (0, 0)
    assert state.winning_score == 3
    assert state.ball.speed == 0
    assert not state.is_over


@pytest.mark.parametrize("kwargs", [{"winning_score": 0}, {"serve_direction": 0}, {"countdown": -1}])
def test_new_game_rejects_bad_settings(kwargs):
    with pytest.raises(ValueError):
        new_game(**kwargs)


def test_move_paddle_up_and_down():
    paddle = Paddle(x=24, y=200)
    assert move_paddle(replace(paddle, direction=-1), 0.1).y < 200
    assert move_paddle(replace(paddle, direction=1), 0.1).y > 200
    assert move_paddle(paddle, 0.1).y == 200


def test_move_paddle_stays_on_the_board():
    assert move_paddle(Paddle(x=24, y=5, direction=-1), 1).y == 0
    assert move_paddle(Paddle(x=24, y=HEIGHT - 100, direction=1), 1).y == HEIGHT - PADDLE_HEIGHT


def test_set_direction_validates_input():
    state = set_direction(new_game(), RIGHT, 1)
    assert state.right.direction == 1
    assert state.left.direction == 0
    with pytest.raises(ValueError):
        set_direction(state, "middle", 1)
    with pytest.raises(ValueError):
        set_direction(state, LEFT, 2)


def test_move_ball_uses_velocity():
    ball = move_ball(Ball(x=100, y=100, vx=60, vy=-30), 0.5)
    assert (ball.x, ball.y) == (130, 85)


def test_ball_bounces_off_top_wall():
    ball = bounce_off_walls(Ball(x=100, y=-4, vx=10, vy=-50))
    assert ball.y == 4
    assert ball.vy == 50


def test_ball_bounces_off_bottom_wall():
    ball = bounce_off_walls(Ball(x=100, y=HEIGHT - BALL_SIZE + 4, vx=10, vy=50))
    assert ball.y == HEIGHT - BALL_SIZE - 4
    assert ball.vy == -50


def test_ball_inside_board_is_unchanged_by_walls():
    ball = Ball(x=100, y=100, vx=10, vy=10)
    assert bounce_off_walls(ball) == ball


def test_ball_bounces_off_left_paddle_and_speeds_up():
    left = Paddle(x=24, y=200)
    face = left.x + PADDLE_WIDTH
    ball = Ball(x=face - 5, y=240, vx=-600, vy=0)
    bounced = collide_with_paddles(ball, face + 5, left, Paddle(x=WIDTH - 36))
    assert bounced.vx > 0
    assert bounced.x == face
    assert bounced.speed > 600


def test_ball_bounces_off_right_paddle():
    right = Paddle(x=WIDTH - 36, y=200)
    ball = Ball(x=right.x - BALL_SIZE + 5, y=240, vx=600, vy=0)
    bounced = collide_with_paddles(ball, right.x - BALL_SIZE - 5, Paddle(x=24), right)
    assert bounced.vx < 0
    assert bounced.x == right.x - BALL_SIZE


def test_ball_misses_paddle_when_not_lined_up():
    left = Paddle(x=24, y=0)
    face = left.x + PADDLE_WIDTH
    ball = Ball(x=face - 5, y=HEIGHT - 20, vx=-600, vy=0)
    assert collide_with_paddles(ball, face + 5, left, Paddle(x=WIDTH - 36)) == ball


def test_paddle_edge_hit_deflects_at_an_angle():
    left = Paddle(x=24, y=200)
    top_hit = bounce_off_paddle(Ball(y=left.y - 5, vx=-400), left, LEFT)
    bottom_hit = bounce_off_paddle(Ball(y=left.y + PADDLE_HEIGHT - 5, vx=-400), left, LEFT)
    assert top_hit.vy < 0
    assert bottom_hit.vy > 0


def test_fast_ball_does_not_tunnel_through_paddle():
    state = in_play(x=game.RIGHT_PADDLE_X - BALL_SIZE - 1, y=game.PADDLE_START_Y + 10, vx=5000, vy=0)
    assert step(state, DT).ball.vx < 0


@pytest.mark.parametrize(
    "x, expected",
    [(-BALL_SIZE - 1, RIGHT), (WIDTH + 1, LEFT), (WIDTH / 2, None)],
)
def test_scoring_side(x, expected):
    assert scoring_side(Ball(x=x)) == expected


def test_award_point_resets_ball_and_serves_to_loser():
    state = award_point(in_play(x=-50, vx=-300), RIGHT)
    assert (state.left_score, state.right_score) == (0, 1)
    assert state.ball == Ball()
    assert state.serve_timer == game.SERVE_DELAY
    assert state.serve_direction == -1
    assert not state.is_over


def test_award_point_ends_game_at_winning_score():
    state = award_point(replace(new_game(winning_score=2), left_score=1), LEFT)
    assert state.winner == LEFT
    assert state.is_over


def test_missed_ball_scores_through_step():
    state = replace(in_play(x=2, y=HEIGHT - 20, vx=-600, vy=0), left=Paddle(x=24, y=0))
    for _ in range(5):
        state = step(state, DT)
    assert state.right_score == 1


def test_default_match_is_first_to_seven_with_three_second_countdown():
    state = new_game()
    assert state.winning_score == 7
    assert state.countdown == 3.0
    assert state.serve_timer == 0


def test_countdown_holds_the_ball_then_serves():
    state = new_game(serve_direction=1)
    for _ in range(int(2.9 * 60)):
        state = step(state, DT)
    assert 0 < state.countdown <= 0.15
    assert state.ball.speed == 0
    for _ in range(10):
        state = step(state, DT)
    assert state.countdown == 0
    assert state.ball.vx > 0


def test_paddles_can_move_during_countdown():
    state = step(set_direction(new_game(), LEFT, -1), 0.5)
    assert state.countdown > 0
    assert state.left.y < game.PADDLE_START_Y


def test_countdown_only_happens_once_per_match():
    state = award_point(in_play(), LEFT)
    assert state.countdown == 0
    assert state.serve_timer == game.SERVE_DELAY


def test_six_points_do_not_win_but_seven_do():
    state = replace(new_game(), left_score=5)
    state = award_point(state, LEFT)
    assert state.left_score == 6
    assert not state.is_over
    state = award_point(state, LEFT)
    assert state.left_score == 7
    assert state.winner == LEFT


def test_zero_countdown_serves_on_first_step():
    state = step(new_game(countdown=0, serve_direction=-1), DT)
    assert state.ball.vx < 0


def test_serve_angle_is_clamped():
    state = serve_ball(new_game(serve_direction=-1), angle=10)
    assert state.ball.vx < 0
    assert abs(state.ball.vy) <= game.BALL_START_SPEED * 0.5 + 1e-9


def test_finished_game_does_not_change():
    state = replace(new_game(), winner=LEFT)
    assert step(state, 1) is state


def test_forfeit_gives_win_to_other_side():
    state = forfeit(new_game(), LEFT)
    assert state.winner == RIGHT
    assert state.forfeited
    assert forfeit(state, RIGHT) is state


def test_full_simulation_ends_with_a_winner():
    state = new_game(winning_score=3)
    for _ in range(60 * 60 * 5):
        if state.is_over:
            break
        state = step(state, DT, serve_angle=0.3)
    assert state.is_over
    assert max(state.left_score, state.right_score) == 3


def test_to_dict_is_json_serializable():
    data = to_dict(new_game())
    json.dumps(data)
    assert set(data["paddles"]) == {LEFT, RIGHT}
