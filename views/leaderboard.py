import altair as alt
import pandas as pd
import streamlit as st

import db

CHART_LIMIT = 15
RECENT_LIMITS = (10, 25, 50, 100)
ALL_PLAYERS = "All players"
THEMES = {
    "light": {"bar": "#8b5e3c", "text": "#3b2a20", "muted": "#8a7564", "grid": "#e8dccb"},
    "dark": {"bar": "#c99a7c", "text": "#f5eee3", "muted": "#bba892", "grid": "#4a3a30"},
}


def theme():
    current = st.get_option("theme.base") or getattr(getattr(st.context, "theme", None), "type", None)
    return THEMES["dark" if current == "dark" else "light"]


def standings_frame(rows):
    frame = pd.DataFrame(rows)
    frame.insert(0, "rank", range(1, len(frame) + 1))
    frame["win_rate"] = (frame["wins"] / frame["played"] * 100).round(1)
    frame["point_diff"] = frame["points_for"] - frame["points_against"]
    return frame


def matches_frame(rows):
    frame = pd.DataFrame(rows)
    frame["finished_at"] = pd.to_datetime(frame["finished_at"], utc=True)
    frame["score"] = frame["left_score"].astype(str) + " – " + frame["right_score"].astype(str)
    frame["result"] = frame["forfeit"].map({True: "Forfeit", False: "Completed"})
    return frame


def render_summary(standings):
    leader = standings.iloc[0]
    total, players, top = st.columns(3)
    total.metric("Matches played", int(standings["played"].sum() // 2))
    players.metric("Players", len(standings))
    top.metric("Most wins", f"{leader['name']} · {int(leader['wins'])}")


def render_wins_chart(standings):
    colors = theme()
    data = standings.head(CHART_LIMIT)
    order = list(data["name"])
    base = alt.Chart(data).encode(
        y=alt.Y(
            "name:N",
            sort=order,
            title=None,
            scale=alt.Scale(paddingInner=0.4),
            axis=alt.Axis(ticks=False, domain=False, labelPadding=10, labelColor=colors["text"], labelFontSize=13, labelLimit=140),
        ),
        x=alt.X(
            "wins:Q",
            title=None,
            axis=alt.Axis(tickMinStep=1, format="d", grid=True, gridColor=colors["grid"], domain=False, ticks=False, labelColor=colors["muted"]),
        ),
    )
    tooltip = [
        alt.Tooltip("name:N", title="Player"),
        alt.Tooltip("wins:Q", title="Wins"),
        alt.Tooltip("losses:Q", title="Losses"),
        alt.Tooltip("played:Q", title="Played"),
        alt.Tooltip("win_rate:Q", title="Win rate (%)", format=".1f"),
    ]
    bars = base.mark_bar(color=colors["bar"], cornerRadiusEnd=2).encode(tooltip=tooltip)
    labels = base.mark_text(align="left", dx=6, color=colors["text"], fontSize=12, font="IBM Plex Mono").encode(text=alt.Text("wins:Q"))
    chart = (bars + labels).properties(height=max(140, 38 * len(data))).configure_view(strokeWidth=0)
    st.altair_chart(chart, use_container_width=True)
    if len(standings) > CHART_LIMIT:
        st.caption(f"Showing the top {CHART_LIMIT} players. The full standings are in the table below.")


def render_standings_table(standings):
    st.dataframe(
        standings[["rank", "name", "wins", "losses", "played", "win_rate", "points_for", "points_against", "point_diff"]],
        hide_index=True,
        width="stretch",
        column_config={
            "rank": st.column_config.NumberColumn("#", width="small"),
            "name": st.column_config.TextColumn("Player"),
            "wins": st.column_config.NumberColumn("Wins"),
            "losses": st.column_config.NumberColumn("Losses"),
            "played": st.column_config.NumberColumn("Played"),
            "win_rate": st.column_config.NumberColumn("Win rate", format="%.0f%%"),
            "points_for": st.column_config.NumberColumn("Points for"),
            "points_against": st.column_config.NumberColumn("Points against"),
            "point_diff": st.column_config.NumberColumn("Point diff", format="%+d"),
        },
    )


def render_recent_matches(players):
    st.subheader("Recent matches")
    player_col, limit_col = st.columns([2, 1])
    player = player_col.selectbox("Player", [ALL_PLAYERS] + sorted(players, key=str.lower), key="recent_player")
    limit = limit_col.selectbox("Show", RECENT_LIMITS, format_func=lambda n: f"Last {n}", key="recent_limit")
    rows = db.recent_matches(limit=limit, player=None if player == ALL_PLAYERS else player)
    if not rows:
        st.info("No matches for this player yet.")
        return
    matches = matches_frame(rows)
    st.dataframe(
        matches[["finished_at", "room", "left_player", "score", "right_player", "winner", "result"]],
        hide_index=True,
        width="stretch",
        column_config={
            "finished_at": st.column_config.DatetimeColumn("Finished (UTC)", format="YYYY-MM-DD HH:mm"),
            "room": st.column_config.TextColumn("Room"),
            "left_player": st.column_config.TextColumn("Left"),
            "score": st.column_config.TextColumn("Score"),
            "right_player": st.column_config.TextColumn("Right"),
            "winner": st.column_config.TextColumn("Winner"),
            "result": st.column_config.TextColumn("Result"),
        },
    )


def main():
    title, action = st.columns([4, 1], vertical_alignment="bottom")
    title.title("Leaderboard")
    action.button("Refresh", width="stretch")

    rows = db.get_leaderboard(limit=None)
    if not rows:
        st.info("No matches played yet. Finish a match on the Play page and it will show up here.")
        return

    standings = standings_frame(rows)
    render_summary(standings)
    st.subheader("Wins per player")
    render_wins_chart(standings)
    st.subheader("Standings")
    render_standings_table(standings)
    st.divider()
    render_recent_matches(list(standings["name"]))


main()
