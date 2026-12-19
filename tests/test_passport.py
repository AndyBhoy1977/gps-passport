"""Tests: the same running, exported three different ways, must give the same numbers."""
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from passport.loader import detect_system, guess_columns, load_gps, read_csv_any, split_sessions  # noqa: E402
from passport.metrics import Thresholds, prepare, rolling_load, session_metrics  # noqa: E402


def trace(hz=10, minutes=20, seed=1):
    rng = np.random.default_rng(seed)
    n = minutes * 60 * hz
    v = np.abs(rng.normal(2.5, 1.0, n))
    for s in range(30, minutes * 60 - 10, 90):  # a 4 s sprint at 8 m/s every 90 s
        v[s * hz:(s + 4) * hz] = 8.0
    t = pd.Timestamp("2026-11-03 10:00") + pd.to_timedelta(np.arange(n) / hz, unit="s")
    return t, v


def load_text(name, text, unit="m/s"):
    df = read_csv_any(io.StringIO(text))
    c = guess_columns(df)
    return load_gps([(name, io.StringIO(text))], c["time"], c["speed"], c["player"], unit), c


def test_same_running_three_layouts_same_numbers():
    t, v = trace()
    a = "# OpenField Export : Reference time : 03/11/2026 10:00:00\n# Athlete: \"P1\"\nTimestamp,Velocity,Player Load\n" + \
        "\n".join(f"{x:%H:%M:%S.%f},{s:.3f},0.1" for x, s in zip(t, v))
    b = "Player Display Name,Time,Speed (km/h)\n" + "\n".join(f"P1,{x:%Y-%m-%d %H:%M:%S.%f},{s * 3.6:.4f}" for x, s in zip(t, v))
    c = "athlete,timestamp,speed\n" + "\n".join(f"P1,{int(x.value // 10**6)},{s:.3f}" for x, s in zip(t, v))
    th = Thresholds()
    res = []
    for name, text, unit in [("a.csv", a, "m/s"), ("b.csv", b, "km/h"), ("c.csv", c, "m/s")]:
        g, _ = load_text(name, text, unit)
        g["player"] = g["player"].astype(str)
        res.append(session_metrics(prepare(split_sessions(g), th), th).iloc[0])
    for r in res[1:]:
        for k in ("distance_m", "hsr_m", "sprint_m", "sprint_efforts"):
            assert abs(r[k] - res[0][k]) <= max(2, 0.002 * res[0][k]), (k, r[k], res[0][k])
    assert res[0]["sprint_efforts"] == len(range(30, 20 * 60 - 10, 90))


def test_thresholds_change_the_numbers():
    t, v = trace()
    g = pd.DataFrame({"player": "P1", "t": t, "speed": v})
    g = split_sessions(g)
    lo = session_metrics(prepare(g, Thresholds(hsr=5.0)), Thresholds(hsr=5.0)).iloc[0]
    hi = session_metrics(prepare(g, Thresholds(hsr=7.5)), Thresholds(hsr=7.5)).iloc[0]
    assert lo["hsr_m"] > hi["hsr_m"] > 0


def test_relative_thresholds_use_tested_max():
    t, v = trace()
    g = split_sessions(pd.DataFrame({"player": "P1", "t": t, "speed": v}))
    th = Thresholds(mode="relative", hsr_pct=50, sprint_pct=90, max_speed={"P1": 8.0})
    r = session_metrics(prepare(g, th), th).iloc[0]
    assert r["hsr_threshold"] == 4.0 and r["sprint_threshold"] == 7.2 and "tested" in r["threshold_basis"]


def test_split_sessions_and_short_sessions_dropped():
    t1, v1 = trace(minutes=30)
    t2 = t1 + pd.Timedelta(hours=3)            # same day, after a long gap: new session
    t3 = t1 + pd.Timedelta(days=1)             # next day
    t4 = (t1 + pd.Timedelta(days=2))[:3000]    # 5 minutes: dropped
    g = pd.DataFrame({"player": "P1", "t": np.concatenate([t1, t2, t3, t4]), "speed": np.concatenate([v1, v1, v1, v1[:3000]])})
    s = split_sessions(g)
    assert s["session"].nunique() == 3


def test_gaps_and_glitches():
    t, v = trace(minutes=15)
    v[5000:5010] = 15.0
    keep = np.ones(len(t), bool)
    keep[2000:2600] = False  # 60 s dropout
    g = split_sessions(pd.DataFrame({"player": "P1", "t": t[keep], "speed": v[keep]}))
    r = session_metrics(prepare(g, Thresholds()), Thresholds()).iloc[0]
    assert r["glitches"] == 10 and r["max_speed"] < 9
    assert 5 < r["signal_lost_pct"] < 8


def test_detect_system_and_rolling():
    assert detect_system("# OpenField Export\n", ["Timestamp", "Velocity"]) == "Catapult"
    assert detect_system("x\n", ["Time", "Player Load"]) == "Catapult"
    assert detect_system("nothing", ["a"]) == "Other / unknown"
    m = pd.DataFrame({"player": ["P1"] * 3, "date": pd.to_datetime(["2026-10-20", "2026-11-20", "2026-11-27"]),
                      "distance_m": [1, 10, 100], "hsr_m": 0, "sprint_m": 0, "accels": 0, "decels": 0, "system": "X"})
    r = rolling_load(m).iloc[0]
    assert r["distance_m_7d"] == 100 and r["distance_m_28d"] == 110


def test_separate_decel_threshold_and_bands():
    t, v = trace()
    g = split_sessions(pd.DataFrame({"player": "P1", "t": t, "speed": v}))
    th = Thresholds(accel=2.0, decel=4.0, accel_bands=[2.0, 4.0])
    r = session_metrics(prepare(g, th), th).iloc[0]
    assert r["accels"] == r["accels ≥2"] and r["decels"] == r["decels ≥4"]
    assert r["decels ≥2"] >= r["decels ≥4"]


def test_presets_load():
    from passport.metrics import PRESETS
    for name, p in PRESETS.items():
        th = Thresholds(zones=[z / 3.6 for z in p["zones"]], zone_names=list(p["names"]), hsr=p["hsr"] / 3.6, sprint=p["sprint"] / 3.6)
        assert len(th.zone_labels()) == len(p["zones"]), name
    assert PRESETS["Women's (UEFA / FIFA tournament zones)"]["hsr"] == 19.0


def test_player_details_and_placeholder_pictures():
    import io as _io
    from PIL import Image
    from passport import people
    ss = {}
    r = people.roster(ss, ["Player A", "Someone"])
    assert list(r["player"]) == ["Player A", "Someone"] and r.loc[0, "position"] == "Winger"
    img = Image.open(_io.BytesIO(people.photo(ss, "Someone")))
    assert img.size == (240, 240)
    ss["photos"] = {"Someone": b"uploaded"}
    assert people.photo(ss, "Someone") == b"uploaded"
    assert people.details(ss, "Player A")["number"] == 7



def test_heart_rate_and_testing_data():
    """Heart rate loads where the export has it, and sessions are reported against each player's testing data."""
    t, v = trace()
    hr = 120 + 60 * (v / 8.0)
    text = "Player Display Name,Time,Speed (km/h),Heart Rate (bpm)\n" + "\n".join(
        f"P1,{x:%Y-%m-%d %H:%M:%S.%f},{s * 3.6:.4f},{h:.0f}" for x, s, h in zip(t, v, hr))
    c = guess_columns(read_csv_any(io.StringIO(text)))
    assert c["hr"] == "Heart Rate (bpm)"
    g = load_gps([("b.csv", io.StringIO(text))], c["time"], c["speed"], c["player"], "km/h", c["hr"])
    g["player"] = g["player"].astype(str)
    assert g["hr"].between(100, 200).all()
    th = Thresholds(max_speed={"P1": 8.5}, max_hr={"P1": 190})
    r = session_metrics(prepare(split_sessions(g), th), th).iloc[0]
    assert 120 < r["hr_avg"] < 190 and 170 < r["hr_peak"] <= 181
    assert 90 < r["pct_test_speed"] < 100            # 8 m/s top speed against a tested 8.5
    assert r["near_max_efforts"] > 0                 # the 8 m/s sprints are >= 90% of 8.5
    assert r["min_above_85pct_hrmax"] >= r["min_above_90pct_hrmax"] > 0
    hz = [k for k in r.index if str(k).startswith("HR Z")]
    assert len(hz) == 5 and abs(sum(r[hz]) - r["minutes"]) < 1
    r0 = session_metrics(prepare(split_sessions(g), Thresholds()), Thresholds()).iloc[0]
    assert pd.isna(r0["pct_test_speed"]) and pd.isna(r0["min_above_85pct_hrmax"])


def test_summary_and_coverage():
    """Coverage lists each source; the summary only states what the data shows and flags gaps and missing data."""
    from passport import summary
    rows = []
    for i, d in enumerate(pd.date_range("2026-11-02", "2026-11-28")):
        if d.weekday() == 6 or pd.Timestamp("2026-11-16") <= d <= pd.Timestamp("2026-11-20"):
            continue                              # Sundays off, plus a gap (Sun 15 to Fri 20 Nov) the summary should flag
        rows.append({"player": "P1", "date": d, "source": "Loan club", "system": "Catapult", "session": f"s{i}", "minutes": 80,
                     "type": "Match" if d.weekday() == 5 else "Training", "hsr_m": 300.0, "max_speed": 8.0, "hz": 10,
                     "hr_avg": float("nan"), "hr_peak": float("nan"), "signal_lost_pct": 0.0})
    for j, d in enumerate(pd.date_range("2026-11-30", "2026-12-04")):
        rows.append({"player": "P1", "date": d, "source": "Camp", "system": "STATSports", "session": f"c{j}", "minutes": 90,
                     "type": "Training", "hsr_m": 600.0, "max_speed": 8.6, "hz": 10, "hr_avg": 150.0, "hr_peak": 185.0,
                     "signal_lost_pct": 0.0})
    m = pd.DataFrame(rows)
    ref = pd.Timestamp("2026-12-04")
    cv = summary.coverage(m, ref)
    assert list(cv["source"]) == ["Loan club", "Camp"]
    assert cv.loc[0, "longest_gap_days"] == 6 and cv.loc[0, "heart_rate"] == "No" and cv.loc[1, "days_since_last"] == 0
    s = summary.player_summary(m, ref, "P1", {"max_speed_kmh": 30.0, "max_hr": 190})
    assert "came mostly from Camp" in s["head"] and "Loan club" in s["accent"]
    assert any("15–20 Nov" in n for n in s["notes"])                  # the gap
    assert any("No heart rate" in n and "Loan club" in n for n in s["notes"])
    assert any("2 GPS systems" in n for n in s["notes"])
    assert any("faster than the tested max" in n for n in s["notes"])  # 8.6 m/s = 31 km/h > 30
    s2 = summary.player_summary(m, pd.Timestamp("2026-12-12"), "P1", {})
    assert s2["head"].startswith("No data for P1 in the 7 days") and any("Nothing since" in n for n in s2["notes"])
    assert "1 player" in summary.squad_summary(m, ref)["head"]
