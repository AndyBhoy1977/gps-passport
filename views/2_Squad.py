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

with st.expander("Player details, testing data and photos"):
    st.caption("Positions and numbers show on the cards, profiles and PDFs. Photos are optional: they stay in this browser "
               "session and aren't saved anywhere. Without one, a plain placeholder is shown.")
    ed = st.data_editor(ss.roster, hide_index=True, width="stretch", disabled=["player"], key="roster_ed",
                        column_config={"player": "Player", "position": st.column_config.TextColumn("Position"),
                                       "number": st.column_config.NumberColumn("Number", min_value=0, max_value=99, step=1),
                                       "test_max_speed_kmh": st.column_config.NumberColumn("Tested max speed (km/h)", min_value=0.0, max_value=40.0, step=0.1),
                                       "test_max_hr": st.column_config.NumberColumn("Tested max HR (bpm)", min_value=0, max_value=230, step=1),
                                       "test_date": st.column_config.DateColumn("Date tested", format="DD/MM/YYYY")})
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

st.subheader("Against testing data")
mt28 = m[(m["date"] <= ref) & (m["date"] > ref - pd.Timedelta(days=28))]
rows_ = []
for p_ in players:
    t_ = people.testing(ss, p_)
    g_ = mt28[mt28["player"] == p_]
    best = g_["max_speed"].max() * 3.6 if len(g_) else float("nan")
    hit = m[(m["player"] == p_) & (m["date"] <= ref) & (m["near_max_efforts"] > 0)]
    col85 = f"min_above_{th.hr_pcts[0]:g}pct_hrmax"
    rows_.append({"player": p_, "Tested max speed (km/h)": t_["max_speed_kmh"], "Top speed, 28 d (km/h)": round(best, 1),
                  "% of tested": round(100 * best / t_["max_speed_kmh"]) if t_["max_speed_kmh"] else None,
                  f"Efforts ≥{th.near_max_pct:g}%, 28 d": int(g_["near_max_efforts"].sum()) if t_["max_speed_kmh"] else None,
                  f"Days since ≥{th.near_max_pct:g}%": (ref - hit["date"].max()).days if len(hit) else None,
                  "Tested HRmax": t_["max_hr"], "Peak HR, 28 d": g_["hr_peak"].max() if g_["hr_peak"].notna().any() else None,
                  f"Min ≥{th.hr_pcts[0]:g}% HRmax, 28 d": round(g_[col85].sum()) if (t_["max_hr"] and g_["hr_peak"].notna().any()) else None,
                  "Tested on": t_["date"]})
st.dataframe(ui.nice(pd.DataFrame(rows_)), hide_index=True, width="stretch")
st.caption("Enter or change testing data on each player's profile, or in Player details above. Empty cells: no test value, or no "
           "heart rate in that player's exports.")

st.subheader("Data quality")
q = m[m["date"] <= ref].groupby(["player", "source", "system"]).agg(
    sessions=("session", "count"), hz=("hz", "median"), signal_lost_pct=("signal_lost_pct", "mean"),
    glitch_samples=("glitches", "sum")).round(1).reset_index()
st.dataframe(ui.nice(q), hide_index=True, width="stretch")
all_ = m.drop(columns=["file"], errors="ignore").copy()
all_["date"] = all_["date"].dt.date
st.download_button("Download every session (CSV)", all_.to_csv(index=False).encode(), "all_sessions.csv", "text/csv")
