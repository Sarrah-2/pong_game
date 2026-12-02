# Multiplayer Pong

Two-player online Pong built with Streamlit, a Python `websockets` game server, and SQLite.

- **Streamlit** (`app.py`) has two pages: **Play** (lobby and the embedded game board) and **Leaderboard** (wins per player and recent matches).
- **Game server** (`game_server.py`) is authoritative: it keeps rooms in memory, runs every match at 60 ticks per second, and sends the state to both players 30 times per second.
- **SQLite** (`pong.db`) stores players, rooms, and match results only.

## Setup

Requires Python 3.9+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

Start the game server and the Streamlit app in two terminals:

```bash
python game_server.py
```

```bash
streamlit run app.py
```

Open the Streamlit URL in two browser windows (or on two machines):

1. In the first window, enter your name and click **Create room**. You get a random 4-letter room code.
2. In the second window, enter a different name and either type the code under **Join a room** or click **Join** next to the room in the waiting list.
3. Click the board and press **Space** (or click **Ready**) in both windows. A 3-second countdown runs, then the ball is served.

## Controls

| Key | Action |
| --- | --- |
| `W` / `↑` | Move paddle up |
| `S` / `↓` | Move paddle down |
| `Space` | Ready up / rematch |

## Rules

- First to **7 points** wins.
- Every match starts with a **3-second countdown**; after each point the ball is re-served after 1 second toward the player who conceded.
- When a match ends, both players see the winner and final score. Press **Space** or click **Rematch**; the rematch starts once both players accept.
- Every finished match (including rematches) is saved to the database and shows up on the **Leaderboard** page (use **Refresh** to pick up matches that just finished).
- If a player disconnects (closes the tab, leaves the room, or loses their connection), the other player sees a message:
  - **during a match:** the match ends and the remaining player wins by forfeit; the result is saved.
  - **during the 3-second countdown:** the match is cancelled and nothing is saved.
  - **before or after a match:** nothing changes in the results.
- The remaining player keeps the room and a new opponent can join it. Lost connections are detected within about 10 seconds. A room is removed from the server as soon as its last player leaves.

## Ball physics

- The ball bounces off the top and bottom walls and speeds up 6% on every paddle hit (up to a cap).
- **Where it hits the paddle sets the bounce angle:** dead center returns it straight, and the closer to either end the steeper the angle, up to 60°.
- Ball movement is checked in small steps and paddle hits are measured at the exact moment the ball reaches the paddle face, so a fast ball can't pass through a paddle and the ball never gets stuck inside one.

## Look and feel

The game board uses a simple retro CRT style: black screen with scanlines, green phosphor glow, blocky pixel-font scores and countdown, and a dotted center net. The Streamlit pages use a matching dark, monospace theme from `.streamlit/config.toml`; delete that file to go back to Streamlit's default theme.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `PONG_HOST` | `localhost` | Game server bind host |
| `PONG_PORT` | `8765` | Game server port |
| `PONG_SERVER_URL` | `ws://localhost:8765` | WebSocket URL the browser connects to |
| `PONG_DB` | `pong.db` in the project folder | SQLite database path |

To play across machines, run the server with `PONG_HOST=0.0.0.0` and start Streamlit with `PONG_SERVER_URL=ws://<server-ip>:8765`.

## Project layout

| File | Role |
| --- | --- |
| `game.py` | Pure functions over an immutable `GameState`: paddle and ball movement, wall bounces, paddle collisions, scoring (no networking or DB code) |
| `game_server.py` | asyncio WebSocket server on port 8765: in-memory rooms, first player left / second right, 60 Hz game loop, 30 Hz state updates, match results |
| `db.py` | SQLite access for `players`, `rooms`, `matches` |
| `protocol.py` | Shared input names and name/room validation |
| `app.py` | Streamlit entry point: page navigation and the Play page (lobby, embedded game) |
| `views/leaderboard.py` | Leaderboard page: summary, wins-per-player chart, standings table, recent matches filterable by player |
| `.streamlit/config.toml` | Retro Streamlit theme (dark, monospace, green accent) |
| `components/game.html` | Canvas game client embedded by Streamlit after joining: connects with the room code and name, sends up/down keys, draws ball, paddles and score |
| `tests/` | pytest suite for game logic, database, protocol and lobby |

## Tests

```bash
pytest
```
