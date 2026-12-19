"""Synthetic sample data: three players, four weeks at three different clubs, then an international camp.

No real players, clubs or data. The export layouts are mock-ups of the styles different
systems use, to show the app coping with the mess. They are not copies of any vendor's real format:
  - Player A, Northfield FC:  one file per session, metadata lines on top, time of day only, m/s, 10 Hz
  - Player B, Harbour Athletic (on loan): one file for all four weeks, ISO timestamps, km/h, 10 Hz
  - Player C, Rivermouth United: one file for all four weeks, unix milliseconds, m/s, 18 Hz
  - International camp: one file, all three players with a player column, 10 Hz

Planted so there's something to find:
  - Player B is on loan and mostly on the bench: little match running, two top-up sessions
  - Player C plays a midweek match in week 3
  - a speed glitch in one of Player C's sessions and a signal dropout in one of Player A's
  - heart rate in Player A's and Player B's club files and in the camp file, but not in Player C's club file

Usage: python tools/make_sample.py --out sample_data
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

START = pd.Timestamp("2026-11-02")  # a Monday
CAMP = pd.Timestamp("2026-11-30")

# minutes, state probabilities (stand, walk, jog, run), efforts per minute, effort peak as share of vmax, bursts/min
BLOCKS = {
    "warmup":     (0.05, 0.35, 0.45, 0.15, 0.3, (0.55, 0.75), 1.0),
    "rondo":      (0.30, 0.40, 0.25, 0.05, 0.05, (0.5, 0.6), 4.0),
    "ssg":        (0.10, 0.25, 0.40, 0.25, 0.8, (0.6, 0.8), 4.5),
    "possession": (0.10, 0.30, 0.40, 0.20, 0.7, (0.6, 0.85), 3.0),
    "game":       (0.12, 0.35, 0.33, 0.20, 0.9, (0.65, 0.97), 2.0),
    "speed":      (0.45, 0.40, 0.10, 0.05, 1.2, (0.88, 0.99), 0.5),
    "rest":       (0.55, 0.45, 0.00, 0.00, 0.0, (0.5, 0.6), 0.0),
    "topup":      (0.15, 0.25, 0.30, 0.30, 1.4, (0.75, 0.97), 1.5),
    "match":      (0.16, 0.42, 0.29, 0.13, 0.85, (0.65, 0.98), 1.4),
    "bench":      (0.70, 0.30, 0.00, 0.00, 0.0, (0.5, 0.6), 0.0),
}
SESSIONS = {  # session type -> [(block, minutes)]
    "MD-4": [("warmup", 15), ("rondo", 12), ("rest", 3), ("ssg", 24), ("rest", 4), ("possession", 15)],
    "MD-3": [("warmup", 15), ("possession", 18), ("rest", 3), ("game", 25), ("speed", 10), ("rest", 5)],
    "MD-2": [("warmup", 12), ("rondo", 10), ("possession", 20), ("rest", 3), ("game", 12)],
    "MD-1": [("warmup", 12), ("rondo", 10), ("speed", 6), ("possession", 12)],
    "MD":   [("match", 47), ("rest", 15), ("match", 48)],  # export cut to the match: halves + half-time
    "MD+1": [("warmup", 10), ("rondo", 12), ("topup", 14), ("rest", 6)],
    "Camp": [("warmup", 15), ("rondo", 10), ("possession", 20), ("rest", 3), ("game", 18), ("speed", 6)],
}
WEEK = {1: "MD-4", 2: "MD-3", 3: "MD-2", 4: "MD-1", 5: "MD"}  # Tue..Sat (Monday off, Sunday off)

PLAYERS = {"Player A": 8.9, "Player B": 8.4, "Player C": 8.7}
HRMAX = {"Player A": 198, "Player B": 196, "Player C": 201}  # the made-up players' true maximum heart rates


def trace(rng, plan, vmax, bench_from=None, sub_on=None):
    """1 Hz speed for a list of (block, minutes). bench: match blocks replaced by bench until sub_on (min of match)."""
    out = []
    match_min = 0.0
    for name, minutes in plan:
        st_p = np.array(BLOCKS[name][:4])
        eff, (lo, hi), bursts = BLOCKS[name][4], BLOCKS[name][5], BLOCKS[name][6]
        n = int(minutes * 60)
        v = np.zeros(n)
        t = 0
        states = np.array([0.3, 1.3, 2.7, 4.0])
        while t < n:
            on_pitch = True
            if name == "match" and bench_from is not None:
                on_pitch = sub_on is not None and match_min + t / 60 >= sub_on
            if not on_pitch:
                v[t:t + 10] = np.abs(rng.normal(0.25, 0.2, len(v[t:t + 10])))
                t += 10
                continue
            s = rng.choice(4, p=st_p / st_p.sum())
            d = int(rng.integers(3, 15))
            v[t:t + d] = states[s] + rng.normal(0, 0.25, len(v[t:t + d]))
            t += d
            if rng.random() < eff * d / 60:
                k = int(rng.integers(3, 8))
                peak = rng.uniform(lo, hi) * vmax
                v[t:t + k] = np.maximum(v[t:t + k], np.sin(np.linspace(0.25, np.pi - 0.25, k))[: len(v[t:t + k])] * peak)
                t += k
            if rng.random() < bursts * d / 60:
                k = int(rng.integers(2, 4))
                v[t:t + k] = np.maximum(v[t:t + k], np.linspace(1.0, rng.uniform(3.5, 5.0), k)[: len(v[t:t + k])])
                t += k
        if name == "match":
            match_min += minutes
        out.append(np.clip(v, 0, None))
    return np.concatenate(out)


def hr_trace(rng, v1, vmax, hrmax):
    """1 Hz heart rate that follows recent running intensity with a lag (synthetic, not a physiological model)."""
    ew = pd.Series(v1).ewm(halflife=40).mean().values            # recent work
    burst = pd.Series(np.clip(v1 / vmax - 0.6, 0, None)).ewm(halflife=12).mean().values
    target = hrmax * np.clip(0.44 + 0.18 * ew + 0.7 * burst, 0.45, 0.975)
    hr = np.empty(len(v1)); h = target[0] * 0.85
    for i, tg in enumerate(target):
        h += (tg - h) / 15
        hr[i] = h
    return np.clip(hr + rng.normal(0, 1.5, len(hr)), 55, hrmax)


def to_hz(rng, v1, start, hz, hr1=None):
    n = len(v1)
    t = np.arange(0, n - 1, 1 / hz)
    v = np.interp(t, np.arange(n), v1) + rng.normal(0, 0.05 if hz <= 10 else 0.09, len(t))
    out = pd.DataFrame({"t": start + pd.to_timedelta(t, unit="s"), "speed": np.clip(v, 0, None).round(2)})
    if hr1 is not None:
        out["hr"] = np.interp(t, np.arange(n), hr1).round(0)
    return out


def schedule(player):
    """(date, session type, kickoff hour, options) for four club weeks."""
    out = []
    for w in range(4):
        monday = START + pd.Timedelta(weeks=w)
        for dow, typ in WEEK.items():
            day = monday + pd.Timedelta(days=dow)
            hour = 15 if typ == "MD" else 10
            opt = {}
            if player == "Player B" and typ == "MD":
                opt = {"bench": True, "sub_on": 78 if w in (1, 3) else None}
            out.append((day, typ, hour, opt))
            if player == "Player B" and typ == "MD" and w in (0, 2):
                out.append((day + pd.Timedelta(days=1), "MD+1", 10, {}))
        if player == "Player C" and w == 2:  # midweek match: Wednesday becomes MD, Thursday recovery
            out = [x for x in out if not (x[0] in (monday + pd.Timedelta(days=2), monday + pd.Timedelta(days=3)))]
            out += [(monday + pd.Timedelta(days=2), "MD", 19, {}), (monday + pd.Timedelta(days=3), "MD+1", 10, {})]
    return sorted(out, key=lambda x: x[0])


def main(out: Path, seed: int = 11) -> None:
    rng = np.random.default_rng(seed)
    out.mkdir(parents=True, exist_ok=True)
    # Player A: Catapult-style, one file per session
    pa = out / "PlayerA_NorthfieldFC"
    pa.mkdir(exist_ok=True)
    for i, (day, typ, hour, opt) in enumerate(schedule("Player A")):
        start = day + pd.Timedelta(hours=hour)
        v1 = trace(rng, SESSIONS[typ], PLAYERS["Player A"])
        d = to_hz(rng, v1, start, 10, hr_trace(rng, v1, PLAYERS["Player A"], HRMAX["Player A"]))
        if i == 6:  # signal dropout: 90 s missing
            d = d.drop(d.index[18000:18900])
        body = pd.DataFrame({"Timestamp": d["t"].dt.strftime("%H:%M:%S.%f").str[:-5], "Seconds": (d["t"] - start).dt.total_seconds().round(1),
                             "Velocity": d["speed"], "Acceleration": 0.0, "Odometer": 0.0, "Latitude": 0.0, "Longitude": 0.0,
                             "Heart Rate": d["hr"].astype(int), "Player Load": 0.0})
        hdr = (f"# OpenField Export : Reference time : {start:%d/%m/%Y %H:%M:%S}\n# Athlete: \"Player A\"\n"
               f"# Period: {typ}\n# Synthetic sample file (mock layout, not a real export)\n")
        (pa / f"PlayerA_{day:%Y%m%d}_{typ}.csv").write_text(hdr + body.to_csv(index=False))

    # Player B: STATSports-style, one long file, km/h
    parts = []
    for day, typ, hour, opt in schedule("Player B"):
        start = day + pd.Timedelta(hours=hour)
        v1 = trace(rng, SESSIONS[typ], PLAYERS["Player B"], bench_from=0 if opt.get("bench") else None, sub_on=opt.get("sub_on"))
        parts.append(to_hz(rng, v1, start, 10, hr_trace(rng, v1, PLAYERS["Player B"], HRMAX["Player B"])))
    b = pd.concat(parts)
    body = pd.DataFrame({"Player Display Name": "Player B", "Time": b["t"].dt.strftime("%Y-%m-%d %H:%M:%S.%f").str[:-5],
                         "Speed (km/h)": (b["speed"] * 3.6).round(2), "Heart Rate (bpm)": b["hr"].astype(int)})
    (out / "PlayerB_HarbourAthletic_4weeks.csv").write_text(
        "STATSports-style export (synthetic sample, mock layout)\nHarbour Athletic,4-week export\n\n" + body.to_csv(index=False))

    # Player C: 18 Hz, unix ms, one long file
    parts = []
    for i, (day, typ, hour, opt) in enumerate(schedule("Player C")):
        start = day + pd.Timedelta(hours=hour)
        d = to_hz(rng, trace(rng, SESSIONS[typ], PLAYERS["Player C"]), start, 18)
        if i == 4:  # GPS glitch: a burst of impossible speeds
            d.loc[d.index[30000:30012], "speed"] = 14.8
        parts.append(d)
    c = pd.concat(parts)
    body = pd.DataFrame({"athlete": "Player C", "timestamp": (c["t"].astype("int64") // 10**6), "speed": c["speed"]})
    (out / "PlayerC_RivermouthUnited_4weeks.csv").write_text("# GPEXE-style export (synthetic sample, mock layout)\n" + body.to_csv(index=False))

    # International camp: one file, all players
    parts = []
    for p, vmax in PLAYERS.items():
        for k, (dd, typ) in enumerate([(1, "Camp"), (2, "MD-3"), (3, "MD-2"), (4, "MD-1"), (5, "MD")]):
            start = CAMP + pd.Timedelta(days=dd, hours=19 if typ == "MD" else 11)
            sub_on = 65 if (p == "Player B" and typ == "MD") else None
            v1 = trace(rng, SESSIONS[typ], vmax, bench_from=0 if sub_on else None, sub_on=sub_on)
            d = to_hz(rng, v1, start, 10, hr_trace(rng, v1, vmax, HRMAX[p]))
            d.insert(0, "Player Name", p)
            parts.append(d)
    camp = pd.concat(parts)
    camp = pd.DataFrame({"Player Name": camp["Player Name"], "Timestamp": camp["t"].dt.strftime("%Y-%m-%d %H:%M:%S.%f").str[:-5],
                         "Velocity (m/s)": camp["speed"], "Heart Rate (bpm)": camp["hr"].astype(int)})
    (out / "International_camp_Dec2026.csv").write_text("# National team camp, STATSports-style export (synthetic sample)\n" + camp.to_csv(index=False))
    print("Sample data written to", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="sample_data")
    main(Path(ap.parse_args().out))
