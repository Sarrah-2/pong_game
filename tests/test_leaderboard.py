from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import db

ROOT = Path(__file__).resolve().parent.parent
APP_PATH = str(ROOT / "app.py")
PAGE = "views/leaderboard.py"


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()


def play(room_code, left, right, left_score, right_score, forfeit=False):
    room_id = db.create_room(room_code)
    left_id = db.join_room(room_code, left)["player_id"]
    right_id = db.join_room(room_code, right)["player_id"]
    winner = left_id if left_score > right_score else right_id
    db.save_match(room_id, left_id, right_id, left_score, right_score, winner, forfeit=forfeit)
    db.leave_room(room_id, left_id)
    db.leave_room(room_id, right_id)


@pytest.fixture
def history():
    play("AAAA", "Alice", "Bob", 7, 3)
    play("AAAA", "Alice", "Bob", 5, 7)
    play("BBBB", "Carol", "Alice", 7, 6)
    play("CCCC", "Bob", "Carol", 2, 4, forfeit=True)


def open_leaderboard():
    app = AppTest.from_file(APP_PATH).run(timeout=30)
    app.switch_page(PAGE).run(timeout=30)
    assert not app.exception, app.exception
    return app


def frames(app):
    return [element.value for element in app.dataframe]


def test_navigation_has_play_and_leaderboard_and_lobby_links_to_it():
    app = AppTest.from_file(APP_PATH).run(timeout=30)
    assert not app.exception
    links = [element.proto for element in app.get("page_link")]
    assert any(link.label == "See the leaderboard" for link in links)


def test_empty_leaderboard_shows_a_hint():
    app = open_leaderboard()
    assert any("No matches played yet" in info.value for info in app.info)
    assert frames(app) == []


def test_summary_metrics(history):
    app = open_leaderboard()
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Matches played"] == "4"
    assert metrics["Players"] == "3"
    assert metrics["Most wins"] == "Carol · 2"


def test_wins_per_player_table_is_ranked(history):
    standings = frames(open_leaderboard())[0]
    assert list(standings["name"]) == ["Carol", "Alice", "Bob"]
    assert list(standings["rank"]) == [1, 2, 3]
    carol, alice, bob = standings.to_dict("records")
    assert (carol["wins"], carol["losses"], carol["played"], carol["win_rate"]) == (2, 0, 2, 100.0)
    assert (alice["wins"], alice["losses"], alice["played"], alice["win_rate"]) == (1, 2, 3, 33.3)
    assert (alice["points_for"], alice["points_against"], alice["point_diff"]) == (18, 17, 1)
    assert (bob["wins"], bob["losses"], bob["point_diff"]) == (1, 2, -4)


def test_wins_chart_is_rendered(history):
    app = open_leaderboard()
    assert len(app.get("arrow_vega_lite_chart")) == 1


def test_recent_matches_newest_first(history):
    recent = frames(open_leaderboard())[1]
    assert list(recent["room"]) == ["CCCC", "BBBB", "AAAA", "AAAA"]
    first = recent.iloc[0]
    assert (first["left_player"], first["score"], first["right_player"], first["winner"], first["result"]) == (
        "Bob",
        "2 – 4",
        "Carol",
        "Carol",
        "Forfeit",
    )
    assert recent.iloc[1]["result"] == "Completed"


def test_recent_matches_filter_by_player_and_limit(history):
    app = open_leaderboard()
    app.selectbox(key="recent_player").select("Carol").run(timeout=30)
    recent = frames(app)[1]
    assert len(recent) == 2
    assert all("Carol" in (row["left_player"], row["right_player"]) for row in recent.to_dict("records"))
    assert app.selectbox(key="recent_limit").options == ["Last 10", "Last 25", "Last 50", "Last 100"]


def test_refresh_picks_up_new_matches(history):
    app = open_leaderboard()
    play("DDDD", "Bob", "Dan", 7, 0)
    next(button for button in app.button if button.label == "Refresh").click().run(timeout=30)
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Matches played"] == "5"
    assert metrics["Players"] == "4"
