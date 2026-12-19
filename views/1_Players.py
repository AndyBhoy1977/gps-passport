"""One player: every session from every club and system, on one timeline, measured the same way."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from passport import ui  # noqa: E402
from passport.metrics import peak_curve  # noqa: E402

ss = st.session_state
ui.page_setup("Players")
th = ui.thresholds_sidebar()
st.title("Players")
ui.data_notice()
if ui.need_data():
    st.stop()

prep, m = ui.metrics()
players = sorted(m["player"].unique())
c = st.columns([2, 2, 2])
player = c[0].selectbox("Player", players, key="pl")
pm = m[m["player"] == player].sort_values(["date", "start"])
ref = c[1].date_input("Up to and including", pm["date"].max().date(), key="ref")
ref = pd.Timestamp(ref)
if th.mode == "relative":
    v = c[2].number_input("Tested max speed (m/s, optional)", 0.0, 11.0, float(th.max_speed.get(player, 0.0)), 0.05,
                          key=f"vmax_{player}", help="Leave at 0 to use the highest speed in the uploaded data.")
    if v and th.max_speed.get(player) != v:
        th.max_speed[player] = v
        st.rerun()
    if not v and player in th.max_speed:
        th.max_speed.pop(player)
        st.rerun()
pm = pm[pm["date"] <= ref]
if pm.empty:
    st.warning("No sessions for this player up to that date.")
    st.stop()
colours = ui.source_colours(m.sort_values("date")["source"])
basis = pm["threshold_basis"].iloc[-1]
st.caption(f"HSR from {pm['hsr_threshold'].iloc[-1] * 3.6:.1f} km/h and sprint from {pm['sprint_threshold'].iloc[-1] * 3.6:.1f} km/h"
           + (f" (max speed {basis})" if basis else "") + f" · sources: " + ", ".join(pm["source"].unique())
           + " · systems: " + ", ".join(pm["system"].unique()))

# ------------------------------------------------------------------ headline
last7 = pm[pm["date"] > ref - pd.Timedelta(days=7)]
last28 = pm[pm["date"] > ref - pd.Timedelta(days=28)]
weeks = 4
st.subheader("Last 7 days against the 4-week weekly average")
k = st.columns(5)
for col, (lab, f) in zip(k, [("Sessions", "count"), ("Distance (m)", "distance_m"), ("HSR (m)", "hsr_m"),
                             ("Sprint (m)", "sprint_m"), ("Accels + decels", "acc_dec")]):
    if f == "count":
        a, b = len(last7), len(last28) / weeks
    elif f == "acc_dec":
        a, b = (last7["accels"] + last7["decels"]).sum(), (last28["accels"] + last28["decels"]).sum() / weeks
    else:
        a, b = last7[f].sum(), last28[f].sum() / weeks
    col.metric(lab, f"{a:,.0f}", f"{(a / b - 1) * 100:+.0f}% vs weekly avg" if b else None, delta_color="off")

# ------------------------------------------------------------------ timeline
st.subheader("Every session, every source")
metric_opts = {"Distance (m)": "distance_m", "HSR (m)": "hsr_m", "Sprint (m)": "sprint_m", "HSR efforts": "hsr_efforts",
               "Sprint efforts": "sprint_efforts", "Accelerations": "accels", "Decelerations": "decels",
               "Metres per minute": "m_per_min", "Max speed (m/s)": "max_speed", "Peak 1-min (m/min)": "peak_1min_m_per_min"}
mlab = st.radio("Show", list(metric_opts), horizontal=True, key="tl_metric")
col = metric_opts[mlab]
tl = pm[pm["date"] > ref - pd.Timedelta(days=42)].copy()
tl["label"] = tl["type"].fillna("")
fig = go.Figure()
for src, g in tl.groupby("source", sort=False):
    fig.add_bar(x=g["date"], y=g[col], name=src, marker_color=colours.get(src, ui.GOLD), text=g["label"],
                textposition="outside", textfont=dict(size=10, color=ui.GREY),
                customdata=g[["start", "minutes", "system"]],
                hovertemplate="%{x|%a %d %b} %{customdata[0]}<br>%{y:,.1f}<br>%{customdata[1]} min · %{customdata[2]}<extra>%{fullData.name}</extra>")
fig.update_layout(barmode="stack", xaxis_title=None, yaxis_title=mlab, bargap=0.25)
st.plotly_chart(ui.style(fig, 400), width="stretch")
st.caption("Last six weeks up to the chosen date. Bar colour is the source (club, loan club, camp); labels are session types.")

# ------------------------------------------------------------------ by source
st.subheader("Same kind of session, different source")
st.caption("Average per session, by source and session type. Set session types on the Upload page.")
agg = pm.groupby(["type", "source", "system"]).agg(
    sessions=("session", "count"), minutes=("minutes", "mean"), distance_m=("distance_m", "mean"), m_per_min=("m_per_min", "mean"),
    hsr_m=("hsr_m", "mean"), sprint_m=("sprint_m", "mean"), accels=("accels", "mean"), decels=("decels", "mean"),
    max_speed=("max_speed", "max"), peak_1min=("peak_1min_m_per_min", "max")).round(1).reset_index()
for c_ in ("distance_m", "hsr_m", "sprint_m", "accels", "decels", "minutes", "peak_1min"):
    agg[c_] = agg[c_].round(0).astype(int)
st.dataframe(ui.nice(agg), hide_index=True, width="stretch")

band_cols = [c_ for c_ in pm.columns if c_.startswith(("accels ≥", "decels ≥"))]
if band_cols:
    st.subheader("Accelerations and decelerations by band")
    st.caption(f"Average per session. Every band counted the same way for every file: lasting at least {th.min_accel_s:g} s, "
               f"after {th.smooth_s:g} s of speed smoothing. Set the bands in the sidebar.")
    bt = pm.groupby(["type", "source"])[band_cols].mean().round(1).reset_index()
    bt.columns = [("Accels " + c_[8:] + " m/s²") if c_.startswith("accels ≥") else ("Decels " + c_[8:] + " m/s²") if c_.startswith("decels ≥") else c_
                  for c_ in bt.columns]
    st.dataframe(ui.nice(bt), hide_index=True, width="stretch")

c1, c2 = st.columns(2)
with c1:
    st.subheader("Where the running happens, by source")
    zl = [z for z in th.zone_labels()]
    zd = pm.groupby("source")[zl].mean().reset_index().melt(id_vars="source", var_name="zone", value_name="m")
    zd = zd[~zd["zone"].str.contains("Standing|Walking")]
    zd["zone"] = zd["zone"].str.replace(r" (\d[\d.]*–[\d.]+|>[\d.]+) km/h$", r"<br>\1 km/h", regex=True)
    f2 = px.bar(zd, x="zone", y="m", color="source", barmode="group", color_discrete_map=colours,
                labels={"zone": "Speed zone", "m": "Metres per session (average)", "source": ""})
    st.plotly_chart(ui.style(f2, 340), width="stretch")
    st.caption("Average distance per session in each speed zone (standing and walking left out where the zones have them). Lower top-zone running at one "
               "source can mean less high-speed exposure there, or a device that reads lower at speed: check the system.")
with c2:
    st.subheader("Peak intensity")
    labels = {f"{r.date:%a %d %b} {r.start} · {r.source} · {r.type}": r.session for r in pm.iloc[::-1].itertuples()}
    pick = labels[st.selectbox("Session", list(labels), key="pk")]
    pc = peak_curve(prep, pick)
    best = pd.DataFrame([peak_curve(prep, s)["m_per_min"].values for s in pm["session"]]).max()
    f3 = go.Figure()
    f3.add_scatter(x=pc["window_s"] / 60, y=pc["m_per_min"], name="This session", mode="lines+markers", line=dict(color=ui.GOLD))
    f3.add_scatter(x=pc["window_s"] / 60, y=best.values, name="Best across all sessions", mode="lines", line=dict(color=ui.GREY, dash="dot"))
    f3.update_layout(xaxis_title="Window (minutes)", yaxis_title="Best m/min")
    st.plotly_chart(ui.style(f3, 300), width="stretch")
    st.caption("The highest running rate the player held for 30 s up to 10 min. Useful for setting camp drill intensities.")

# ------------------------------------------------------------------ table + export
st.subheader("All sessions")
show = pm.drop(columns=["session", "file"], errors="ignore").copy()
show["date"] = show["date"].dt.date
st.dataframe(ui.nice(show), hide_index=True, width="stretch", height=320)
c = st.columns(2)
c[0].download_button("Download sessions (CSV)", show.to_csv(index=False).encode(), f"{player}_sessions.csv", "text/csv")
if c[1].button("Prepare player profile (PDF)"):
    from passport.report import player_pdf
    with st.spinner("Building the PDF..."):
        ss.pdf = (player, player_pdf(player, pm, prep, th, ref, colours))
if ss.get("pdf") and ss.pdf[0] == player:
    c[1].download_button("Download player profile (PDF)", ss.pdf[1], f"{player}_GPS_passport.pdf", "application/pdf")
