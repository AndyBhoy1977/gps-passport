"""One set of thresholds for everyone: every session is recalculated from the raw trace.

Clubs set their own speed bands and their software applies its own filters, so the
numbers in their reports don't line up. Here every file, whatever system it came from,
goes through the same code with the same thresholds. That removes the threshold
differences. It does not remove differences between the devices themselves, which grow
with speed, so every session keeps the name of the system it came from.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


ZONES_KMH = [0.0, 0.2, 7.2, 14.4, 19.8, 25.2]
ZONE_NAMES = ["Standing", "Walking", "Jogging", "High-intensity running", "High-speed running", "Sprinting"]

# Threshold presets: speed zones (lower bounds, km/h), HSR and sprint thresholds (km/h).
PRESETS = {
    "Men's / general (common absolute zones)": {
        "zones": ZONES_KMH, "names": ZONE_NAMES, "hsr": 19.8, "sprint": 25.2,
        "note": "Widely used absolute zones: HSR 19.8–25.2 km/h, sprinting above 25.2 km/h.",
    },
    "Women's (UEFA / FIFA tournament zones)": {
        "zones": [0.0, 7.0, 13.0, 19.0, 23.0], "names": ["SZ1", "SZ2", "SZ3", "SZ4", "SZ5"], "hsr": 19.0, "sprint": 23.0,
        "note": "Speed zones used in the UEFA Women's EURO 2025 physical report, as in the Women's Champions League and "
                "Women's World Cup analyses: high-speed running = SZ4 + SZ5 (above 19 km/h), SZ5 above 23 km/h. "
                "Those reports use optical tracking, not GPS.",
    },
    "Women's (Bradley & Vescovi, 2015)": {
        "zones": [0.0, 15.5, 20.0], "names": ["Below HSR", "High-speed running", "Sprinting"], "hsr": 15.5, "sprint": 20.0,
        "note": "Recommended generic thresholds for senior women's football: HSR from 15–16 km/h (15.5 used here) and "
                "sprinting from 20 km/h. The paper sets these two thresholds, not a full zone set.",
    },
}
ZONE_PRESETS = {k: (v["zones"], v["names"]) for k, v in PRESETS.items()}


@dataclass
class Thresholds:
    mode: str = "absolute"          # "absolute" (m/s) or "relative" (% of each player's max speed)
    hsr: float = 5.5                # m/s
    sprint: float = 7.0             # m/s
    hsr_pct: float = 65.0           # % of max speed (relative mode)
    sprint_pct: float = 85.0
    accel: float = 3.0              # m/s^2
    decel: float = 3.0              # m/s^2, entered as a positive number
    accel_bands: list[float] = field(default_factory=lambda: [2.0, 3.0, 4.0])  # extra counts at or above each, m/s^2
    min_effort_s: float = 1.0       # an HSR / sprint effort must last this long
    min_accel_s: float = 0.5        # an accel / decel must last this long
    smooth_s: float = 0.5           # speed smoothing before working out acceleration
    glitch: float = 10.5            # m/s: faster than this is a GPS error, not a player
    max_gap: float = 1.0            # s: a longer gap between samples is lost signal (no distance)
    # Common absolute speed zones (men's / general reference), lower bounds in km/h:
    # standing 0-0.2, walking 0.2-7.2, jogging 7.2-14.4, high-intensity running 14.4-19.8,
    # high-speed running 19.8-25.2, sprinting >25.2. Stored in m/s.
    zones: list[float] = field(default_factory=lambda: [z / 3.6 for z in ZONES_KMH])
    zone_names: list[str] = field(default_factory=lambda: list(ZONE_NAMES))
    max_speed: dict[str, float] = field(default_factory=dict)  # player -> tested max speed (m/s)
    max_hr: dict[str, float] = field(default_factory=dict)     # player -> tested max heart rate (bpm)
    near_max_pct: float = 90.0      # efforts at or above this % of tested max speed
    hr_pcts: list[float] = field(default_factory=lambda: [85.0, 90.0])          # minutes above these % of HRmax
    hr_zones: list[float] = field(default_factory=lambda: [50.0, 60.0, 70.0, 80.0, 90.0])  # zone lower bounds, % HRmax

    def for_player(self, player: str, observed_max: float) -> tuple[float, float, str]:
        """(hsr, sprint, note) for this player."""
        if self.mode == "relative":
            vmax = self.max_speed.get(player) or observed_max
            src = "tested" if self.max_speed.get(player) else "highest in the uploaded data"
            return vmax * self.hsr_pct / 100, vmax * self.sprint_pct / 100, f"{vmax:.2f} m/s ({src})"
        return self.hsr, self.sprint, ""

    def zone_labels(self) -> list[str]:
        """Column names for distance in each zone, e.g. 'Z5 High-speed running 19.8–25.2 km/h'."""
        kmh = [round(z * 3.6, 1) for z in self.zones] + [None]
        names = self.zone_names if len(self.zone_names) == len(self.zones) else [""] * len(self.zones)
        out = []
        for i, (a, b) in enumerate(zip(kmh[:-1], kmh[1:])):
            rng = f"{a:g}–{b:g} km/h" if b is not None else f">{a:g} km/h"
            out.append(" ".join(x for x in (f"Z{i + 1}", names[i], rng) if x))
        return out


PEAK_WINDOWS = (60, 180, 300)


def _runs(mask: np.ndarray, dt: np.ndarray, min_s: float) -> int:
    """Number of continuous stretches where mask is True lasting >= min_s seconds."""
    if not mask.any():
        return 0
    m = mask.astype(np.int8)
    edges = np.diff(np.concatenate([[0], m, [0]]))
    starts, ends = np.where(edges == 1)[0], np.where(edges == -1)[0]
    cs = np.concatenate([[0], np.cumsum(dt)])
    dur = cs[ends] - cs[starts]
    return int((dur >= min_s).sum())


def prepare(df: pd.DataFrame, th: Thresholds) -> pd.DataFrame:
    """Per-sample working columns for one or more sessions: dt, distance, acceleration, flags."""
    df = df.sort_values(["session", "t"]).copy()
    t = df["t"].values.astype("datetime64[ns]").astype(np.int64) / 1e9
    same = df["session"].values[1:] == df["session"].values[:-1]
    dt = np.zeros(len(df))
    dt[1:] = np.where(same, np.diff(t), 0)
    glitch = (df["speed"] > th.glitch).values
    gap = dt > th.max_gap
    dt_eff = np.where(gap, 0, dt)
    v = df["speed"].where(~glitch).ffill().fillna(0).clip(lower=0).values
    df["glitch"], df["gap"], df["dt"] = glitch, gap, dt_eff
    df["v"] = v
    df["dist"] = v * dt_eff
    # acceleration from speed smoothed over smooth_s seconds (per session)
    hz = df.groupby("session")["t"].transform(lambda s: 1 / max(s.diff().dt.total_seconds().median(), 1e-3))
    win = np.maximum((hz * th.smooth_s).round().astype(int), 1)
    vs = np.empty(len(df))
    for (sess, w), idx in df.groupby(["session", win]).indices.items():
        vs[idx] = pd.Series(v[idx]).rolling(int(w), center=True, min_periods=1).mean().values
    acc = np.zeros(len(df))
    with np.errstate(divide="ignore", invalid="ignore"):
        acc[1:] = np.where(same & (dt[1:] > 0) & ~gap[1:], np.diff(vs) / np.where(dt[1:] > 0, dt[1:], 1), 0)
    df["acc"] = np.clip(acc, -10, 10)
    df["sec"] = df.groupby("session")["t"].transform(lambda s: (s - s.iloc[0]).dt.total_seconds())
    return df


def session_metrics(prep: pd.DataFrame, th: Thresholds, info: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per session with every metric, all from the same thresholds."""
    # each player's top speed in the uploaded data: the same 0.5 s average used for max_speed below
    def _top(g):
        hz = 1 / max(g["t"].diff().dt.total_seconds().median(), 1e-3)
        return float(g["v"].rolling(max(int(round(hz * 0.5)), 1), min_periods=1).mean().max())
    observed = {str(p): _top(g) for p, g in prep.groupby("player", observed=True)}
    rows = []
    labels = th.zone_labels()
    for sess, g in prep.groupby("session", sort=False):
        player = str(g["player"].iloc[0])
        hsr, spr, note = th.for_player(player, observed.get(player, 0))
        v, d, dt, acc = g["v"].values, g["dist"].values, g["dt"].values, g["acc"].values
        elapsed = (g["t"].iloc[-1] - g["t"].iloc[0]).total_seconds()
        dur = dt.sum()
        r = {
            "session": sess, "player": player, "date": g["t"].iloc[0].normalize(), "start": g["t"].iloc[0].strftime("%H:%M"),
            "minutes": round(dur / 60, 1),
            "distance_m": round(d.sum()),
            "m_per_min": round(d.sum() / (dur / 60), 1) if dur else np.nan,
            "hsr_m": round(d[v >= hsr].sum()), "sprint_m": round(d[v >= spr].sum()),
            "hsr_efforts": _runs(v >= hsr, dt, th.min_effort_s), "sprint_efforts": _runs(v >= spr, dt, th.min_effort_s),
            "accels": _runs(acc >= th.accel, dt, th.min_accel_s), "decels": _runs(acc <= -th.decel, dt, th.min_accel_s),
            "max_speed": round(float(pd.Series(v).rolling(max(int(round(len(v) / max(elapsed, 1) * 0.5)), 1), min_periods=1).mean().max()), 2),
            "hsr_threshold": round(hsr, 2), "sprint_threshold": round(spr, 2), "threshold_basis": note,
            "hz": round(len(g) / elapsed, 1) if elapsed else np.nan,
            "signal_lost_pct": max(0.0, round(100 * (1 - dur / elapsed), 1)) if elapsed else np.nan,
            "glitches": int(g["glitch"].sum()),
        }
        for b in th.accel_bands:
            r[f"accels ≥{b:g}"] = _runs(acc >= b, dt, th.min_accel_s)
            r[f"decels ≥{b:g}"] = _runs(acc <= -b, dt, th.min_accel_s)
        z = th.zones + [np.inf]
        for lab, a, b in zip(labels, z[:-1], z[1:]):
            r[lab] = round(d[(v >= a) & (v < b)].sum())
        # ---- against testing data
        vt = th.max_speed.get(player)
        r["test_max_speed"] = round(vt, 2) if vt else np.nan
        r["pct_test_speed"] = round(100 * r["max_speed"] / vt, 1) if vt else np.nan
        r["near_max_efforts"] = _runs(v >= vt * th.near_max_pct / 100, dt, th.min_effort_s) if vt else np.nan
        hr = g["hr"].values if "hr" in g else None
        has_hr = hr is not None and np.isfinite(hr).mean() > 0.5
        r["hr_avg"] = round(float(np.nanmean(hr)), 0) if has_hr else np.nan
        r["hr_peak"] = round(float(pd.Series(hr).rolling(5, min_periods=1).mean().max()), 0) if has_hr else np.nan
        hm = th.max_hr.get(player)
        r["test_max_hr"] = hm if hm else np.nan
        r["pct_test_hr"] = round(100 * r["hr_peak"] / hm, 1) if (has_hr and hm) else np.nan
        for pc in th.hr_pcts:
            r[f"min_above_{pc:g}pct_hrmax"] = round(float(dt[hr >= hm * pc / 100].sum() / 60), 1) if (has_hr and hm) else np.nan
        zb = th.hr_zones + [1000]
        for i, (a, b) in enumerate(zip(zb[:-1], zb[1:])):
            key = f"HR Z{i + 1} {a:g}-{b:g}%" if b < 1000 else f"HR Z{i + 1} {a:g}%+"
            r[key] = round(float(dt[(hr >= hm * a / 100) & (hr < hm * b / 100)].sum() / 60), 1) if (has_hr and hm) else np.nan
        # peak rolling distance on a 1 s grid
        s1 = pd.Series(d).groupby(np.floor(g["sec"].values).astype(int)).sum()
        s1 = s1.reindex(range(int(s1.index.max()) + 1), fill_value=0) if len(s1) else s1
        h1 = pd.Series(np.where(v >= hsr, d, 0)).groupby(np.floor(g["sec"].values).astype(int)).sum().reindex(s1.index, fill_value=0)
        for w in PEAK_WINDOWS:
            r[f"peak_{w // 60}min_m_per_min"] = round(float(s1.rolling(w).sum().max() / (w / 60)), 1) if len(s1) >= w else np.nan
            r[f"peak_{w // 60}min_hsr_m_per_min"] = round(float(h1.rolling(w).sum().max() / (w / 60)), 1) if len(h1) >= w else np.nan
        rows.append(r)
    out = pd.DataFrame(rows)
    if info is not None and len(out):
        out = out.merge(info, on="session", how="left")
    return out


def rolling_load(metrics: pd.DataFrame, ref: pd.Timestamp | None = None,
                 cols=("distance_m", "hsr_m", "sprint_m", "accels", "decels")) -> pd.DataFrame:
    """Totals per player over the last 7 and 28 days up to ref (default: last date in the data)."""
    if metrics.empty:
        return pd.DataFrame()
    ref = (ref or metrics["date"].max()).normalize()
    out = []
    for p, g in metrics.groupby("player"):
        r = {"player": p, "last_session": g["date"].max().date(), "systems": ", ".join(sorted(g["system"].dropna().unique())) if "system" in g else ""}
        for days in (7, 28):
            w = g[(g["date"] > ref - pd.Timedelta(days=days)) & (g["date"] <= ref)]
            r[f"sessions_{days}d"] = len(w)
            for c in cols:
                r[f"{c}_{days}d"] = round(w[c].sum())
        out.append(r)
    return pd.DataFrame(out)


def daily(metrics: pd.DataFrame, col: str) -> pd.DataFrame:
    """Daily totals per player and source, with zero-filled days, for timelines."""
    d = metrics.groupby(["player", "date", "source"], dropna=False)[col].sum().reset_index()
    return d


def speed_profile(prep: pd.DataFrame, by: str = "session", step: float = 0.5) -> pd.DataFrame:
    """Minutes spent in each speed band (step m/s wide)."""
    bins = np.arange(0, 11 + step, step)
    b = pd.cut(prep["v"], bins, right=False, labels=bins[:-1])
    t = prep.groupby([by, b], observed=False)["dt"].sum().div(60).reset_index()
    t.columns = [by, "speed", "minutes"]
    t["speed"] = t["speed"].astype(float)
    return t


def peak_curve(prep: pd.DataFrame, session: str, windows=(30, 60, 120, 180, 300, 600)) -> pd.DataFrame:
    """Best rolling m/min for a range of window lengths: the session's intensity-duration curve."""
    g = prep[prep["session"] == session]
    s1 = pd.Series(g["dist"].values).groupby(np.floor(g["sec"].values).astype(int)).sum()
    s1 = s1.reindex(range(int(s1.index.max()) + 1), fill_value=0)
    return pd.DataFrame({"window_s": list(windows),
                         "m_per_min": [round(float(s1.rolling(w).sum().max() / (w / 60)), 1) if len(s1) >= w else np.nan for w in windows]})
