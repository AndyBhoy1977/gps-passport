"""Bits shared by every page: the threshold sidebar, loading, the cached calculations and chart styling."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from .loader import SYSTEMS, detect_system, guess_columns, load_gps, read_csv_any, sample_rate, split_sessions, _read_text, meta_player
from .metrics import Thresholds, prepare, session_metrics

ROOT = Path(__file__).resolve().parents[1]
GOLD, GREY, WHITE, BG, PANEL = "#C9A24A", "#A3A3A3", "#FFFFFF", "#0A0A0A", "#141414"
# one colour per data source, in the order sources appear
SOURCE_COLOURS = ["#C9A24A", "#5B8DEF", "#6A9F7E", "#E07A5F", "#B68CE0", "#E8C872", "#7FC8C2"]
SESSION_TYPES = ["Training", "Match", "MD-4", "MD-3", "MD-2", "MD-1", "MD+1", "Top-up", "Rehab", "Camp"]

ss = st.session_state


def page_setup(title: str) -> None:
    st.markdown("""<style>
    [data-testid="stMetricValue"]{font-size:1.6rem}
    .small{color:#A3A3A3;font-size:0.85rem}
    </style>""", unsafe_allow_html=True)


def hosted() -> bool:
    try:
        host = st.context.headers.get("host", "")
    except Exception:
        host = ""
    return "streamlit.app" in host


def data_notice() -> None:
    if hosted():
        st.warning("This is the hosted demo. Use the sample data or made-up files only: never upload real player data here. "
                   "For real data, run the app on your own machine or your organisation's approved server.")


def thresholds_sidebar() -> Thresholds:
    """The one set of rules every session is measured against. Stored in session state so every page shares it."""
    from .metrics import PRESETS
    th: Thresholds = ss.get("th") or Thresholds()
    with st.sidebar:
        st.markdown("### Thresholds")
        st.caption("Every file is recalculated with these, whatever system or club it came from.")
        opts = list(PRESETS) + ["Custom"]
        pick = st.selectbox("Starting point", opts, index=opts.index(ss.get("preset", opts[0])), key="th_preset",
                            help="A preset fills in the speed zones and the HSR and sprint thresholds. You can still change any of them.")
        if pick != ss.get("preset"):
            ss.preset = pick
            if pick in PRESETS:  # load the preset into the inputs
                pr = PRESETS[pick]
                th.zones, th.zone_names = [x / 3.6 for x in pr["zones"]], list(pr["names"])
                th.hsr, th.sprint = pr["hsr"] / 3.6, pr["sprint"] / 3.6
            ss.preset_v = ss.get("preset_v", 0) + 1  # fresh inputs that start from the preset's values
        if pick in PRESETS:
            st.caption(PRESETS[pick]["note"])
        v = ss.get("preset_v", 0)
        mode = st.radio("Speed thresholds", ["Same for everyone (km/h)", "% of each player's max speed"],
                        index=0 if th.mode == "absolute" else 1, key="th_mode")
        th.mode = "absolute" if mode.startswith("Same") else "relative"
        if th.mode == "absolute":
            c = st.columns(2)
            th.hsr = c[0].number_input("HSR from (km/h)", 10.0, 32.0, round(th.hsr * 3.6, 2), 0.1, key=f"th_hsr_{v}") / 3.6
            th.sprint = c[1].number_input("Sprint from (km/h)", 14.0, 36.0, round(th.sprint * 3.6, 2), 0.1, key=f"th_spr_{v}") / 3.6
            st.caption(f"= {th.hsr:.2f} m/s and {th.sprint:.2f} m/s")
        else:
            c = st.columns(2)
            th.hsr_pct = c[0].number_input("HSR from (% max)", 40.0, 95.0, th.hsr_pct, 1.0, key="th_hsrp")
            th.sprint_pct = c[1].number_input("Sprint from (% max)", 50.0, 100.0, th.sprint_pct, 1.0, key="th_sprp")
            st.caption("Max speed comes from the tested value if you enter one on the Players page, "
                       "otherwise from the player's highest speed in the uploaded data.")
        th.min_effort_s = st.number_input("HSR / sprint effort must last at least (s)", 0.0, 3.0, th.min_effort_s, 0.1, key="th_eff")
        c = st.columns(2)
        th.accel = c[0].number_input("Accel from (m/s²)", 1.0, 6.0, th.accel, 0.25, key="th_acc")
        th.decel = c[1].number_input("Decel from (m/s²)", 1.0, 6.0, th.decel, 0.25, key="th_dec",
                                     help="Entered as a positive number: 3 means −3 m/s² or harsher.")
        with st.expander("Speed zones, accel bands and filters"):
            z = st.text_input("Zone lower bounds (km/h, comma-separated)", ", ".join(f"{x * 3.6:g}" for x in th.zones), key=f"th_z_{v}")
            try:
                zz = sorted({float(x) for x in z.split(",") if x.strip()})
                zz = zz if zz and zz[0] == 0 else [0.0] + zz
                if [round(x / 3.6, 6) for x in zz] != [round(x, 6) for x in th.zones]:
                    th.zones, th.zone_names = [x / 3.6 for x in zz], []
            except ValueError:
                st.error("Zones must be numbers, e.g. 0, 7.2, 14.4, 19.8, 25.2")
            bands = st.text_input("Also count accels and decels at (m/s², comma-separated)", ", ".join(f"{x:g}" for x in th.accel_bands), key="th_bands",
                                  help="Each club bands accelerations differently. Every band here is counted for every file.")
            try:
                th.accel_bands = sorted({float(x) for x in bands.split(",") if x.strip()})
            except ValueError:
                st.error("Bands must be numbers, e.g. 2, 3, 4")
            th.min_accel_s = st.number_input("Accel/decel must last at least (s)", 0.0, 2.0, th.min_accel_s, 0.1, key="th_macc")
            th.smooth_s = st.number_input("Speed smoothing before accel (s)", 0.1, 2.0, th.smooth_s, 0.1, key="th_sm",
                                          help="Acceleration counts depend heavily on smoothing. Keep it fixed when comparing players.")
            th.glitch = st.number_input("Glitch filter: ignore speeds above (m/s)", 9.0, 13.0, th.glitch, 0.5, key="th_gl")
            th.max_gap = st.number_input("Lost signal: gaps longer than (s)", 0.2, 5.0, th.max_gap, 0.1, key="th_gap")
    ss.th = th
    return th


# ------------------------------------------------------------------ loading
def file_signature(name: str, data: bytes) -> str:
    return hashlib.sha1(name.encode() + data[:200000] + str(len(data)).encode()).hexdigest()[:12]


def inspect_file(name: str, data: bytes) -> dict:
    """Guess everything we can about one uploaded file."""
    text = data.decode("utf-8", errors="replace")
    head = read_csv_any(io.StringIO(text[:400000]))
    cols = guess_columns(head)
    player = None
    if not cols["player"]:
        player = meta_player(text) or Path(name).stem
    unit = "km/h" if cols["speed"] and "km" in cols["speed"].lower() else "m/s"
    return {"file": name, "columns": list(head.columns), "time": cols["time"], "speed": cols["speed"], "hr": cols.get("hr"),
            "player_col": cols["player"], "player": player, "unit": unit,
            "system": detect_system(text, list(head.columns)), "sig": "|".join(head.columns)}


@st.cache_data(show_spinner=False, max_entries=64)
def load_one(name: str, data: bytes, time_col: str, speed_col: str, player_col: str | None, unit: str,
             player_name: str | None, hr_col: str | None = None) -> pd.DataFrame:
    g = load_gps([(name, io.BytesIO(data))], time_col, speed_col, player_col, unit, hr_col)
    if player_name:
        g["player"] = player_name
    g["player"] = g["player"].astype(str)
    return g


def build(files: list[tuple[str, bytes]], table: pd.DataFrame, mapping: dict, gap_min: float) -> None:
    """Load every file with its mapping and tags, split into sessions, store in session state."""
    parts = []
    for name, data in files:
        row = table[table["file"] == name].iloc[0]
        mp = mapping[row["sig"]]
        g = load_one(name, data, mp["time"], mp["speed"], mp["player_col"], mp["unit"],
                     None if mp["player_col"] else (row["player"] or Path(name).stem), mp.get("hr"))
        g["source"], g["system"], g["file"] = row["source"], row["system"], name
        parts.append(g)
    allg = pd.concat(parts, ignore_index=True)
    allg = split_sessions(allg, gap_min=gap_min)
    info = allg.groupby("session").agg(source=("source", "first"), system=("system", "first"), file=("file", "first")).reset_index()
    info["hz"] = allg.groupby("session")["t"].apply(sample_rate).values
    info["has_hr"] = (allg.groupby("session")["hr"].apply(lambda h: h.notna().mean() > 0.5).values if "hr" in allg else False)
    ss.raw = allg[["player", "t", "speed", "session"] + (["hr"] if "hr" in allg else [])]
    ss.info = info
    ss.pop("prep", None)
    ss.pop("prep_key", None)


def metrics() -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """(per-sample prepared data, per-session metrics) for the current thresholds; recomputed only when they change."""
    if "raw" not in ss:
        return None, None
    th: Thresholds = ss.th
    from .people import apply_testing, roster
    roster(ss, sorted(map(str, ss.raw["player"].unique())))
    apply_testing(ss, th)
    pkey = (th.glitch, th.max_gap, th.smooth_s, len(ss.raw))
    if ss.get("prep_key") != pkey:
        with st.spinner("Recalculating every session with your thresholds..."):
            ss.prep = prepare(ss.raw, th)
            ss.prep_key = pkey
    mkey = (repr(th), len(ss.raw), tuple(ss.info["source"]), tuple(ss.info.get("type", [])))
    if ss.get("m_key") != mkey:
        info = ss.info.drop(columns=["hz", "has_hr"], errors="ignore")
        ss.m = session_metrics(ss.prep, th, info)
        ss.m_key = mkey
    return ss.prep, ss.m


LABELS = {
    "type": "Session type", "source": "Source", "system": "GPS system", "sessions": "Sessions", "minutes": "Minutes",
    "distance_m": "Distance (m)", "m_per_min": "m/min", "hsr_m": "HSR (m)", "sprint_m": "Sprint (m)",
    "hsr_efforts": "HSR efforts", "sprint_efforts": "Sprint efforts", "accels": "Accels", "decels": "Decels",
    "max_speed": "Top speed (m/s)", "peak_1min": "Best 1-min (m/min)", "peak_1min_m_per_min": "Best 1-min (m/min)",
    "peak_3min_m_per_min": "Best 3-min (m/min)", "peak_5min_m_per_min": "Best 5-min (m/min)",
    "peak_1min_hsr_m_per_min": "Best 1-min HSR (m/min)", "peak_3min_hsr_m_per_min": "Best 3-min HSR (m/min)",
    "peak_5min_hsr_m_per_min": "Best 5-min HSR (m/min)", "hsr_threshold": "HSR from (m/s)", "sprint_threshold": "Sprint from (m/s)",
    "threshold_basis": "Max speed used", "hz": "Hz", "signal_lost_pct": "Signal lost %", "glitches": "Glitch samples",
    "glitch_samples": "Glitch samples", "player": "Player", "date": "Date", "start": "Start", "matches": "Matches",
    "best_1min": "Best 1-min (m/min)", "last_session": "Last session", "systems": "GPS systems",
}


def nice(df: pd.DataFrame) -> pd.DataFrame:
    """Readable column names for display tables."""
    def lab(c):
        if c in LABELS:
            return LABELS[c]
        for days in ("7d", "28d"):
            if c.endswith("_" + days):
                return f"{LABELS.get(c[:-len(days) - 1], c[:-len(days) - 1].title())} · {days[:-1]} d"
        return c
    return df.rename(columns={c: lab(c) for c in df.columns})


def source_colours(sources) -> dict:
    order = list(dict.fromkeys(sources))
    return {s: SOURCE_COLOURS[i % len(SOURCE_COLOURS)] for i, s in enumerate(order)}


def style(fig, height=380):
    fig.update_layout(template="plotly_dark", paper_bgcolor=BG, plot_bgcolor=PANEL, height=height,
                      font=dict(family="Inter, sans-serif", color=WHITE), margin=dict(l=10, r=10, t=40, b=10),
                      legend=dict(orientation="h", y=1.08, x=0))
    fig.update_xaxes(gridcolor="#262626")
    fig.update_yaxes(gridcolor="#262626")
    return fig


def need_data() -> bool:
    if "raw" not in ss:
        st.info("Load some files on the **Upload** page first (or tick *Use sample data* there).")
        return True
    return False


def headline(s: dict) -> None:
    """Show a summary from passport.summary: the headline with its second half in gold, facts split by slashes, then notes."""
    import html
    st.markdown(f"<div style='font-size:1.55rem;font-weight:700;line-height:1.3;margin:0.2rem 0 0.4rem'>{html.escape(s['head'])} "
                f"<span style='color:{GOLD}'>{html.escape(s['accent'])}</span></div>", unsafe_allow_html=True)
    if s["facts"]:
        st.markdown(f"<div style='color:{GREY};font-size:1rem;margin-bottom:0.4rem'>" + " &nbsp;/&nbsp; ".join(html.escape(f) for f in s["facts"]) + "</div>",
                    unsafe_allow_html=True)
    for n in s["notes"]:
        st.markdown(f"<div style='font-size:0.92rem;margin:0.15rem 0'><span style='color:#E07A5F'>●</span>&nbsp; {html.escape(n)}</div>",
                    unsafe_allow_html=True)


def coverage_chart(m, ref, colours, player=None, days=None):
    """A strip per player and source: one mark for every day that source sent data."""
    import plotly.graph_objects as go
    d = m[m["date"] <= ref]
    if player is not None:
        d = d[d["player"] == player]
    if days:
        d = d[d["date"] > ref - pd.Timedelta(days=days)]
    day = d.groupby(["player", "source", "date"]).agg(n=("session", "count"), types=("type", lambda x: ", ".join(dict.fromkeys(x))),
                                                     system=("system", "first"), hr=("hr_avg", lambda x: x.notna().any())).reset_index()
    rows = list(dict.fromkeys((day.sort_values(["player", "date"])[["player", "source"]].itertuples(index=False, name=None))))
    lab = {r: (r[1] if player else f"{r[0]} · {r[1]}") for r in rows}
    fig = go.Figure()
    for src in dict.fromkeys(day.sort_values("date")["source"]):
        g = day[day["source"] == src]
        fig.add_scatter(x=g["date"], y=[lab[(p, s)] for p, s in zip(g["player"], g["source"])], mode="markers", name=src,
                        marker=dict(symbol="square", size=13, color=colours.get(src, GOLD)),
                        customdata=np.stack([g["player"], g["types"], g["system"], np.where(g["hr"], "heart rate", "no heart rate")], axis=1),
                        hovertemplate="%{customdata[0]} · %{x|%a %d %b}<br>%{customdata[1]}<br>" + src + " · %{customdata[2]} · %{customdata[3]}<extra></extra>")
    fig.add_vline(x=ref, line_dash="dot", line_color=GREY)
    fig.update_layout(yaxis=dict(autorange="reversed", title=None, categoryorder="array", categoryarray=[lab[r] for r in rows]),
                      xaxis=dict(tickformat="%d %b"), showlegend=player is None, legend=dict(orientation="h", y=-0.25, x=0))
    return style(fig, 110 + 38 * len(rows))
