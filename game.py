import math
from dataclasses import dataclass, replace
from typing import Optional

WIDTH = 800
HEIGHT = 500
PADDLE_WIDTH = 12
PADDLE_HEIGHT = 90
PADDLE_MARGIN = 24
PADDLE_SPEED = 420.0
BALL_SIZE = 12
BALL_START_SPEED = 330.0
BALL_SPEED_MULTIPLIER = 1.06
BALL_MAX_SPEED = 900.0
MAX_BOUNCE_ANGLE = math.radians(60)
MAX_SERVE_ANGLE = math.radians(30)
MAX_BALL_STEP = BALL_SIZE / 2
EDGE_DEFLECT_SPEED = BALL_START_SPEED / 2
WINNING_SCORE = 7
COUNTDOWN_SECONDS = 3.0
SERVE_DELAY = 1.0

LEFT = "left"
RIGHT = "right"
SIDES = (LEFT, RIGHT)

LEFT_PADDLE_X = PADDLE_MARGIN
RIGHT_PADDLE_X = WIDTH - PADDLE_MARGIN - PADDLE_WIDTH
PADDLE_START_Y = (HEIGHT - PADDLE_HEIGHT) / 2
BALL_START_X = (WIDTH - BALL_SIZE) / 2
BALL_START_Y = (HEIGHT - BALL_SIZE) / 2


@dataclass(frozen=True)
class Paddle:
    x: float
    y: float = PADDLE_START_Y
    direction: int = 0


@dataclass(frozen=True)
class Ball:
    x: float = BALL_START_X
    y: float = BALL_START_Y
    vx: float = 0.0
    vy: float = 0.0

    @property
    def speed(self):
        return math.hypot(self.vx, self.vy)


@dataclass(frozen=True)
class GameState:
    left: Paddle = Paddle(LEFT_PADDLE_X)
    right: Paddle = Paddle(RIGHT_PADDLE_X)
    ball: Ball = Ball()
    left_score: int = 0
    right_score: int = 0
    winning_score: int = WINNING_SCORE
    countdown: float = COUNTDOWN_SECONDS
    serve_timer: float = 0.0
    serve_direction: int = 1
    winner: Optional[str] = None
    forfeited: bool = False

    @property
    def is_over(self):
        return self.winner is not None


def config():
    return {
        "width": WIDTH,
        "height": HEIGHT,
        "paddle_width": PADDLE_WIDTH,
        "paddle_height": PADDLE_HEIGHT,
        "ball_size": BALL_SIZE,
    }


def check_side(side):
    if side not in SIDES:
        raise ValueError(f"unknown side: {side!r}")
    return side


def other_side(side):
    return RIGHT if check_side(side) == LEFT else LEFT


def new_game(winning_score=WINNING_SCORE, serve_direction=1, countdown=COUNTDOWN_SECONDS):
    if winning_score < 1:
        raise ValueError("winning_score must be at least 1")
    if serve_direction not in (-1, 1):
        raise ValueError("serve_direction must be -1 or 1")
    if countdown < 0:
        raise ValueError("countdown cannot be negative")
    state = GameState(winning_score=winning_score, serve_direction=serve_direction, countdown=countdown)
    return serve_ball(state) if countdown == 0 else state


def get_paddle(state, side):
    return state.left if check_side(side) == LEFT else state.right


def get_score(state, side):
    return state.left_score if check_side(side) == LEFT else state.right_score


def set_direction(state, side, direction):
    if direction not in (-1, 0, 1):
        raise ValueError(f"invalid direction: {direction!r}")
    paddle = replace(get_paddle(state, side), direction=direction)
    return replace(state, left=paddle) if side == LEFT else replace(state, right=paddle)


def move_paddle(paddle, dt):
    y = paddle.y + paddle.direction * PADDLE_SPEED * dt
    return replace(paddle, y=max(0.0, min(HEIGHT - PADDLE_HEIGHT, y)))


def move_ball(ball, dt):
    return replace(ball, x=ball.x + ball.vx * dt, y=ball.y + ball.vy * dt)


def bounce_off_walls(ball):
    if ball.y < 0:
        return replace(ball, y=-ball.y, vy=abs(ball.vy))
    if ball.y + BALL_SIZE > HEIGHT:
        return replace(ball, y=2 * (HEIGHT - BALL_SIZE) - ball.y, vy=-abs(ball.vy))
    return ball


def clamp(value, low, high):
    return max(low, min(high, value))


def overlaps_vertically(y, paddle):
    return y + BALL_SIZE >= paddle.y and y <= paddle.y + PADDLE_HEIGHT


def overlaps_paddle(ball, paddle):
    return (
        ball.x < paddle.x + PADDLE_WIDTH
        and ball.x + BALL_SIZE > paddle.x
        and ball.y < paddle.y + PADDLE_HEIGHT
        and ball.y + BALL_SIZE > paddle.y
    )


def face_x(paddle, side):
    return paddle.x + PADDLE_WIDTH if check_side(side) == LEFT else paddle.x - BALL_SIZE


def impact_y(before, after, paddle, side):
    face = face_x(paddle, side)
    if side == LEFT:
        crossed = before.vx < 0 and before.x >= face > after.x
    else:
        crossed = before.vx > 0 and before.x <= face < after.x
    if not crossed:
        return None
    fraction = (before.x - face) / (before.x - after.x)
    y = before.y + (after.y - before.y) * fraction
    return y if overlaps_vertically(y, paddle) else None


def bounce_angle(y, paddle):
    reach = PADDLE_HEIGHT / 2 + BALL_SIZE / 2
    offset = ((y + BALL_SIZE / 2) - (paddle.y + PADDLE_HEIGHT / 2)) / reach
    return clamp(offset, -1.0, 1.0) * MAX_BOUNCE_ANGLE


def bounce_off_paddle(ball, paddle, side, y=None):
    y = ball.y if y is None else y
    direction = 1 if check_side(side) == LEFT else -1
    angle = bounce_angle(y, paddle)
    speed = min(ball.speed * BALL_SPEED_MULTIPLIER, BALL_MAX_SPEED)
    return Ball(
        x=face_x(paddle, side),
        y=clamp(y, 0.0, HEIGHT - BALL_SIZE),
        vx=direction * speed * math.cos(angle),
        vy=speed * math.sin(angle),
    )


def push_out_of_paddle(ball, paddle):
    if not overlaps_paddle(ball, paddle):
        return ball
    speed = max(abs(ball.vy), EDGE_DEFLECT_SPEED)
    above = (paddle.y - BALL_SIZE, -speed)
    below = (paddle.y + PADDLE_HEIGHT, speed)
    prefer_above = ball.y + BALL_SIZE / 2 < paddle.y + PADDLE_HEIGHT / 2
    first, second = (above, below) if prefer_above else (below, above)
    y, vy = first if 0 <= first[0] <= HEIGHT - BALL_SIZE else second
    return replace(ball, y=y, vy=vy)


def collide_with_paddles(before, after, left, right):
    for paddle, side in ((left, LEFT), (right, RIGHT)):
        y = impact_y(before, after, paddle, side)
        if y is not None:
            return bounce_off_paddle(after, paddle, side, y)
    return push_out_of_paddle(push_out_of_paddle(after, left), right)


def advance_ball(ball, dt, left, right):
    steps = max(1, math.ceil(ball.speed * dt / MAX_BALL_STEP))
    sub_dt = dt / steps
    for _ in range(steps):
        moved = bounce_off_walls(move_ball(ball, sub_dt))
        ball = collide_with_paddles(ball, moved, left, right)
        if scoring_side(ball):
            break
    return ball


def scoring_side(ball):
    if ball.x + BALL_SIZE < 0:
        return RIGHT
    if ball.x > WIDTH:
        return LEFT
    return None


def award_point(state, side):
    left_score = state.left_score + (1 if check_side(side) == LEFT else 0)
    right_score = state.right_score + (1 if side == RIGHT else 0)
    winner = side if max(left_score, right_score) >= state.winning_score else None
    return replace(
        state,
        left_score=left_score,
        right_score=right_score,
        ball=Ball(),
        winner=winner,
        serve_timer=0.0 if winner else SERVE_DELAY,
        serve_direction=-1 if side == RIGHT else 1,
    )


def serve_ball(state, angle=0.0):
    angle = max(-MAX_SERVE_ANGLE, min(MAX_SERVE_ANGLE, angle))
    ball = Ball(
        vx=state.serve_direction * BALL_START_SPEED * math.cos(angle),
        vy=BALL_START_SPEED * math.sin(angle),
    )
    return replace(state, ball=ball, serve_timer=0.0)


def step(state, dt, serve_angle=0.0):
    if state.is_over or dt <= 0:
        return state
    state = replace(state, left=move_paddle(state.left, dt), right=move_paddle(state.right, dt))
    if state.countdown > 0:
        remaining = max(0.0, state.countdown - dt)
        if remaining > 0:
            return replace(state, countdown=remaining)
        return serve_ball(replace(state, countdown=0.0), serve_angle)
    if state.serve_timer > 0:
        timer = max(0.0, state.serve_timer - dt)
        if timer > 0:
            return replace(state, serve_timer=timer)
        return serve_ball(state, serve_angle)
    ball = advance_ball(state.ball, dt, state.left, state.right)
    state = replace(state, ball=ball)
    scorer = scoring_side(ball)
    return award_point(state, scorer) if scorer else state


def forfeit(state, side):
    if state.is_over:
        return state
    return replace(state, winner=other_side(side), forfeited=True, ball=Ball(), countdown=0.0, serve_timer=0.0)


def to_dict(state):
    return {
        "paddles": {
            LEFT: {"x": state.left.x, "y": round(state.left.y, 2), "score": state.left_score},
            RIGHT: {"x": state.right.x, "y": round(state.right.y, 2), "score": state.right_score},
        },
        "ball": {"x": round(state.ball.x, 2), "y": round(state.ball.y, 2)},
        "countdown": round(state.countdown, 2),
        "serve_timer": round(state.serve_timer, 2),
        "winning_score": state.winning_score,
        "winner": state.winner,
        "forfeited": state.forfeited,
    }
