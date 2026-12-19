"""Everyone side by side: what each player has done in the last 7 and 28 days, wherever they did it."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from passport import ui  # noqa: E402
from passport.metrics import rolling_load  # noqa: E402
from passport import people  # noqa: E402

ss = st.session_state
ui.page_setup("Squad")
th = ui.thresholds_sidebar()
st.title("Squad")
ui.data_notice()
if ui.need_data():
    st.stop()

prep, m = ui.metrics()
c = st.columns(3)
ref = pd.Timestamp(c[0].date_input("Up to and including", m["date"].max().date(), key="sq_ref"))
days = c[1].radio("Window", [7, 28], index=1, horizontal=True, format_func=lambda d: f"Last {d} days", key="sq_days")
mlab = c[2].selectbox("Measure", ["HSR (m)", "Distance (m)", "Sprint (m)", "Accelerations", "Decelerations"], key="sq_m")
col = {"HSR (m)": "hsr_m", "Distance (m)": "distance_m", "Sprint (m)": "sprint_m", "Accelerations": "accels", "Decelerations": "decels"}[mlab]
colours = ui.source_colours(m.sort_values("date")["source"])

w = m[(m["date"] > ref - pd.Timedelta(days=days)) & (m["date"] <= ref)]

# ------------------------------------------------------------------ player cards
players = sorted(m["player"].unique())
people.roster(ss, players)
st.subheader("Players")
st.caption(f"Click a player for their full profile. Numbers are the last {days} days up to {ref:%d %b}, across every source.")
per_row = 4
for i in range(0, len(players), per_row):
    cols = st.columns(per_row)
    for col_, p in zip(cols, players[i:i + per_row]):
        pw = w[w["player"] == p]
        d = people.details(ss, p)
        with col_.container(border=True):
            a, b = st.columns([1, 2])
            a.image(people.photo(ss, p), width=84)
            b.markdown(f"**{p}**" + (f"  \n#{d['number']}" if d["number"] else "") + (f" · {d['position']}" if d["position"] else ""))
            b.caption(", ".join(pw["source"].unique()) if len(pw) else "No sessions in this window")
            k1, k2 = st.columns(2)
            k1.metric("Sessions", len(pw))
            k2.metric(mlab, f"{pw[col].sum():,.0f}")
            if st.button("Open profile", key=f"open_{p}", width="stretch"):
                ss.pl = p
                st.switch_page("views/1_Players.py")

with st.expander("Player details and photos"):
    st.caption("Positions and numbers show on the cards, profiles and PDFs. Photos are optional: they stay in this browser "
               "session and aren't saved anywhere. Without one, a plain placeholder is shown.")
    ed = st.data_editor(ss.roster, hide_index=True, width="stretch", disabled=["player"], key="roster_ed",
                        column_config={"player": "Player", "position": st.column_config.TextColumn("Position"),
                                       "number": st.column_config.NumberColumn("Number", min_value=0, max_value=99, step=1)})
    if not ed.equals(ss.roster):
        ss.roster = ed
        st.rerun()
    c1, c2 = st.columns([1, 2])
    who = c1.selectbox("Photo for", players, key="photo_for")
    up = c2.file_uploader("Upload a photo (JPG or PNG)", type=["jpg", "jpeg", "png"], key=f"photo_{who}")
    if up is not None:
        ss.setdefault("photos", {})[who] = up.getvalue()
    if who in (ss.get("photos") or {}) and c1.button("Remove photo", key="rm_photo"):
        ss.photos.pop(who)
        st.rerun()

st.subheader(f"{mlab} in the last {days} days, by where it was done")
g = w.groupby(["player", "source"])[col].sum().reset_index()
order = g.groupby("player")[col].sum().sort_values().index
fig = go.Figure()
for src in colours:
    s = g[g["source"] == src].set_index("player").reindex(order)
    if s[col].notna().any():
        fig.add_bar(y=order, x=s[col], name=src, orientation="h", marker_color=colours[src])
fig.update_layout(barmode="stack", xaxis_title=mlab, yaxis_title=None)
st.plotly_chart(ui.style(fig, 120 + 46 * len(order)), width="stretch")

st.subheader("7 and 28-day totals")
rl = rolling_load(m, ref)
st.dataframe(ui.nice(rl), hide_index=True, width="stretch")
st.caption("Totals over all sources, with the same thresholds for everyone. Systems lists every GPS system the player's "
           "sessions came from: where there's more than one, high-speed numbers carry some device difference.")

st.subheader("Matches and match-day load")
mt = m[(m["type"] == "Match") & (m["date"] <= ref) & (m["date"] > ref - pd.Timedelta(days=28))]
if len(mt):
    t = mt.groupby("player").agg(matches=("session", "count"), minutes=("minutes", "sum"), hsr_m=("hsr_m", "sum"),
                                 sprint_m=("sprint_m", "sum"), best_1min=("peak_1min_m_per_min", "max")).reset_index()
    st.dataframe(ui.nice(t), hide_index=True, width="stretch")
    st.caption("Minutes are recorded time, half-time included. A player with few match minutes over four weeks may need "
               "high-speed running topped up before a camp's match days.")
else:
    st.caption("No sessions marked as Match in this window. Set session types on the Upload page.")

st.subheader("Data quality")
q = m[m["date"] <= ref].groupby(["player", "source", "system"]).agg(
    sessions=("session", "count"), hz=("hz", "median"), signal_lost_pct=("signal_lost_pct", "mean"),
    glitch_samples=("glitches", "sum")).round(1).reset_index()
st.dataframe(ui.nice(q), hide_index=True, width="stretch")
all_ = m.drop(columns=["file"], errors="ignore").copy()
all_["date"] = all_["date"].dt.date
st.download_button("Download every session (CSV)", all_.to_csv(index=False).encode(), "all_sessions.csv", "text/csv")
