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
from passport import people  # noqa: E402
from passport import summary  # noqa: E402

ss = st.session_state
ui.page_setup("Players")
th = ui.thresholds_sidebar()
st.title("Player profile")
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
pm = pm[pm["date"] <= ref]
if pm.empty:
    st.warning("No sessions for this player up to that date.")
    st.stop()
colours = ui.source_colours(m.sort_values("date")["source"])
basis = pm["threshold_basis"].iloc[-1]
people.roster(ss, players)
d = people.details(ss, player)
h1, h2 = st.columns([1, 6], vertical_alignment="center")
h1.image(people.photo(ss, player), width=130)
with h2:
    st.markdown(f"## {player}" + (f"  <span style='color:#A3A3A3;font-weight:400'>#{d['number']}</span>" if d["number"] else ""),
                unsafe_allow_html=True)
    bits = [d["position"]] if d["position"] else []
    bits.append(f"{len(pm)} sessions from {pm['date'].min():%d %b} to {pm['date'].max():%d %b}")
    st.markdown(" · ".join(bits))
    chips = " ".join(f"<span style='display:inline-block;padding:2px 10px;margin:2px 4px 2px 0;border-radius:99px;"
                     f"border:1px solid {colours.get(src_, '#C9A24A')};font-size:0.85rem'>{src_}</span>" for src_ in pm["source"].unique())
    st.markdown(chips, unsafe_allow_html=True)
st.caption(f"HSR from {pm['hsr_threshold'].iloc[-1] * 3.6:.1f} km/h and sprint from {pm['sprint_threshold'].iloc[-1] * 3.6:.1f} km/h"
           + (f" (max speed {basis})" if basis else "") + f" · sources: " + ", ".join(pm["source"].unique())
           + " · systems: " + ", ".join(pm["system"].unique()))

tst = people.testing(ss, player)
ui.headline(summary.player_summary(m, ref, player, tst, th.near_max_pct))

# ------------------------------------------------------------------ coverage
with st.expander("What we have for this player", expanded=False):
    st.caption("Every club, federation or camp that has sent data for this player: what system, which dates, how recent, "
               "and what's missing. Check this before reading anything else.")
    cv = summary.coverage(m, ref, player).drop(columns=["player"])
    st.dataframe(ui.nice(cv), hide_index=True, width="stretch",
                 column_config={"first": st.column_config.DateColumn("First day", format="DD MMM"),
                                "last": st.column_config.DateColumn("Last day", format="DD MMM"),
                                "days_since_last": st.column_config.NumberColumn("Days since last"),
                                "days_with_data": st.column_config.NumberColumn("Days with data"),
                                "longest_gap_days": st.column_config.NumberColumn("Longest gap (days)"),
                                "hz": st.column_config.NumberColumn("Hz", format="%.0f"),
                                "heart_rate": "Heart rate", "signal_lost_pct": st.column_config.NumberColumn("Signal lost (%)")})
    st.plotly_chart(ui.coverage_chart(m, ref, colours, player), width="stretch")

# ------------------------------------------------------------------ testing data
with st.expander("Testing data" + ("" if (tst["max_speed_kmh"] or tst["max_hr"]) else " (none entered yet)"),
                 expanded=not (tst["max_speed_kmh"] or tst["max_hr"])):
    st.caption("From your own testing. Every club's sessions are then reported against these values. In "
               "'% of each player's max speed' mode, the speed thresholds use the tested max speed too.")
    with st.form(f"test_{player}", border=False):
        t1, t2, t3 = st.columns(3)
        vs = t1.number_input("Max speed (km/h)", 0.0, 40.0, float(tst["max_speed_kmh"] or 0.0), 0.1, help="0 = not tested")
        hm = t2.number_input("Max heart rate (bpm)", 0, 230, int(tst["max_hr"] or 0), 1, help="0 = not tested")
        td = t3.date_input("Date tested", tst["date"], format="DD/MM/YYYY")
        if st.form_submit_button("Save testing data"):
            r_ = ss.roster.copy()
            i_ = r_.index[r_["player"] == player][0]
            r_.loc[i_, "test_max_speed_kmh"] = vs or None
            r_.loc[i_, "test_max_hr"] = hm or None
            r_.at[i_, "test_date"] = td
            ss.roster = r_
            st.rerun()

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

# ------------------------------------------------------------------ against testing data
if tst["max_speed_kmh"] or tst["max_hr"]:
    st.subheader("Against testing data")
    w28 = pm[pm["date"] > ref - pd.Timedelta(days=28)]
    w7 = pm[pm["date"] > ref - pd.Timedelta(days=7)]
    note = f"Tested {pd.Timestamp(tst['date']):%d %b %Y}" if tst["date"] else "Test date not entered"
    if tst["date"]:
        age = (ref - pd.Timestamp(tst["date"])).days
        note += f" ({age} days before {ref:%d %b})"
    st.caption(note + ". Last 28 days, every source.")
    cc = st.columns(4)
    if tst["max_speed_kmh"]:
        best = w28["max_speed"].max() * 3.6
        cc[0].metric("Top speed in the data", f"{best:.1f} km/h", f"{100 * best / tst['max_speed_kmh']:.0f}% of tested {tst['max_speed_kmh']:g}", delta_color="off", delta_arrow="off")
        ne = int(w28["near_max_efforts"].sum())
        cc[1].metric(f"Efforts ≥{th.near_max_pct:g}% of tested max", ne)
        hit = pm[pm["near_max_efforts"] > 0]
        cc[2].metric(f"Days since an effort ≥{th.near_max_pct:g}%", (ref - hit["date"].max()).days if len(hit) else "None in data")
    if tst["max_hr"]:
        w28h = w28.dropna(subset=["hr_peak"])
        if len(w28h):
            col85 = f"min_above_{th.hr_pcts[0]:g}pct_hrmax"
            cc[3].metric(f"Minutes ≥{th.hr_pcts[0]:g}% HRmax", f"{w7[col85].sum():.0f} · {w28[col85].sum():.0f}",
                         "last 7 days · 28 days", delta_color="off", delta_arrow="off")
        else:
            cc[3].metric("Heart rate", "Not in these exports")
    # flags
    if tst["max_speed_kmh"] and (pm["pct_test_speed"] > 100.5).any():
        over = pm[pm["pct_test_speed"] > 100.5].sort_values("pct_test_speed").iloc[-1]
        st.warning(f"Top speed of {over['max_speed'] * 3.6:.1f} km/h on {over['date']:%d %b} ({over['source']}, {over['system']}) is above the "
                   f"tested {tst['max_speed_kmh']:g} km/h. Either the test is due again, or that session has a data spike: check the footage or the file.")
    if tst["max_hr"] and (pm["hr_peak"] > tst["max_hr"] + 1).any():
        over = pm[pm["hr_peak"] > tst["max_hr"] + 1].sort_values("hr_peak").iloc[-1]
        st.warning(f"Heart rate reached {over['hr_peak']:.0f} bpm on {over['date']:%d %b} ({over['source']}), above the tested max of "
                   f"{tst['max_hr']:g} bpm. The test may underestimate it, or the strap gave a spike.")
    no_hr = pm[pm["hr_avg"].isna()]["source"].unique()
    if tst["max_hr"] and len(no_hr):
        st.caption("No heart rate in the exports from: " + ", ".join(no_hr) + ".")
    g1, g2 = st.columns(2)
    if tst["max_speed_kmh"]:
        with g1:
            fs = go.Figure()
            for src_, g_ in w28.groupby("source", sort=False):
                fs.add_bar(x=g_["date"], y=g_["pct_test_speed"], name=src_, marker_color=colours.get(src_, ui.GOLD),
                           customdata=g_[["start", "type"]],
                           hovertemplate="%{x|%a %d %b} %{customdata[0]} · %{customdata[1]}<br>%{y:.0f}% of tested max<extra>%{fullData.name}</extra>")
            fs.add_hline(y=th.near_max_pct, line_dash="dot", line_color=ui.GREY, annotation_text=f"{th.near_max_pct:g}%", annotation_font_color=ui.GREY)
            fs.add_hline(y=100, line_color=ui.GREY, annotation_text="tested max", annotation_font_color=ui.GREY)
            fs.update_layout(title="Top speed each session, % of tested max", yaxis_title="% of tested max speed", yaxis_range=[0, 110], barmode="group")
            st.plotly_chart(ui.style(fs, 330), width="stretch")
    if tst["max_hr"]:
        zc = [c_ for c_ in pm.columns if c_.startswith("HR Z")]
        wz = w28.dropna(subset=["hr_peak"])
        with g2:
            if len(wz):
                fz = go.Figure()
                shades = ["#3A3A3A", "#5C5C5C", "#8A7A50", "#C9A24A", "#E07A5F"]
                for i_, zc_ in enumerate(zc):
                    fz.add_bar(x=wz["date"], y=wz[zc_], name=zc_.replace("HR ", ""), marker_color=shades[i_ % len(shades)],
                               customdata=wz[["start", "source"]],
                               hovertemplate="%{x|%a %d %b} %{customdata[0]} · %{customdata[1]}<br>%{y:.0f} min<extra>%{fullData.name}</extra>")
                fz.update_layout(title="Minutes in heart-rate zones (% of tested max)", barmode="stack", yaxis_title="Minutes", xaxis_title=None)
                ui.style(fz, 330)
                fz.update_layout(legend=dict(orientation="h", y=-0.18, x=0, traceorder="normal", bgcolor="rgba(0,0,0,0)"), margin=dict(b=70))
                st.plotly_chart(fz, width="stretch")
            else:
                st.info("No heart rate in this player's exports for the last 28 days.")

# ------------------------------------------------------------------ weekly workload
st.subheader("Weekly workload")
wl_opts = {"Distance (m)": "distance_m", "HSR (m)": "hsr_m", "Sprint (m)": "sprint_m", "Accelerations": "accels",
           "Decelerations": "decels", "Minutes": "minutes"}
if tst["max_hr"] and pm["hr_peak"].notna().any():
    wl_opts[f"Minutes ≥{th.hr_pcts[0]:g}% HRmax"] = f"min_above_{th.hr_pcts[0]:g}pct_hrmax"
wl = st.radio("Measure", list(wl_opts), horizontal=True, key="wl_metric")
wcol = wl_opts[wl]
wk = pm.copy()
wk["week"] = wk["date"] - pd.to_timedelta(wk["date"].dt.weekday, unit="D")
ww = wk.groupby(["week", "source"])[wcol].sum().reset_index()
fw = go.Figure()
for src_, g_ in ww.groupby("source", sort=False):
    fw.add_bar(x=g_["week"], y=g_[wcol], name=src_, marker_color=colours.get(src_, ui.GOLD),
               hovertemplate="Week of %{x|%d %b}<br>%{y:,.0f}<extra>%{fullData.name}</extra>")
avg = wk.groupby("week")[wcol].sum().mean()
fw.add_hline(y=avg, line_dash="dot", line_color=ui.GREY, annotation_text="weekly average", annotation_font_color=ui.GREY)
weeks_ = sorted(wk["week"].unique())
fw.update_layout(barmode="stack", xaxis_title="Week starting (Monday)", yaxis_title=wl,
                 xaxis=dict(tickmode="array", tickvals=weeks_, ticktext=[pd.Timestamp(x).strftime("%d %b") for x in weeks_]))
st.plotly_chart(ui.style(fw, 320), width="stretch")
wtab = wk.groupby("week").agg(sessions=("session", "count"), minutes=("minutes", "sum"), distance_m=("distance_m", "sum"),
                              hsr_m=("hsr_m", "sum"), sprint_m=("sprint_m", "sum"), accels=("accels", "sum"),
                              decels=("decels", "sum"), sources=("source", lambda x: ", ".join(dict.fromkeys(x)))).reset_index()
wtab["week"] = wtab["week"].dt.strftime("%d %b")
wtab = wtab.round(0)
st.dataframe(ui.nice(wtab.rename(columns={"week": "Week starting", "sources": "Sources"})), hide_index=True, width="stretch")
st.caption("Weekly totals across every source, all recalculated with the same thresholds. A week split between club and "
           "camp shows both colours.")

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
    bt.columns = [("Accels " + c_[7:] + " m/s²") if c_.startswith("accels ≥") else ("Decels " + c_[7:] + " m/s²") if c_.startswith("decels ≥") else c_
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
        ss.pdf = (player, player_pdf(player, pm, prep, th, ref, colours, photo=people.photo(ss, player), details={**d, "testing": tst}))
if ss.get("pdf") and ss.pdf[0] == player:
    c[1].download_button("Download player profile (PDF)", ss.pdf[1], f"{player}_GPS_passport.pdf", "application/pdf")
