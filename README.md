# Multiplayer Pong

A two-player online Pong game with a retro look. Players meet in a **Streamlit** lobby, a Python **websockets** server runs every match (first to 7 points), and **SQLite** saves the results for a leaderboard.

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
3. Click the board in each window and press **Space** to ready up. The match starts after a 3-second countdown.

Move with **W/S** or **↑/↓**. Press **Space** after a match for a rematch. Results appear on the **Leaderboard** page.

## Tests

```bash
pytest
```
