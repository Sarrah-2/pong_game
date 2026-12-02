import ast
import json
import math
import random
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


LEFT_PADDLE = Paddle(x=game.LEFT_PADDLE_X, y=200)
RIGHT_PADDLE = Paddle(x=game.RIGHT_PADDLE_X, y=200)
LEFT_FACE = LEFT_PADDLE.x + PADDLE_WIDTH


def test_ball_bounces_off_left_paddle_and_speeds_up():
    before = Ball(x=LEFT_FACE + 5, y=240, vx=-600, vy=0)
    after = Ball(x=LEFT_FACE - 5, y=240, vx=-600, vy=0)
    bounced = collide_with_paddles(before, after, LEFT_PADDLE, RIGHT_PADDLE)
    assert bounced.vx > 0
    assert bounced.x == LEFT_FACE
    assert bounced.speed == pytest.approx(600 * game.BALL_SPEED_MULTIPLIER)


def test_ball_bounces_off_right_paddle():
    face = RIGHT_PADDLE.x - BALL_SIZE
    before = Ball(x=face - 5, y=240, vx=600, vy=0)
    after = Ball(x=face + 5, y=240, vx=600, vy=0)
    bounced = collide_with_paddles(before, after, LEFT_PADDLE, RIGHT_PADDLE)
    assert bounced.vx < 0
    assert bounced.x == face


def test_ball_misses_paddle_when_not_lined_up():
    before = Ball(x=LEFT_FACE + 5, y=HEIGHT - 20, vx=-600, vy=0)
    after = Ball(x=LEFT_FACE - 5, y=HEIGHT - 20, vx=-600, vy=0)
    assert collide_with_paddles(before, after, LEFT_PADDLE, RIGHT_PADDLE) == after


def test_ball_moving_away_from_paddle_is_not_bounced():
    before = Ball(x=LEFT_FACE - 5, y=240, vx=600, vy=0)
    after = Ball(x=LEFT_FACE + 5, y=240, vx=600, vy=0)
    assert collide_with_paddles(before, after, LEFT_PADDLE, RIGHT_PADDLE) == after


def angle_after_hit(offset):
    y = LEFT_PADDLE.y + PADDLE_HEIGHT / 2 - BALL_SIZE / 2 + offset
    ball = bounce_off_paddle(Ball(y=y, vx=-400), LEFT_PADDLE, LEFT)
    return math.degrees(math.atan2(ball.vy, ball.vx))


def test_center_hit_returns_straight():
    assert angle_after_hit(0) == pytest.approx(0)


def test_bounce_angle_grows_with_distance_from_center():
    angles = [angle_after_hit(offset) for offset in (-50, -30, -15, 0, 15, 30, 50)]
    assert angles == sorted(angles)
    assert angles[0] < -45 and angles[-1] > 45
    assert angle_after_hit(-15) == pytest.approx(-angle_after_hit(15))


def test_bounce_angle_is_capped():
    assert angle_after_hit(-500) == pytest.approx(-math.degrees(game.MAX_BOUNCE_ANGLE))
    assert angle_after_hit(500) == pytest.approx(math.degrees(game.MAX_BOUNCE_ANGLE))


def test_right_paddle_mirrors_the_angle():
    y = RIGHT_PADDLE.y + 5
    ball = bounce_off_paddle(Ball(y=y, vx=400), RIGHT_PADDLE, RIGHT)
    assert ball.vx < 0
    assert ball.vy < 0


def test_angle_uses_where_the_ball_crossed_the_face():
    before = Ball(x=LEFT_FACE + 0.5, y=LEFT_PADDLE.y + 10, vx=-300, vy=850)
    after = game.move_ball(before, 1 / 60)
    bounced = collide_with_paddles(before, after, LEFT_PADDLE, RIGHT_PADDLE)
    expected = game.bounce_angle(before.y + (after.y - before.y) * (0.5 / (before.x - after.x)), LEFT_PADDLE)
    assert math.atan2(bounced.vy, bounced.vx) == pytest.approx(expected)


def test_ball_on_paddle_when_crossing_bounces_even_if_past_it_by_frame_end():
    ball = Ball(x=LEFT_FACE + 0.5, y=286, vx=-300, vy=850)
    assert game.advance_ball(ball, DT, LEFT_PADDLE, RIGHT_PADDLE).vx > 0


def test_ball_above_paddle_when_crossing_is_not_bounced():
    ball = Ball(x=LEFT_FACE + 1, y=LEFT_PADDLE.y - BALL_SIZE - 5, vx=-300, vy=850)
    after = game.advance_ball(ball, DT, LEFT_PADDLE, RIGHT_PADDLE)
    assert after.vx < 0
    assert not game.overlaps_paddle(after, LEFT_PADDLE)


@pytest.mark.parametrize("speed", [game.BALL_START_SPEED, game.BALL_MAX_SPEED, game.BALL_MAX_SPEED * 4])
@pytest.mark.parametrize("dt", [DT, 0.1, 0.5])
def test_fast_ball_never_tunnels_through_paddle(speed, dt):
    ball = Ball(x=RIGHT_PADDLE.x - BALL_SIZE - 1, y=RIGHT_PADDLE.y + 30, vx=speed, vy=0)
    after = game.advance_ball(ball, dt, LEFT_PADDLE, RIGHT_PADDLE)
    assert after.vx < 0
    assert after.x <= RIGHT_PADDLE.x - BALL_SIZE


def test_paddle_moving_onto_ball_pushes_it_out():
    ball = Ball(x=LEFT_PADDLE.x + 2, y=LEFT_PADDLE.y + PADDLE_HEIGHT - 4, vx=-300, vy=0)
    pushed = game.push_out_of_paddle(ball, LEFT_PADDLE)
    assert not game.overlaps_paddle(pushed, LEFT_PADDLE)
    assert pushed.y == LEFT_PADDLE.y + PADDLE_HEIGHT
    assert pushed.vy > 0
    assert pushed.vx == ball.vx


def test_push_out_never_leaves_the_board():
    paddle = Paddle(x=game.LEFT_PADDLE_X, y=4)
    ball = Ball(x=paddle.x + 2, y=2, vx=-300, vy=-100)
    pushed = game.push_out_of_paddle(ball, paddle)
    assert 0 <= pushed.y <= HEIGHT - BALL_SIZE
    assert not game.overlaps_paddle(pushed, paddle)


def test_ball_never_ends_a_step_inside_a_paddle():
    rng = random.Random(7)
    for _ in range(3000):
        paddle_y = rng.uniform(0, HEIGHT - PADDLE_HEIGHT)
        left = Paddle(x=game.LEFT_PADDLE_X, y=paddle_y, direction=rng.choice((-1, 0, 1)))
        right = Paddle(x=game.RIGHT_PADDLE_X, y=rng.uniform(0, HEIGHT - PADDLE_HEIGHT), direction=rng.choice((-1, 0, 1)))
        speed = rng.uniform(game.BALL_START_SPEED, game.BALL_MAX_SPEED)
        angle = rng.uniform(-1.2, 1.2)
        ball = Ball(
            x=rng.uniform(0, 80),
            y=rng.uniform(0, HEIGHT - BALL_SIZE),
            vx=-speed * math.cos(angle),
            vy=speed * math.sin(angle),
        )
        state = replace(new_game(), countdown=0.0, serve_timer=0.0, left=left, right=right, ball=ball)
        for _ in range(20):
            state = step(state, DT)
            if state.serve_timer > 0 or state.is_over:
                break
            assert not game.overlaps_paddle(state.ball, state.left)
            assert not game.overlaps_paddle(state.ball, state.right)
            assert 0 <= state.ball.y <= HEIGHT - BALL_SIZE


def test_long_rally_keeps_ball_on_the_board():
    state = in_play(vx=-game.BALL_START_SPEED, vy=120)
    for _ in range(60 * 60):
        ball_y = state.ball.y + BALL_SIZE / 2 - PADDLE_HEIGHT / 2
        for side in (LEFT, RIGHT):
            state = set_direction(state, side, 0)
        state = replace(
            state,
            left=replace(state.left, y=game.clamp(ball_y, 0, HEIGHT - PADDLE_HEIGHT)),
            right=replace(state.right, y=game.clamp(ball_y, 0, HEIGHT - PADDLE_HEIGHT)),
        )
        state = step(state, DT)
        assert state.left_score == state.right_score == 0
        assert 0 <= state.ball.y <= HEIGHT - BALL_SIZE
    assert state.ball.speed == pytest.approx(game.BALL_MAX_SPEED)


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
