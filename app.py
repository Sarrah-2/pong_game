import json
import os
from html import escape
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

import db
from protocol import NAME_MAX_LENGTH, ROOM_CODE_LENGTH, generate_room_code, normalize_name, normalize_room

SERVER_URL = os.environ.get("PONG_SERVER_URL", "ws://localhost:8765")
ROOT = Path(__file__).resolve().parent
GAME_COMPONENT = ROOT / "components" / "game.html"
THEME_STYLESHEET = ROOT / "components" / "theme.css"
BOARD_HEIGHT = 620
LEADERBOARD_PAGE = "views/leaderboard.py"
CREATE_ATTEMPTS = 20
NAME_HINT = f"Names are 1-{NAME_MAX_LENGTH} characters: letters, numbers, spaces, - and _."
INTRO = """<div class="intro">
  <h1>Pong</h1>
  <p>Two players, one room. Create a room, send the code to a friend, and play.</p>
</div>"""


def inject_theme():
    st.html(f"<style>{THEME_STYLESHEET.read_text(encoding='utf-8')}</style>")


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


def render_join_card():
    st.session_state.setdefault("name_input", st.session_state.get("name", ""))
    error = None
    with st.container(key="lobby_form"):
        st.text_input("Your name", key="name_input", max_chars=NAME_MAX_LENGTH, placeholder="e.g. Alice")
        name = st.session_state.name_input
        create_col, join_col = st.columns(2, gap="large")
        with create_col:
            st.markdown("**New room**")
            st.caption(f"You get a {ROOM_CODE_LENGTH}-letter code to send to your opponent.")
            if st.button("Create room", type="primary", width="stretch"):
                error = create_room(name)
        with join_col:
            st.markdown("**Join a room**")
            st.caption("Type the code your opponent sent you.")
            with st.form("join_form", border=False):
                code_col, button_col = st.columns([3, 2], gap="small")
                code = code_col.text_input("Room code", max_chars=ROOM_CODE_LENGTH, placeholder="ABCD", label_visibility="collapsed")
                if button_col.form_submit_button("Join room", width="stretch"):
                    error = join_room(name, code)
        if error:
            st.error(error)
    return name


def render_open_rooms(name):
    waiting = db.open_rooms()
    if not waiting:
        return
    error = None
    with st.container(key="open_rooms"):
        st.markdown("**Open rooms**")
        for room in waiting:
            with st.container(key=f"room_{room['code']}"):
                label, action = st.columns([4, 1], vertical_alignment="center")
                with label:
                    st.html(
                        f'<div class="room-row"><code>{escape(room["code"])}</code>'
                        f'<span>{escape(room["waiting_player"])} is waiting</span></div>'
                    )
                if action.button("Join", key=f"join_{room['code']}", width="stretch"):
                    error = join_room(name, room["code"])
        if error:
            st.error(error)


def render_lobby():
    st.html(INTRO)
    name = render_join_card()
    render_open_rooms(name)
    with st.container(key="lobby_links"):
        st.page_link(LEADERBOARD_PAGE, label="See the leaderboard")


def build_game_html(name, room, server_url=SERVER_URL):
    settings = json.dumps({"serverUrl": server_url, "room": room, "name": name})
    settings = settings.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return GAME_COMPONENT.read_text(encoding="utf-8").replace("__PONG_SETTINGS__", settings)


def render_game():
    name = st.session_state.name
    room = st.session_state.room
    with st.container(key="game_bar"):
        info, action = st.columns([4, 1], vertical_alignment="center")
        with info:
            st.html(
                f'<div class="room-bar"><span class="room-label">Room</span><code class="room-code">{escape(room)}</code>'
                f'<span class="room-note">You are <strong>{escape(name)}</strong>. Send this code to your opponent.</span></div>'
            )
        if action.button("Leave room", width="stretch"):
            del st.session_state["room"]
            st.rerun()
    try:
        db.create_room(room)
    except db.RoomExistsError:
        pass
    with st.container(key="game_frame"):
        components.html(build_game_html(name, room), height=BOARD_HEIGHT)
    st.caption("Leaving this page disconnects you from the room and forfeits a match in progress.")


def play_page():
    if "room" in st.session_state:
        render_game()
    else:
        render_lobby()


def main():
    st.set_page_config(page_title="Pong", page_icon="🏓", layout="wide")
    inject_theme()
    db.init_db()
    pages = [
        st.Page(play_page, title="Play", default=True),
        st.Page(LEADERBOARD_PAGE, title="Leaderboard", url_path="leaderboard"),
    ]
    st.navigation(pages, position="top").run()


main()
