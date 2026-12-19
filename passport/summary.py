"""Plain-English summaries and data coverage.

Everything here is worked out from the session table, with fixed rules and no AI, so a sentence can only
say what the numbers show. When something is missing, the summary says it's missing instead of filling it in.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _days(n: float) -> str:
    n = int(n)
    return "today" if n == 0 else ("yesterday" if n == 1 else f"{n} days ago")


def _list(xs) -> str:
    xs = list(dict.fromkeys(xs))
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def coverage(m: pd.DataFrame, ref: pd.Timestamp, player: str | None = None) -> pd.DataFrame:
    """One row per player and source: what was sent, over what dates, how recent and how complete."""
    d = m[m["date"] <= ref]
    if player is not None:
        d = d[d["player"] == player]
    rows = []
    for (p, src), g in d.groupby(["player", "source"], sort=False):
        dates = pd.Series(sorted(g["date"].unique()))
        gaps = dates.diff().dt.days.dropna()
        rows.append({
            "player": p, "source": src, "system": ", ".join(g["system"].unique()),
            "first": dates.iloc[0].date(), "last": dates.iloc[-1].date(),
            "days_since_last": (ref - dates.iloc[-1]).days,
            "days_with_data": len(dates), "sessions": len(g), "matches": int((g["type"] == "Match").sum()),
            "longest_gap_days": int(gaps.max() - 1) if len(gaps) else 0,
            "hz": float(g["hz"].median()),
            "heart_rate": "Yes" if g["hr_avg"].notna().all() else ("Some sessions" if g["hr_avg"].notna().any() else "No"),
            "signal_lost_pct": round(float(g["signal_lost_pct"].mean()), 1),
        })
    out = pd.DataFrame(rows)
    return out.sort_values(["player", "first"]).reset_index(drop=True) if len(out) else out


def gaps(m: pd.DataFrame, ref: pd.Timestamp, player: str, days: int = 28, min_len: int = 4) -> list[tuple]:
    """Runs of at least min_len days with no data from any source, inside the last `days` days."""
    d = m[(m["player"] == player) & (m["date"] <= ref) & (m["date"] > ref - pd.Timedelta(days=days))]
    have = set(d["date"])
    span = pd.date_range(ref - pd.Timedelta(days=days - 1), ref, freq="D")
    if not have:
        return [(span[0], span[-1])]
    first = min(have)
    out, run = [], []
    for day in span:
        if day < first:          # before the first upload is "not sent yet", reported separately
            continue
        if day in have:
            if len(run) >= min_len:
                out.append((run[0], run[-1]))
            run = []
        else:
            run.append(day)
    if len(run) >= min_len:
        out.append((run[0], run[-1]))
    return out


def _span(a, b) -> str:
    return f"{a:%d %b}" if a == b else (f"{a:%d}–{b:%d %b}" if a.month == b.month else f"{a:%d %b}–{b:%d %b}")


def _usual_week(m: pd.DataFrame, ref: pd.Timestamp, col: str) -> pd.Series:
    """Weekly average per player over the 4 weeks before the last 7 days (fewer if the data starts later)."""
    prev = m[(m["date"] > ref - pd.Timedelta(days=35)) & (m["date"] <= ref - pd.Timedelta(days=7))]
    weeks = prev.groupby("player")["date"].agg(
        lambda d: max(1, min(4, int(np.ceil(((ref - pd.Timedelta(days=7)) - d.min()).days / 7)))))
    return prev.groupby("player")[col].sum() / weeks


def player_summary(m: pd.DataFrame, ref: pd.Timestamp, player: str, testing: dict | None = None,
                   near_pct: float = 90.0, col: str = "hsr_m", label: str = "HSR") -> dict:
    """A headline (two parts, the second shown in the accent colour), up to three facts and any gaps to flag."""
    testing = testing or {}
    pm = m[(m["player"] == player) & (m["date"] <= ref)]
    w7 = pm[pm["date"] > ref - pd.Timedelta(days=7)]
    w28 = pm[pm["date"] > ref - pd.Timedelta(days=28)]
    prev = pm[(pm["date"] > ref - pd.Timedelta(days=35)) & (pm["date"] <= ref - pd.Timedelta(days=7))]
    notes: list[str] = []

    if pm.empty:
        return {"head": f"No data for {player} up to {ref:%d %b}.", "accent": "", "facts": [], "notes": []}

    if w7.empty:
        last = pm.iloc[-1]
        head = f"No data for {player} in the 7 days up to {ref:%d %b}."
        accent = f"The last session was {_days((ref - last['date']).days)}, from {last['source']}."
    else:
        main = w7.groupby("source")["minutes"].sum().idxmax()
        share = w7.groupby("source")["minutes"].sum()[main] / w7["minutes"].sum()
        where = (f"came from {main}" if share > 0.99 else f"came mostly from {main}")
        head = f"{player}'s last 7 days {where}."
        usual = _usual_week(m[m["player"] == player], ref, col).get(player)
        if usual is None or pd.isna(usual) or usual == 0:
            accent = f"There's no earlier data to compare their {label} with yet."
        else:
            r = w7[col].sum() / usual
            accent = f"{label} was {r:.0%} of their usual week."
        if len(prev):
            pmain = prev.groupby("source")["minutes"].sum().idxmax()
            if pmain != main:
                accent += f" The weeks before came from {pmain}."

    nm = int((w7["type"] == "Match").sum())
    facts = [f"{len(w7)} session{'s' * (len(w7) != 1)} in the last 7 days"
             + (" including a match" if nm == 1 else f" including {nm} matches" if nm > 1 else "")]
    if len(w28):
        top = w28["max_speed"].max() * 3.6
        if testing.get("max_speed_kmh"):
            facts.append(f"top speed {top:.1f} km/h, {100 * top / testing['max_speed_kmh']:.0f}% of tested, in 28 days")
        else:
            facts.append(f"top speed {top:.1f} km/h in 28 days (no tested max entered)")
    lm = pm[pm["type"] == "Match"]
    facts.append(f"last match {_days((ref - lm['date'].max()).days)}" if len(lm) else "no match in the data")

    # what's missing or worth checking
    for a, b in gaps(m, ref, player):
        notes.append(f"No data from any source on {_span(a, b)} ({(b - a).days + 1} days).")
    since = (ref - pm["date"].max()).days
    if since >= 3:
        notes.append(f"Nothing since {pm['date'].max():%d %b}: check whether the current club has sent the latest week.")
    if testing.get("max_hr"):
        nohr = w28[w28["hr_avg"].isna()]["source"].unique()
        if len(nohr):
            notes.append(f"No heart rate in the exports from {_list(nohr)}.")
    if testing.get("max_hr") and w28["hr_peak"].notna().any() and w28["hr_peak"].max() > testing["max_hr"] + 1:
        notes.append(f"Heart rate reached {w28['hr_peak'].max():.0f} bpm, above the tested max of {testing['max_hr']:g}: "
                     "the test may underestimate it, or the strap gave a spike.")
    sysm = w28["system"].unique()
    if len(sysm) > 1:
        notes.append(f"The last 28 days come from {len(sysm)} GPS systems ({_list(sysm)}), so high-speed numbers carry some device difference.")
    if testing.get("max_speed_kmh") and len(w28) and (w28["max_speed"].max() * 3.6 > testing["max_speed_kmh"] + 0.15):
        notes.append("A session in the last 28 days is faster than the tested max: a retest is due, or the file has a spike.")
    if not testing.get("max_speed_kmh") and not testing.get("max_hr"):
        notes.append("No testing data entered, so nothing is shown as a % of their max.")
    return {"head": head, "accent": accent, "facts": facts, "notes": notes}


def squad_summary(m: pd.DataFrame, ref: pd.Timestamp, col: str = "hsr_m", label: str = "HSR") -> dict:
    """The same idea for the whole group."""
    d = m[m["date"] <= ref]
    players = sorted(d["player"].unique())
    w7 = d[d["date"] > ref - pd.Timedelta(days=7)]
    srcs = d[d["date"] > ref - pd.Timedelta(days=28)]["source"].unique()
    head = f"{len(players)} player{'s' * (len(players) != 1)}, with data from {len(srcs)} source{'s' * (len(srcs) != 1)} in the last 28 days."
    usual = _usual_week(d, ref, col)
    r = (w7.groupby("player")[col].sum().reindex(players).fillna(0) / usual.reindex(players)).replace([np.inf], np.nan).dropna()
    if len(r):
        hi, lo = r.idxmax(), r.idxmin()
        accent = f"{label} this week ranges from {r[lo]:.0%} ({lo}) to {r[hi]:.0%} ({hi}) of each player's usual week." if hi != lo \
            else f"{label} this week is {r[hi]:.0%} of {hi}'s usual week."
    else:
        accent = "There isn't enough earlier data yet to compare this week with."
    facts = []
    now = w7.groupby("source")["player"].nunique().sort_values(ascending=False)
    if len(now):
        facts.append("last 7 days: " + ", ".join(f"{s} ({n} player{'s' * (n != 1)})" for s, n in now.items()))
    nomatch = [p for p in players if not ((d["player"] == p) & (d["type"] == "Match") & (d["date"] > ref - pd.Timedelta(days=28))).any()]
    facts.append(f"no match in 28 days: {_list(nomatch)}" if nomatch else "everyone has a match in the last 28 days")
    stale = [p for p in players if (ref - d[d["player"] == p]["date"].max()).days >= 3]
    notes = [f"No data in the last 3 days for {_list(stale)}."] if stale else []
    mixed = [p for p in players if d[(d["player"] == p) & (d["date"] > ref - pd.Timedelta(days=28))]["system"].nunique() > 1]
    if mixed:
        facts.append(f"{len(mixed)} of {len(players)} on more than one GPS system")
    return {"head": head, "accent": accent, "facts": facts[:3], "notes": notes}
