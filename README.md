<div align="center">

# 🏓 Pong for Two

**Real-time two-player Pong in the browser**

Create a room, share the four-letter code, and rally with a friend on desktop or phone.

[![Python](https://img.shields.io/badge/Python-3.9+-3776ab?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.46+-ff4b4b?style=flat-square&logo=streamlit&logoColor=white)](https://streamlit.io/)
[![websockets](https://img.shields.io/badge/websockets-asyncio-8b5e3c?style=flat-square)](https://websockets.readthedocs.io/)
[![SQLite](https://img.shields.io/badge/SQLite-results-003b57?style=flat-square&logo=sqlite&logoColor=white)](https://www.sqlite.org/)

</div>

## Features

- **Online multiplayer**: players meet in a **Streamlit** lobby and play each match on a Python **websockets** server (first to 7 points).
- **Server-authoritative**: the server runs all game logic at 60 ticks/s; browsers only send key input.
- **Smooth rendering**: the canvas client blends server snapshots so the ball and paddles glide.
- **Plays on any device**: the layout adapts to desktop, tablet and phone, with on-screen touch controls on mobile.
- **Leaderboard**: every finished match is saved to **SQLite** and ranked by wins.

## How It Works

```mermaid
flowchart LR
    Browser([Browser]) -->|key input| Server[game_server.py]
    Server -->|state 30 Hz| Browser
    Server -->|step 60 Hz| Game[game.py]
    Server -->|results| DB[(SQLite)]
    App[Streamlit app] -->|lobby, leaderboard| DB
```

## Install

Requires Python 3.9 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

Open two terminals in the project folder and activate the virtual environment in each (`source .venv/bin/activate`).

**Terminal 1** starts the game server on `ws://localhost:8765`:

```bash
python game_server.py
```

**Terminal 2** starts the Streamlit app:

```bash
streamlit run app.py
```

Then open **http://localhost:8501** in **two browser windows**:

1. In the first window, enter a name and click **Create room**. Note the 4-letter room code.
2. In the second window, enter a different name and join with that code.
3. Press **Ready** in both windows. The match starts after a 3-second countdown.

## Controls

| | Desktop | Phone / tablet |
| --- | --- | --- |
| Move | **W/S** or **↑/↓** (click the board first) | Hold the on-screen **▲ ▼** buttons |
| Ready / rematch | **Space** or the **Ready** button | Tap **Ready** |

Results appear on the **Leaderboard** page.

## Project Structure

```text
app.py               # Streamlit entry point: lobby, game view, navigation
views/leaderboard.py # Leaderboard page
game_server.py       # Authoritative websockets game server
game.py              # Pure game logic (physics, scoring)
db.py                # SQLite access for players, rooms, matches
protocol.py          # Shared input names and validation
components/          # Canvas game client and app theme
tests/               # pytest suite
```

## Tests

```bash
pytest
```
