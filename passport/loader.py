"""Load GPS exports from any system into one tidy table: player | t (timestamp) | speed (m/s).

Shared with the SSM match assistant.

Handles the usual mess in provider exports:
  - metadata lines above the header row
  - one long file with a player column, or one file per player (name taken from filename)
  - speed in m/s or km/h
  - timestamps as datetimes, unix seconds/ms, Excel serial days, time of day, or seconds from start
  - Catapult OpenField exports: athlete name and date from the metadata lines, "Player Load" not mistaken for a name
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import BinaryIO, Iterable

import numpy as np
import pandas as pd

CANDIDATES = {
    "time": ["timestamp", "time", "datetime", "date time", "utc", "unix time", "time (s)", "elapsed time"],
    "player": ["player name", "player", "athlete", "athlete name", "name", "player_name", "player display name"],
    "speed": ["velocity (m/s)", "velocity", "speed (m/s)", "speed", "speed_ms", "speed (km/h)", "velocity (km/h)"],
    "hr": ["heart rate (bpm)", "heart rate", "hr (bpm)", "hr", "heartrate", "heart_rate", "bpm"],
}


def _read_text(src) -> str:
    if isinstance(src, (str, Path)):
        return Path(src).read_text(errors="replace")
    data = src.read()
    if hasattr(src, "seek"):
        src.seek(0)
    return data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data


def find_header_row(text: str, max_lines: int = 40) -> int:
    """Index of the first line that looks like a header with a time or speed column."""
    keys = [k for v in CANDIDATES.values() for k in v]
    for i, line in enumerate(text.splitlines()[:max_lines]):
        cells = [c.strip().strip('"').lower() for c in line.split(",")]
        if len(cells) >= 2 and any(c in keys for c in cells):
            return i
    return 0


def meta_player(text: str, max_lines: int = 40) -> str | None:
    """Athlete name from the metadata lines above the header (Catapult OpenField and similar)."""
    import re
    for line in text.splitlines()[:max_lines]:
        m = re.search(r'(?:athlete|player)(?: name)?\s*[:=,]\s*"?([^",]+?)"?\s*(?:,|$)', line, re.I)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return None


def meta_date(text: str, max_lines: int = 40) -> pd.Timestamp | None:
    """Session date from metadata lines, e.g. Catapult's '# OpenField Export : Reference time : 10/01/2026 19:20:00'."""
    import re
    for line in text.splitlines()[:max_lines]:
        if "," in line and not line.lstrip().startswith("#"):
            continue
        m = re.search(r"(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})", line)
        if m:
            d = pd.to_datetime(m.group(1), dayfirst="/" in m.group(1), errors="coerce")
            if pd.notna(d):
                return d.normalize()
    return None


def read_csv_any(src) -> pd.DataFrame:
    text = _read_text(src)
    skip = find_header_row(text)
    return pd.read_csv(io.StringIO(text), skiprows=skip)


def guess_columns(df: pd.DataFrame) -> dict[str, str | None]:
    low = {c.lower().strip(): c for c in df.columns}
    out: dict[str, str | None] = {}
    for role, names in CANDIDATES.items():
        out[role] = next((low[n] for n in names if n in low), None)
        if out[role] is None:  # fuzzy fallback
            ok = lambda lc, c: any(n in lc for n in names)
            if role == "player":  # "Player Load" (Catapult) and other numeric columns are not names
                ok = lambda lc, c: any(n in lc for n in names) and "load" not in lc and not pd.api.types.is_numeric_dtype(df[c])
            if role == "hr":  # only clear heart-rate names, never a bare "hr" inside another word
                ok = lambda lc, c: "heart" in lc or lc.startswith("hr ") or lc.endswith(" hr") or "bpm" in lc
            out[role] = next((c for lc, c in low.items() if ok(lc, c)), None)
    return out


def parse_time(s: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(s):
        x = s.astype(float)
        med = np.nanmedian(x)
        if 20000 < med < 80000 and np.nanmax(x) - np.nanmin(x) < 3:  # Excel serial days (Catapult "Excel Timestamp")
            return (pd.Timestamp("1899-12-30") + pd.to_timedelta(x, unit="D")).dt.round("10ms")
        if med > 1e11:
            return pd.to_datetime(x, unit="ms")
        if med > 1e9:
            return pd.to_datetime(x, unit="s")
        return pd.Timestamp("2000-01-01") + pd.to_timedelta(x, unit="s")
    if s.astype(str).str.match(r"^\s*\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?\s*$").mean() > 0.9:  # time of day, no date
        return pd.to_datetime("2000-01-01 " + s.astype(str).str.strip(), errors="coerce")
    # Fast path: ISO dates (2026-01-10 19:35:00.1). Then UK day-first (10/01/2026 19:35).
    t = pd.to_datetime(s, errors="coerce", format="ISO8601")
    if t.isna().mean() > 0.5:
        t = pd.to_datetime(s, errors="coerce", dayfirst=True, format="mixed")
    if t.isna().mean() > 0.5:  # maybe "HH:MM:SS.f" with no date
        t = pd.to_datetime("2000-01-01 " + s.astype(str), errors="coerce")
    return t


def load_gps(
    files: Iterable[tuple[str, object]],
    time_col: str,
    speed_col: str,
    player_col: str | None,
    speed_unit: str = "m/s",
    hr_col: str | None = None,
) -> pd.DataFrame:
    """files: iterable of (display_name, path-or-filelike). With hr_col, adds an 'hr' column (bpm; 0 or implausible = missing)."""
    parts = []
    for name, src in files:
        df = read_csv_any(src)
        if player_col and player_col in df:
            player = df[player_col].astype(str)
        else:  # one file per player: name from the export's metadata, else the filename
            player = meta_player(_read_text(src)) or Path(name).stem
        speed = pd.to_numeric(df[speed_col], errors="coerce")
        t = parse_time(df[time_col])
        if t.notna().any() and (t.dropna().dt.normalize() == pd.Timestamp("2000-01-01")).all():
            d = meta_date(_read_text(src))  # time of day only: take the date from the export header if it has one
            if d is not None:
                t = t - pd.Timestamp("2000-01-01") + d
        if speed_unit == "km/h":
            speed = speed / 3.6
        part = pd.DataFrame({"player": player, "t": t, "speed": speed})
        if hr_col and hr_col in df:
            hr = pd.to_numeric(df[hr_col], errors="coerce")
            part["hr"] = hr.where((hr >= 30) & (hr <= 235))  # 0 = no strap, outside 30-235 = artefact
        parts.append(part)
    out = pd.concat(parts, ignore_index=True).dropna(subset=["t"])
    out = out.sort_values(["player", "t"]).drop_duplicates(["player", "t"]).reset_index(drop=True)
    out["player"] = out["player"].astype("category")
    return out


SYSTEMS = ["Catapult", "STATSports", "GPEXE", "Polar", "Kinexon", "Other / unknown"]


def detect_system(text: str, columns: list[str] | None = None) -> str:
    """Best guess at the GPS system from the export's header lines and columns. Always check it."""
    head = "\n".join(text.splitlines()[:40]).lower()
    cols = " ".join(columns or []).lower()
    if "openfield" in head or "catapult" in head or "player load" in cols:
        return "Catapult"
    if "statsports" in head or "apex" in head or "sonra" in head:
        return "STATSports"
    if "gpexe" in head or "exelio" in head:
        return "GPEXE"
    if "polar" in head:
        return "Polar"
    if "kinexon" in head:
        return "Kinexon"
    return "Other / unknown"


def sample_rate(t: pd.Series) -> float:
    """Sampling rate in Hz from the median time step."""
    dt = t.sort_values().diff().dt.total_seconds()
    dt = dt[(dt > 0) & (dt < 1)]
    return float(round(1 / dt.median(), 1)) if len(dt) else float("nan")


def split_sessions(df: pd.DataFrame, gap_min: float = 30, min_minutes: float = 10) -> pd.DataFrame:
    """Add a session id: a new session starts on a new day or after a gap of gap_min minutes.

    Multi-week exports (one file with every session in it) and one-file-per-session
    exports both end up as one row group per player per session. Sessions shorter
    than min_minutes (unit switched on by mistake) are dropped.
    """
    df = df.sort_values(["player", "t"]).reset_index(drop=True)
    gap = df.groupby("player", observed=True)["t"].diff().dt.total_seconds()
    new_day = df["t"].dt.normalize() != df.groupby("player", observed=True)["t"].shift().dt.normalize()
    start = gap.isna() | (gap > gap_min * 60) | new_day
    num = start.groupby(df["player"], observed=True).cumsum()
    df["session"] = df["player"].astype(str) + " | " + num.astype(str)
    span = df.groupby("session")["t"].agg(["min", "max"])
    keep = span.index[(span["max"] - span["min"]).dt.total_seconds() >= min_minutes * 60]
    df = df[df["session"].isin(keep)].copy()
    first = df.groupby("session")["t"].transform("min")
    df["session"] = df["player"].astype(str) + " | " + first.dt.strftime("%Y-%m-%d %H:%M")
    return df
