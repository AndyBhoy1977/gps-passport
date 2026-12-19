"""GPS Passport: one view of a player's running, whichever club or GPS system recorded it."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from passport import ui  # noqa: E402
from passport.loader import SYSTEMS  # noqa: E402

ss = st.session_state
ui.page_setup("Upload")
th = ui.thresholds_sidebar()

st.image(str(ROOT / "assets" / "ssm-logo.png"), width=110)
st.title("GPS Passport")
st.markdown("International call-ups and loan players arrive with GPS data from clubs that use different systems and "
            "different speed bands, so their reports never line up. Upload each club's **raw export** and every session "
            "is recalculated here with **one set of thresholds**, so you compare like with like.")
ui.data_notice()


@st.cache_resource(show_spinner=False)
def sample_folder() -> Path:
    d = ROOT / "sample_data"
    try:
        d.mkdir(exist_ok=True)
        (d / ".w").write_text("ok")
        (d / ".w").unlink()
    except OSError:  # read-only deploy
        d = Path(tempfile.gettempdir()) / "gps_passport" / "sample_data"
        d.mkdir(parents=True, exist_ok=True)
    if not (d / "International_camp_Dec2026.csv").exists():
        sys.path.insert(0, str(ROOT / "tools"))
        import make_sample
        make_sample.main(d)
    return d


SAMPLE_SOURCES = {"PlayerA": "Northfield FC", "PlayerB": "Harbour Athletic (loan)",
                  "PlayerC": "Rivermouth United", "International": "International camp"}

# ------------------------------------------------------------------ 1. files
st.header("1 · Raw GPS exports")
use_sample = st.toggle("Use sample data (3 made-up players, 3 clubs, 3 export styles, plus an international camp)",
                       value=ss.get("use_sample", False))
ss.use_sample = use_sample
if use_sample:
    with st.spinner("Preparing the sample data (first time only, about 15 s)..."):
        d = sample_folder()
    paths = sorted(p for p in d.rglob("*.csv"))
    files = [(p.name, p.read_bytes()) for p in paths]
    st.caption(f"{len(files)} sample files: Player A sends one file per session, Players B and C one file for four weeks "
               "(km/h and 18 Hz), and the camp file holds all three. Layouts are mock-ups, not real vendor exports.")
else:
    ups = st.file_uploader("Raw CSV exports: one file per session, one file per player, or one file for several players",
                           type=["csv"], accept_multiple_files=True)
    files = [(u.name, u.getvalue()) for u in ups] if ups else []
    st.caption("Ask clubs for the **raw** second-by-second export (10 Hz or 18 Hz), not session summaries: "
               "summaries can't be recalculated with your thresholds.")

if not files:
    st.stop()

# inspect files, group by column layout
key = tuple((n, len(b)) for n, b in files)
if ss.get("files_key") != key:
    ss.files_key = key
    ss.inspected = [ui.inspect_file(n, b) for n, b in files]
    ss.pop("table", None)
ins = ss.inspected
layouts = {}
for i in ins:
    layouts.setdefault(i["sig"], i)

# ------------------------------------------------------------------ 2. columns
st.header("2 · Check the columns")
st.caption("Files with the same columns share one setting. The guesses are usually right; check them against the preview.")
mapping = {}
for k, (sig, ex) in enumerate(layouts.items()):
    n_files = sum(1 for i in ins if i["sig"] == sig)
    with st.expander(f"Layout {k + 1}: {ex['file']}" + (f" and {n_files - 1} more" if n_files > 1 else "") +
                     f" · {ex['system']}", expanded=False):
        cols = ex["columns"]
        c = st.columns(5)
        tcol = c[0].selectbox("Time", cols, index=cols.index(ex["time"]) if ex["time"] in cols else 0, key=f"t{k}")
        scol = c[1].selectbox("Speed", cols, index=cols.index(ex["speed"]) if ex["speed"] in cols else 0, key=f"s{k}")
        popts = ["(one player per file)"] + cols
        pcol = c[2].selectbox("Player", popts, index=popts.index(ex["player_col"]) if ex["player_col"] in popts else 0, key=f"p{k}")
        hopts = ["(no heart rate)"] + cols
        hcol = c[3].selectbox("Heart rate", hopts, index=hopts.index(ex["hr"]) if ex.get("hr") in hopts else 0, key=f"h{k}")
        unit = c[4].radio("Speed unit", ["m/s", "km/h"], index=0 if ex["unit"] == "m/s" else 1, horizontal=True, key=f"u{k}")
        mapping[sig] = {"time": tcol, "speed": scol, "player_col": None if pcol.startswith("(") else pcol, "unit": unit,
                        "hr": None if hcol.startswith("(") else hcol}

# ------------------------------------------------------------------ 3. tags
st.header("3 · Where did each file come from?")
st.caption("Source is how sessions are grouped and coloured: the club, the loan club, or the international camp. "
           "Check the GPS system: it's a guess from the file's header.")
if "table" not in ss:
    rows = []
    for i in ins:
        src = next((v for k_, v in SAMPLE_SOURCES.items() if i["file"].startswith(k_)), "") if use_sample else ""
        rows.append({"file": i["file"], "player": i["player"] or "(from column)", "source": src or "Club",
                     "system": i["system"], "sig": i["sig"]})
    ss.table = pd.DataFrame(rows)
table = st.data_editor(
    ss.table, hide_index=True, width="stretch", key="tbl", disabled=["file", "sig"],
    column_config={"sig": None, "file": st.column_config.TextColumn("File"),
                   "player": st.column_config.TextColumn("Player", help="Only used when the file has no player column"),
                   "source": st.column_config.TextColumn("Source (club / loan / camp)"),
                   "system": st.column_config.SelectboxColumn("GPS system", options=SYSTEMS)})
gap = st.slider("Start a new session after a gap of (minutes)", 10, 120, 30, 5,
                help="Long files are split into sessions at each new day and at gaps longer than this.")

if st.button("Load and calculate", type="primary"):
    with st.spinner("Reading every file and splitting it into sessions..."):
        ui.build(files, table, mapping, gap)
    ss.loaded_key = (key, repr(table.values.tolist()), repr(mapping), gap)

if "raw" not in ss:
    st.stop()
if ss.get("loaded_key") != (key, repr(table.values.tolist()), repr(mapping), gap):
    st.warning("You've changed the files or settings since loading. Click **Load and calculate** again to update.")

# ------------------------------------------------------------------ 4. sessions
prep, m = ui.metrics()
st.header("4 · Sessions found")
info = ss.info
if "type" not in info:
    mins = m.set_index("session")["minutes"].reindex(info["session"]).values
    start_h = pd.to_datetime(info["session"].str.split(" | ", regex=False).str[-1]).dt.hour.values
    info["type"] = ["Match" if (mm >= 95 and h >= 13) else "Training" for mm, h in zip(mins, start_h)]
    ss.info = info
c = st.columns(4)
c[0].metric("Players", m["player"].nunique())
c[1].metric("Sessions", len(m))
c[2].metric("Sources", m["source"].nunique())
c[3].metric("GPS systems", m["system"].nunique())
view = m[["session", "player", "date", "start", "minutes", "source", "system", "hz", "signal_lost_pct", "glitches", "hr_avg"]].merge(
    info[["session", "type"]], on="session")
view["hr_avg"] = view["hr_avg"].notna()
view["date"] = view["date"].dt.date
edited = st.data_editor(
    view, hide_index=True, width="stretch", height=380, key="sess",
    disabled=[c_ for c_ in view.columns if c_ != "type"],
    column_config={"session": None, "type": st.column_config.SelectboxColumn("Session type", options=ui.SESSION_TYPES),
                   "hz": st.column_config.NumberColumn("Hz", format="%.0f"),
                   "signal_lost_pct": st.column_config.NumberColumn("Signal lost %", format="%.1f"),
                   "glitches": st.column_config.NumberColumn("Glitch samples"),
                   "hr_avg": st.column_config.CheckboxColumn("Heart rate")})
if not edited["type"].equals(view["type"]):
    ss.info = info.drop(columns="type").merge(edited[["session", "type"]], on="session")
    st.rerun()
st.caption("Matches are guessed from start time and length: correct the session types here and every page follows.")

flags = m[(m["signal_lost_pct"] > 1) | (m["glitches"] > 0)]
if len(flags):
    st.subheader("Data checks")
    for _, r in flags.iterrows():
        bits = []
        if r["signal_lost_pct"] > 1:
            bits.append(f"{r['signal_lost_pct']}% of the session has no signal (no distance counted for those gaps)")
        if r["glitches"]:
            bits.append(f"{r['glitches']} samples above {th.glitch} m/s ignored as GPS glitches")
        st.markdown(f"- **{r['player']}**, {r['date']:%a %d %b} {r['start']} ({r['source']}): " + "; ".join(bits))
if m["system"].nunique() > 1:
    st.info("These sessions come from more than one GPS system. The thresholds are now the same for all of them, but the "
            "devices themselves still differ, more so at high speed. Compare sprint numbers across systems with care.")
st.success("Open **Players** in the sidebar for one player's timeline and profile, or **Squad** for everyone side by side.")
