import json
import os
import random
from pathlib import Path
from urllib.parse import urlencode

import streamlit as st
import streamlit.components.v1 as components

import db
from protocol import NAME_MAX_LENGTH, ROOM_MAX_LENGTH, normalize_name, normalize_room

SERVER_URL = os.environ.get("PONG_SERVER_URL", "ws://localhost:8765")
CLIENT_TEMPLATE = Path(__file__).resolve().with_name("client.html")
ROOM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
BOARD_HEIGHT = 640


def new_room_code():
    return "".join(random.choice(ROOM_ALPHABET) for _ in range(5))


def render_client(name, room):
    url = f"{SERVER_URL}/?{urlencode({'name': name, 'room': room})}"
    html = CLIENT_TEMPLATE.read_text(encoding="utf-8").replace("__WS_URL__", json.dumps(url))
    components.html(html, height=BOARD_HEIGHT)


def render_lobby():
    st.subheader("Join a room")
    st.caption("Share the room code with a friend. The first two players in a room play each other.")
    with st.form("join"):
        name = st.text_input("Your name", max_chars=NAME_MAX_LENGTH, value=st.session_state.get("name", ""))
        room = st.text_input("Room code", max_chars=ROOM_MAX_LENGTH, value=st.session_state.setdefault("suggested_room", new_room_code()))
        submitted = st.form_submit_button("Join", type="primary")
    if submitted:
        clean_name = normalize_name(name)
        clean_room = normalize_room(room)
        if clean_name is None:
            st.error(f"Names are 1-{NAME_MAX_LENGTH} characters: letters, numbers, spaces, - and _.")
        elif clean_room is None:
            st.error(f"Room codes are 1-{ROOM_MAX_LENGTH} letters or numbers.")
        else:
            st.session_state.name = clean_name
            st.session_state.room = clean_room
            st.session_state.pop("suggested_room", None)
            st.rerun()

    waiting = db.open_rooms()
    if waiting:
        st.markdown("**Rooms waiting for a player**")
        st.dataframe(waiting, hide_index=True, width="stretch")


def render_game():
    name = st.session_state.name
    room = st.session_state.room
    info, action = st.columns([4, 1])
    info.markdown(f"Playing as **{name}** in room **`{room}`**")
    if action.button("Leave room", width="stretch"):
        del st.session_state["room"]
        st.rerun()
    render_client(name, room)


def render_stats():
    board, recent = st.tabs(["Leaderboard", "Recent matches"])
    with board:
        rows = db.get_leaderboard()
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")
        else:
            st.info("No matches played yet.")
    with recent:
        rows = db.recent_matches()
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")
        else:
            st.info("No matches played yet.")


def main():
    st.set_page_config(page_title="Multiplayer Pong", page_icon="🏓", layout="wide")
    db.init_db()
    st.title("🏓 Multiplayer Pong")
    if "room" in st.session_state:
        render_game()
    else:
        render_lobby()
    st.divider()
    render_stats()


main()
