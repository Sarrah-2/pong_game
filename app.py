import json
import os
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

import db
from protocol import NAME_MAX_LENGTH, ROOM_CODE_LENGTH, generate_room_code, normalize_name, normalize_room

SERVER_URL = os.environ.get("PONG_SERVER_URL", "ws://localhost:8765")
GAME_COMPONENT = Path(__file__).resolve().parent / "components" / "game.html"
BOARD_HEIGHT = 640
LEADERBOARD_PAGE = "views/leaderboard.py"
CREATE_ATTEMPTS = 20
NAME_HINT = f"Names are 1-{NAME_MAX_LENGTH} characters: letters, numbers, spaces, - and _."
PRIMARY_BUTTON_TEXT = "#0b1220"
THEME_CSS = f"""<style>
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-primaryFormSubmit"],
[data-testid="stBaseButton-primary"] *,
[data-testid="stBaseButton-primaryFormSubmit"] * {{
  color: {PRIMARY_BUTTON_TEXT} !important;
}}
</style>"""


def enter_room(name, code):
    st.session_state.name = name
    st.session_state.room = code
    st.rerun()


def create_room(raw_name):
    name = normalize_name(raw_name)
    if name is None:
        return NAME_HINT
    for _ in range(CREATE_ATTEMPTS):
        code = generate_room_code()
        try:
            db.create_room(code)
        except db.RoomExistsError:
            continue
        enter_room(name, code)
    return "Could not find a free room code. Please try again."


def join_room(raw_name, raw_code):
    name = normalize_name(raw_name)
    if name is None:
        return NAME_HINT
    code = normalize_room(raw_code)
    if code is None:
        return f"Room codes are {ROOM_CODE_LENGTH} letters."
    room = db.get_room(code)
    if room is None or room["status"] == "closed":
        return f"No open room with code {code}."
    players = [player for player in (room["left_player"], room["right_player"]) if player]
    if any(player.lower() == name.lower() for player in players):
        return f"{name} is already in room {code}. Pick another name."
    if len(players) == 2:
        return f"Room {code} is full."
    enter_room(name, code)


def render_lobby():
    st.session_state.setdefault("name_input", st.session_state.get("name", ""))
    st.text_input("Your name", key="name_input", max_chars=NAME_MAX_LENGTH, placeholder="e.g. Alice")
    name = st.session_state.name_input

    create_col, join_col = st.columns(2, gap="large")
    with create_col:
        st.subheader("Create a room")
        st.caption(f"Get a {ROOM_CODE_LENGTH}-letter code to share with a friend.")
        if st.button("Create room", type="primary", width="stretch"):
            error = create_room(name)
            if error:
                st.error(error)
    with join_col:
        st.subheader("Join a room")
        with st.form("join_form", border=False):
            code = st.text_input("Room code", max_chars=ROOM_CODE_LENGTH, placeholder="ABCD")
            if st.form_submit_button("Join room", width="stretch"):
                error = join_room(name, code)
                if error:
                    st.error(error)

    st.page_link(LEADERBOARD_PAGE, label="See the leaderboard", icon="🏆")

    waiting = db.open_rooms()
    if waiting:
        st.subheader("Rooms waiting for a player")
        for room in waiting:
            label, action = st.columns([4, 1], vertical_alignment="center")
            label.markdown(f"**`{room['code']}`** · {room['waiting_player']} is waiting")
            if action.button("Join", key=f"join_{room['code']}", width="stretch"):
                error = join_room(name, room["code"])
                if error:
                    st.error(error)


def build_game_html(name, room, server_url=SERVER_URL):
    settings = json.dumps({"serverUrl": server_url, "room": room, "name": name})
    settings = settings.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return GAME_COMPONENT.read_text(encoding="utf-8").replace("__PONG_SETTINGS__", settings)


def render_game():
    name = st.session_state.name
    room = st.session_state.room
    info, action = st.columns([4, 1], vertical_alignment="center")
    info.markdown(f"Playing as **{name}** · room code **`{room}`** (share it with your opponent)")
    if action.button("Leave room", width="stretch"):
        del st.session_state["room"]
        st.rerun()
    st.caption("Switching to another page disconnects you from the room and forfeits a match in progress.")
    try:
        db.create_room(room)
    except db.RoomExistsError:
        pass
    components.html(build_game_html(name, room), height=BOARD_HEIGHT)


def play_page():
    st.title("🏓 Multiplayer Pong")
    if "room" in st.session_state:
        render_game()
    else:
        render_lobby()


def main():
    st.set_page_config(page_title="Multiplayer Pong", page_icon="🏓", layout="wide")
    st.html(THEME_CSS)
    db.init_db()
    pages = [
        st.Page(play_page, title="Play", icon="🏓", default=True),
        st.Page(LEADERBOARD_PAGE, title="Leaderboard", icon="🏆", url_path="leaderboard"),
    ]
    st.navigation(pages).run()


main()
