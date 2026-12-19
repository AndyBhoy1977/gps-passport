"""Everyone side by side: what each player has done in the last 7 and 28 days, wherever they did it."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from passport import ui  # noqa: E402
from passport.metrics import rolling_load  # noqa: E402
from passport import people  # noqa: E402
from passport import summary  # noqa: E402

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

mshort = {"HSR (m)": "HSR", "Distance (m)": "distance", "Sprint (m)": "sprint distance", "Accelerations": "accelerations",
          "Decelerations": "decelerations"}[mlab]
w = m[(m["date"] > ref - pd.Timedelta(days=days)) & (m["date"] <= ref)]

ui.headline(summary.squad_summary(m, ref, col, mshort if mshort == "HSR" else mshort.capitalize()))

st.subheader("What we have for each player")
st.caption("Every source for every player: which club, federation or camp sent it, from which system, over which dates, and how recent "
           "it is. The first thing to check when a loan club's or a club's export comes in.")
cv = summary.coverage(m, ref)
st.dataframe(ui.nice(cv[["player", "source", "system", "first", "last", "days_since_last", "days_with_data", "sessions", "matches",
                         "longest_gap_days", "heart_rate"]]), hide_index=True, width="stretch",
             column_config={"first": st.column_config.DateColumn("First day", format="DD MMM"),
                            "last": st.column_config.DateColumn("Last day", format="DD MMM"),
                            "days_since_last": st.column_config.NumberColumn("Days since last"),
                            "days_with_data": st.column_config.NumberColumn("Days with data"),
                            "longest_gap_days": st.column_config.NumberColumn("Longest gap (days)"), "heart_rate": "Heart rate"})
with st.expander("Coverage timeline"):
    st.plotly_chart(ui.coverage_chart(m, ref, colours), width="stretch")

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


# ------------------------------------------------------------------ daily calendar
st.subheader(f"Who did what, and where: last 28 days of {mshort}")
st.caption("One row per player, one square per day. Colour is the day's total, an outline shows which club or camp the data came "
           "from, and M marks a match. Empty squares are days with no data, which may be rest or may be a club that didn't send that day.")
days28 = pd.date_range(ref - pd.Timedelta(days=27), ref, freq="D")
w28 = m[(m["date"] > ref - pd.Timedelta(days=28)) & (m["date"] <= ref)]
day = w28.groupby(["player", "date"]).agg(val=(col, "sum"), src=("source", lambda x: " + ".join(dict.fromkeys(x))),
                                          match=("type", lambda x: (x == "Match").any()),
                                          types=("type", lambda x: ", ".join(dict.fromkeys(x)))).reset_index()
prow = list(reversed(players))
z = np.full((len(prow), len(days28)), np.nan)
hover = np.full(z.shape, "", dtype=object)
txt = np.full(z.shape, "", dtype=object)
for r_ in day.itertuples():
    i_, j_ = prow.index(r_.player), days28.get_loc(r_.date)
    z[i_, j_] = r_.val
    hover[i_, j_] = f"{r_.player}<br>{r_.date:%a %d %b}<br>{r_.types}<br>{r_.src}<br>{mlab}: {r_.val:,.0f}"
    txt[i_, j_] = "M" if r_.match else ""
fh = go.Figure(go.Heatmap(z=z, x=days28, y=prow, text=txt, texttemplate="%{text}", textfont=dict(color="#0A0A0A", size=13),
                          customdata=hover, hovertemplate="%{customdata}<extra></extra>", xgap=3, ygap=3,
                          colorscale=[[0, "#2A2418"], [0.5, "#8A7A50"], [1, ui.GOLD]], colorbar=dict(title=mlab, thickness=12)))
# outline each day in its source's colour
for r_ in day.itertuples():
    src0 = r_.src.split(" + ")[0]
    fh.add_shape(type="rect", x0=r_.date - pd.Timedelta(hours=10), x1=r_.date + pd.Timedelta(hours=10),
                 y0=prow.index(r_.player) - 0.38, y1=prow.index(r_.player) + 0.38,
                 line=dict(color=colours.get(src0, ui.GREY), width=2.5))
for src_, c_ in colours.items():
    if src_ in set(day["src"].str.split(" \\+ ").explode()):
        fh.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=src_,
                                marker=dict(symbol="square-open", size=14, color=c_, line=dict(width=2.5))))
fh.update_layout(xaxis=dict(tickformat="%d %b", dtick=7 * 86400000, tick0=days28[0]), yaxis_title=None,
                 legend=dict(orientation="h", y=-0.25, x=0))
st.plotly_chart(ui.style(fh, 150 + 52 * len(prow)), width="stretch")

# ------------------------------------------------------------------ this week vs normal
st.subheader("Last 7 days against each player's normal")
st.caption(f"The bar is {mshort} in the 7 days up to {ref:%d %b}. The line is that player's weekly average "
           "over the previous 4 weeks, from every source. It shows who is well above or below their own recent week, "
           "which is a prompt to look, not a verdict.")
w7 = m[(m["date"] > ref - pd.Timedelta(days=7)) & (m["date"] <= ref)].groupby("player")[col].sum()
prev = m[(m["date"] > ref - pd.Timedelta(days=35)) & (m["date"] <= ref - pd.Timedelta(days=7))]
nweeks = prev.groupby("player")["date"].agg(lambda d: max(1, min(4, int(np.ceil(((ref - pd.Timedelta(days=7)) - d.min()).days / 7)))))
avg = (prev.groupby("player")[col].sum() / nweeks).reindex(players)
w7 = w7.reindex(players).fillna(0)
ratio = (w7 / avg).replace([np.inf], np.nan)
fw = go.Figure()
fw.add_bar(x=players, y=w7, name="Last 7 days", marker_color=[ui.GOLD if not (r > 1.3 or r < 0.7) else "#E07A5F" for r in ratio.fillna(1)],
           text=[f"{r:.0%}" if pd.notna(r) else "" for r in ratio], textposition="outside", textfont=dict(color=ui.WHITE),
           hovertemplate="%{x}<br>Last 7 days: %{y:,.0f}<extra></extra>")
fw.add_scatter(x=players, y=avg, mode="markers", name="Weekly average, previous 4 weeks",
               marker=dict(symbol="line-ew", size=60, line=dict(width=4, color=ui.WHITE)),
               hovertemplate="%{x}<br>Weekly average: %{y:,.0f}<extra></extra>")
fw.update_layout(yaxis_title=mlab, xaxis_title=None, legend=dict(orientation="h", y=1.12, x=0))
st.plotly_chart(ui.style(fw, 380), width="stretch")
st.caption("Percentages are last 7 days as a share of the weekly average. Bars turn orange outside 70–130%. When the 4 weeks before "
           "came from another club, this is the quickest way to see how the camp or the new club compares.")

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
    fm = go.Figure()
    mt2 = mt.assign(hsr_pm=mt["hsr_m"] / mt["minutes"])
    pal = ["#C9A24A", "#6AA584", "#E07A5F", "#7DA3C9", "#B08BC9", "#D9D9D9"]
    for k_, (p_, g_) in enumerate(mt2.groupby("player")):
        fm.add_scatter(x=g_["m_per_min"], y=g_["hsr_pm"], mode="markers", name=p_,
                       marker=dict(size=13, color=pal[k_ % len(pal)], line=dict(width=1, color="#0A0A0A"), opacity=0.9),
                       customdata=g_[["date", "source", "minutes"]],
                       hovertemplate=p_ + "<br>%{customdata[0]|%d %b} · %{customdata[1]}<br>%{customdata[2]:.0f} min<br>"
                                     "%{x:.0f} m/min · %{y:.1f} m HSR per min<extra></extra>")
    fm.update_layout(title="Match intensity: each dot is one match, from whichever club or camp", xaxis_title="Metres per minute",
                     yaxis_title="HSR metres per minute")
    st.plotly_chart(ui.style(fm, 380), width="stretch")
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
# days since key exposures
ds = []
for p_ in players:
    mp_ = m[(m["player"] == p_) & (m["date"] <= ref)]
    last = lambda q: (ref - mp_.loc[q, "date"].max()).days if q.any() else None
    ds.append({"player": p_, "Last match": last(mp_["type"] == "Match"),
               f"Last effort ≥{th.near_max_pct:g}% of tested max": last(mp_["near_max_efforts"] > 0),
               "Last session with sprinting": last(mp_["sprint_m"] > 0),
               "Last session": last(mp_["date"].notna())})
ds = pd.DataFrame(ds)
st.markdown(f"**High-speed exposure, last 28 days up to {ref:%d %b}**")
ft = go.Figure()
m28 = m[(m["date"] > ref - pd.Timedelta(days=28)) & (m["date"] <= ref)]
for p_ in players:
    g_ = m28[m28["player"] == p_]
    ft.add_scatter(x=g_["date"], y=[p_] * len(g_), mode="markers", marker=dict(symbol="line-ns", size=16, line=dict(width=2, color="#3A3A3A")),
                   hoverinfo="skip", showlegend=False)
mm_ = m28[m28["type"] == "Match"]
ft.add_scatter(x=mm_["date"], y=mm_["player"], mode="markers", name="Match", marker=dict(symbol="diamond", size=15, color=ui.GOLD),
               customdata=mm_[["source", "minutes"]], hovertemplate="%{y}<br>%{x|%a %d %b} match · %{customdata[0]}<br>%{customdata[1]:.0f} min<extra></extra>")
nm_ = m28[m28["near_max_efforts"] > 0]
ft.add_scatter(x=nm_["date"], y=nm_["player"], mode="markers", name=f"Effort ≥{th.near_max_pct:g}% of tested max",
               marker=dict(symbol="star", size=13, color="#E07A5F", line=dict(width=1, color="#0A0A0A")),
               customdata=nm_[["source", "near_max_efforts", "pct_test_speed"]],
               hovertemplate="%{y}<br>%{x|%a %d %b} · %{customdata[0]}<br>%{customdata[1]:.0f} efforts, top speed %{customdata[2]:.0f}% of tested<extra></extra>")
ft.add_scatter(x=[None], y=[None], mode="markers", name="Any session", marker=dict(symbol="line-ns", size=16, line=dict(width=2, color="#5A5A5A")))
ft.update_layout(yaxis=dict(autorange="reversed", title=None), xaxis=dict(tickformat="%d %b", range=[ref - pd.Timedelta(days=28), ref + pd.Timedelta(days=1)]),
                 legend=dict(orientation="h", y=-0.3, x=0))
st.plotly_chart(ui.style(ft, 150 + 60 * len(players)), width="stretch")
st.dataframe(ds.rename(columns=lambda c: c if c == "player" else c + " (days ago)").pipe(ui.nice), hide_index=True, width="stretch")
st.caption("Useful on day one of a camp: who hasn't played recently, and who hasn't been near their top speed. An empty cell means "
           "it isn't in the data at all, or there's no tested max speed.")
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
