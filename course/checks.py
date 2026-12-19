"""'Check your answer' helpers for the GPS Passport course.

Each check compares your result with a reference answer worked out from the same sample
data by the app's own code (passport/), so what you build matches what the app does.
A pass prints a tick; a miss says what was expected and gives a hint. You never need to
edit this file.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from passport import loader as _L  # noqa: E402
from passport import metrics as _M  # noqa: E402

DATA = ROOT / "sample_data"
FILE_A = DATA / "PlayerA_NorthfieldFC" / "PlayerA_20261103_MD-4.csv"   # one session, Catapult-style
FILE_B = DATA / "PlayerB_HarbourAthletic_4weeks.csv"                   # four weeks, STATSports-style, km/h
FILE_C = DATA / "PlayerC_RivermouthUnited_4weeks.csv"                  # four weeks, 18 Hz, unix ms
FILE_CAMP = DATA / "International_camp_Dec2026.csv"                    # all three players, camp
HSR = 5.5        # m/s
SPRINT = 7.0     # m/s
MAX_GAP = 1.0    # s
GLITCH = 10.5    # m/s
CLUB_BANDS = {"Club X (18 km/h)": 18 / 3.6, "Club Y (19.8 km/h)": 19.8 / 3.6, "Club Z (21 km/h)": 21 / 3.6}


def _ok(msg):
    print(f"\u2705  {msg}")


def _no(msg, hint=""):
    print(f"\u274c  {msg}" + (f"\n    Hint: {hint}" if hint else ""))


def _close(a, b, rel=0.005, abs_=1e-6):
    try:
        return abs(float(a) - float(b)) <= max(abs_, rel * abs(float(b)))
    except (TypeError, ValueError):
        return False


def ensure_sample_data():
    if not FILE_CAMP.exists():
        sys.path.insert(0, str(ROOT / "tools"))
        import make_sample
        make_sample.main(DATA)


# ---------------------------------------------------------------- reference answers (used to start later lessons)
@lru_cache(maxsize=None)
def _ref_file(path: str, unit: str) -> pd.DataFrame:
    raw = _L.read_csv_any(path)
    c = _L.guess_columns(raw)
    g = _L.load_gps([(Path(path).name, path)], c["time"], c["speed"], c["player"], unit)
    g["player"] = g["player"].astype(str)
    return g


def ref_player_a() -> pd.DataFrame:
    """Player A's MD-4 session as a tidy table: player, t, speed (m/s)."""
    return _ref_file(str(FILE_A), "m/s").copy()


def ref_player_b() -> pd.DataFrame:
    """Player B's four weeks as a tidy table, speeds converted to m/s."""
    return _ref_file(str(FILE_B), "km/h").copy()


def ref_player_c() -> pd.DataFrame:
    """Player C's four weeks (18 Hz) as a tidy table."""
    return _ref_file(str(FILE_C), "m/s").copy()


def ref_sessions(df: pd.DataFrame) -> pd.DataFrame:
    return _L.split_sessions(df)


def ref_prepare(df: pd.DataFrame, th: _M.Thresholds | None = None) -> pd.DataFrame:
    if "session" not in df:
        df = _L.split_sessions(df)
    return _M.prepare(df, th or _M.Thresholds())


def ref_metrics(df: pd.DataFrame, th: _M.Thresholds | None = None) -> pd.DataFrame:
    th = th or _M.Thresholds()
    return _M.session_metrics(ref_prepare(df, th), th)


def ref_all_metrics() -> pd.DataFrame:
    """Every session of all three players, club and camp, with source and system columns."""
    parts = []
    for files, src, sysn, unit in [
        (sorted((DATA / "PlayerA_NorthfieldFC").glob("*.csv")), "Northfield FC", "Catapult", "m/s"),
        ([FILE_B], "Harbour Athletic (loan)", "STATSports", "km/h"),
        ([FILE_C], "Rivermouth United", "GPEXE", "m/s"),
        ([FILE_CAMP], "International camp", "STATSports", "m/s"),
    ]:
        for f in files:
            g = _ref_file(str(f), unit).copy()
            g["source"], g["system"] = src, sysn
            parts.append(g)
    allg = _L.split_sessions(pd.concat(parts, ignore_index=True))
    info = allg.groupby("session").agg(source=("source", "first"), system=("system", "first")).reset_index()
    th = _M.Thresholds()
    return _M.session_metrics(_M.prepare(allg[["player", "t", "speed", "session"]], th), th, info)


# ---------------------------------------------------------------- lesson 01
def check_read_a(df):
    ref = ref_player_a()
    if not isinstance(df, pd.DataFrame):
        return _no("Expected a DataFrame.")
    if len(df) != len(ref):
        return _no(f"Expected {len(ref):,} rows, got {len(df):,}.", "Count the metadata lines that start with '#' and skip exactly that many.")
    if "Velocity" not in df.columns or "Timestamp" not in df.columns:
        return _no(f"Expected the columns Timestamp and Velocity, got {list(df.columns)[:6]}.", "The header is the first line that doesn't start with '#'.")
    _ok(f"Read {len(df):,} rows with the right header. Notice there's no date in Timestamp, only the time of day.")


def check_kmh(df):
    ref = ref_player_b()
    if "speed" not in df:
        return _no("Expected a 'speed' column in m/s.")
    if not _close(df["speed"].max(), ref["speed"].max(), rel=0.002):
        return _no(f"Top speed should be {ref['speed'].max():.2f} m/s, yours is {df['speed'].max():.2f}.", "km/h ÷ 3.6 = m/s.")
    _ok(f"Converted to m/s. Top speed {df['speed'].max():.2f} m/s ({df['speed'].max() * 3.6:.1f} km/h).")


def check_unix(df):
    ref = ref_player_c()
    if "t" not in df or not pd.api.types.is_datetime64_any_dtype(df["t"]):
        return _no("Expected a datetime column 't'.")
    if df["t"].iloc[0] != ref["t"].iloc[0]:
        return _no(f"First timestamp should be {ref['t'].iloc[0]}, yours is {df['t'].iloc[0]}.",
                   "These are milliseconds since 1 January 1970: pd.to_datetime(..., unit='ms').")
    hz = 1 / df["t"].diff().dt.total_seconds().median()
    _ok(f"First session starts {df['t'].iloc[0]:%a %d %b %H:%M}. Sample rate about {hz:.0f} Hz.")


# ---------------------------------------------------------------- lesson 02
def check_session_starts(starts):
    df = ref_player_b().sort_values("t").reset_index(drop=True)
    gap = df["t"].diff().dt.total_seconds()
    ref = gap.isna() | (gap > 30 * 60) | (df["t"].dt.normalize() != df["t"].shift().dt.normalize())
    starts = pd.Series(np.asarray(starts, bool))
    if len(starts) != len(ref):
        return _no(f"Expected one True/False per row ({len(ref):,}), got {len(starts):,}.")
    if int(starts.sum()) != int(ref.sum()):
        return _no(f"Expected {int(ref.sum())} session starts, found {int(starts.sum())}.",
                   "The first row is a start, then any gap over 30 minutes, then any change of date.")
    _ok(f"{int(starts.sum())} session starts found in four weeks of data.")


def check_sessions(df):
    ref = ref_sessions(ref_player_b())
    if "session" not in df:
        return _no("Expected a 'session' column.")
    n, nr = df["session"].nunique(), ref["session"].nunique()
    if n != nr:
        return _no(f"Expected {nr} sessions after dropping short ones, got {n}.",
                   "Work out each session's length from its first and last timestamp; keep those of 10 minutes or more.")
    _ok(f"{n} sessions. The first is {df['t'].min():%a %d %b %H:%M}.")


# ---------------------------------------------------------------- lesson 03
def check_distance(total_m):
    ref = ref_metrics(ref_player_a())["distance_m"].iloc[0]
    if not _close(total_m, ref, rel=0.002):
        return _no(f"Expected about {ref:,.0f} m, got {total_m:,.0f}.",
                   "distance = speed × time since the previous sample; set the time to 0 where the gap is over 1 s.")
    _ok(f"Total distance {total_m:,.0f} m.")


def check_hsr_fn(fn):
    p = ref_prepare(ref_player_a())
    bad = []
    for thr in (4.0, 5.5, 6.3, 7.0):
        ref = p.loc[p["v"] >= thr, "dist"].sum()
        got = fn(p[["t", "v", "dist"]].copy(), thr)
        if not _close(got, ref, rel=0.002, abs_=0.5):
            bad.append(f"{thr} m/s: expected {ref:.0f}, got {got:.0f}")
    if bad:
        return _no("Your function doesn't match for: " + "; ".join(bad), "Sum the 'dist' of samples where speed is at or above the threshold.")
    _ok("Works for any threshold.")


def check_threshold_table(tbl):
    p = ref_prepare(ref_player_a())
    ref = {k: p.loc[p["v"] >= v, "dist"].sum() for k, v in CLUB_BANDS.items()}
    try:
        got = dict(zip(tbl["club"], tbl["hsr_m"]))
    except Exception:
        return _no("Expected a table with columns 'club' and 'hsr_m'.")
    for k, v in ref.items():
        if k not in got or not _close(got[k], v, rel=0.002, abs_=0.5):
            return _no(f"{k}: expected {v:.0f} m.", "Use your hsr_m function with each club's threshold in m/s.")
    lo, hi = min(ref.values()), max(ref.values())
    _ok(f"Same session, same player: {hi:.0f} m of HSR with one club's band, {lo:.0f} m with another's ({(hi / lo - 1) * 100:.0f}% apart). "
        "That gap is purely the threshold.")


# ---------------------------------------------------------------- lesson 04
def check_efforts(fn):
    p = ref_prepare(ref_player_a())
    v, dt = p["v"].values, p["dt"].values
    bad = []
    for thr, ms in ((5.5, 1.0), (7.0, 1.0), (5.5, 0.5), (4.0, 2.0)):
        ref = _M._runs(v >= thr, dt, ms)
        got = fn(v, dt, thr, ms)
        if int(got) != ref:
            bad.append(f"≥{thr} m/s for ≥{ms} s: expected {ref}, got {got}")
    if bad:
        return _no("; ".join(bad), "An effort's duration is the sum of dt over its samples. Count those that last at least min_s.")
    _ok("Effort counting matches the app.")


def check_accels(n_accels):
    ref = ref_metrics(ref_player_a())["accels"].iloc[0]
    if int(n_accels) != int(ref):
        return _no(f"Expected {ref} accelerations, got {n_accels}.",
                   "Smooth speed with a centred rolling mean over 5 samples (0.5 s at 10 Hz), then acc = change in speed ÷ dt.")
    _ok(f"{n_accels} accelerations of 3 m/s² or more lasting at least 0.5 s.")


# ---------------------------------------------------------------- lesson 05
def check_top_speed(v):
    ref = ref_metrics(ref_player_a())["max_speed"].iloc[0]
    if not _close(v, ref, rel=0.002):
        return _no(f"Expected {ref:.2f} m/s, got {float(v):.2f}.", "Average speed over 0.5 s (5 samples at 10 Hz) with a rolling mean, then take the max.")
    _ok(f"Top speed {float(v):.2f} m/s.")


def check_relative(hsr, sprint, vmax=8.9):
    if not (_close(hsr, 0.65 * vmax) and _close(sprint, 0.85 * vmax)):
        return _no(f"With max speed {vmax} m/s: HSR should be {0.65 * vmax:.2f} and sprint {0.85 * vmax:.2f}.")
    _ok(f"Individual thresholds: HSR from {hsr:.2f} m/s, sprint from {sprint:.2f} m/s.")


# ---------------------------------------------------------------- lesson 06
def check_peak(v):
    ref = ref_metrics(ref_player_a())["peak_1min_m_per_min"].iloc[0]
    if not _close(v, ref, rel=0.003):
        return _no(f"Expected {ref:.1f} m/min, got {float(v):.1f}.",
                   "Add up distance in each whole second (groupby on the floor of seconds), roll a 60-second sum, take the max.")
    _ok(f"Best minute: {float(v):.1f} m/min.")


def _glitch_session():
    m = ref_metrics(ref_player_c())
    return m.loc[m["glitches"].idxmax()]


def check_quality(q):
    r = _glitch_session()
    exp = {"hz": r["hz"], "glitches": r["glitches"]}
    if not isinstance(q, dict):
        return _no("Expected a dict with 'hz' and 'glitches'.")
    if not _close(q.get("hz"), exp["hz"], rel=0.02):
        return _no(f"Sample rate should be about {exp['hz']} Hz.", "Number of samples ÷ seconds from first to last sample.")
    if int(q.get("glitches", -1)) != int(exp["glitches"]):
        return _no(f"Expected {exp['glitches']} glitch samples.", f"Count speeds above {GLITCH} m/s.")
    _ok(f"{q['hz']:.0f} Hz with {q['glitches']} impossible speeds: those samples get no distance.")


# ---------------------------------------------------------------- lesson 07
def check_rolling(tbl, ref_date="2026-12-05"):
    m = ref_all_metrics()
    ref = _M.rolling_load(m, pd.Timestamp(ref_date)).set_index("player")
    try:
        got = tbl.set_index("player")
    except Exception:
        return _no("Expected a table with a 'player' column.")
    for p in ref.index:
        for col in ("hsr_m_7d", "hsr_m_28d"):
            if p not in got.index or col not in got or not _close(got.loc[p, col], ref.loc[p, col], rel=0.002, abs_=1):
                return _no(f"{p} {col}: expected {ref.loc[p, col]:.0f}.",
                           "7 days means dates after ref − 7 days, up to and including ref. Same for 28.")
    _ok("7 and 28-day HSR totals match, across every club and the camp.")
