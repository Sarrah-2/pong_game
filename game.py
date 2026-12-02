import math
import random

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
WINNING_SCORE = 5
START_DELAY = 3.0
SERVE_DELAY = 1.0

LEFT = "left"
RIGHT = "right"
SIDES = (LEFT, RIGHT)


def other_side(side):
    if side == LEFT:
        return RIGHT
    if side == RIGHT:
        return LEFT
    raise ValueError(f"unknown side: {side!r}")


def config():
    return {
        "width": WIDTH,
        "height": HEIGHT,
        "paddle_width": PADDLE_WIDTH,
        "paddle_height": PADDLE_HEIGHT,
        "ball_size": BALL_SIZE,
    }


class Paddle:
    def __init__(self, x):
        self.x = x
        self.y = (HEIGHT - PADDLE_HEIGHT) / 2
        self.direction = 0
        self.score = 0

    def update(self, dt):
        self.y += self.direction * PADDLE_SPEED * dt
        self.y = max(0.0, min(HEIGHT - PADDLE_HEIGHT, self.y))

    def to_dict(self):
        return {"x": self.x, "y": round(self.y, 2), "score": self.score}


class Ball:
    def __init__(self):
        self.x = 0.0
        self.y = 0.0
        self.vx = 0.0
        self.vy = 0.0
        self.center()

    def center(self):
        self.x = (WIDTH - BALL_SIZE) / 2
        self.y = (HEIGHT - BALL_SIZE) / 2
        self.vx = 0.0
        self.vy = 0.0

    @property
    def speed(self):
        return math.hypot(self.vx, self.vy)

    def to_dict(self):
        return {"x": round(self.x, 2), "y": round(self.y, 2)}


class PongGame:
    def __init__(self, winning_score=WINNING_SCORE, seed=None):
        if winning_score < 1:
            raise ValueError("winning_score must be at least 1")
        self.winning_score = winning_score
        self.rng = random.Random(seed)
        self.paddles = {
            LEFT: Paddle(PADDLE_MARGIN),
            RIGHT: Paddle(WIDTH - PADDLE_MARGIN - PADDLE_WIDTH),
        }
        self.ball = Ball()
        self.serve_timer = START_DELAY
        self.serve_direction = self.rng.choice((-1, 1))
        self.winner = None
        self.forfeited = False

    @property
    def is_over(self):
        return self.winner is not None

    def score(self, side):
        return self.paddles[side].score

    def set_direction(self, side, direction):
        if side not in self.paddles:
            raise ValueError(f"unknown side: {side!r}")
        if direction not in (-1, 0, 1):
            raise ValueError(f"invalid direction: {direction!r}")
        self.paddles[side].direction = direction

    def forfeit(self, side):
        if self.is_over:
            return
        self.winner = other_side(side)
        self.forfeited = True
        self.ball.center()

    def step(self, dt):
        if self.is_over or dt <= 0:
            return
        for paddle in self.paddles.values():
            paddle.update(dt)
        if self.serve_timer > 0:
            self.serve_timer = max(0.0, self.serve_timer - dt)
            if self.serve_timer == 0:
                self._launch_ball()
            return
        self._move_ball(dt)

    def _launch_ball(self):
        angle = self.rng.uniform(-MAX_SERVE_ANGLE, MAX_SERVE_ANGLE)
        self.ball.vx = self.serve_direction * BALL_START_SPEED * math.cos(angle)
        self.ball.vy = BALL_START_SPEED * math.sin(angle)

    def _move_ball(self, dt):
        ball = self.ball
        previous_x = ball.x
        ball.x += ball.vx * dt
        ball.y += ball.vy * dt
        self._bounce_off_walls()
        self._bounce_off_paddles(previous_x)
        if ball.x + BALL_SIZE < 0:
            self._award_point(RIGHT)
        elif ball.x > WIDTH:
            self._award_point(LEFT)

    def _bounce_off_walls(self):
        ball = self.ball
        if ball.y < 0:
            ball.y = -ball.y
            ball.vy = abs(ball.vy)
        elif ball.y + BALL_SIZE > HEIGHT:
            ball.y = 2 * (HEIGHT - BALL_SIZE) - ball.y
            ball.vy = -abs(ball.vy)

    def _bounce_off_paddles(self, previous_x):
        ball = self.ball
        left = self.paddles[LEFT]
        right = self.paddles[RIGHT]
        left_face = left.x + PADDLE_WIDTH
        right_face = right.x
        if ball.vx < 0 and previous_x >= left_face > ball.x:
            if self._overlaps_paddle(left):
                ball.x = left_face
                self._deflect(left, 1)
        elif ball.vx > 0 and previous_x + BALL_SIZE <= right_face < ball.x + BALL_SIZE:
            if self._overlaps_paddle(right):
                ball.x = right_face - BALL_SIZE
                self._deflect(right, -1)

    def _overlaps_paddle(self, paddle):
        ball = self.ball
        return ball.y + BALL_SIZE >= paddle.y and ball.y <= paddle.y + PADDLE_HEIGHT

    def _deflect(self, paddle, direction):
        ball = self.ball
        ball_center = ball.y + BALL_SIZE / 2
        paddle_center = paddle.y + PADDLE_HEIGHT / 2
        reach = PADDLE_HEIGHT / 2 + BALL_SIZE / 2
        offset = max(-1.0, min(1.0, (ball_center - paddle_center) / reach))
        angle = offset * MAX_BOUNCE_ANGLE
        speed = min(ball.speed * BALL_SPEED_MULTIPLIER, BALL_MAX_SPEED)
        ball.vx = direction * speed * math.cos(angle)
        ball.vy = speed * math.sin(angle)

    def _award_point(self, side):
        self.paddles[side].score += 1
        self.ball.center()
        if self.paddles[side].score >= self.winning_score:
            self.winner = side
            return
        self.serve_direction = -1 if side == RIGHT else 1
        self.serve_timer = SERVE_DELAY

    def to_dict(self):
        return {
            "paddles": {side: paddle.to_dict() for side, paddle in self.paddles.items()},
            "ball": self.ball.to_dict(),
            "serve_timer": round(self.serve_timer, 2),
            "winning_score": self.winning_score,
            "winner": self.winner,
            "forfeited": self.forfeited,
        }
