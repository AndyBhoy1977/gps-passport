"""Builds the course notebooks from one source.

    python course/build_course.py

Writes course/notebooks/ (student versions, exercises blanked out) and course/solutions/
(complete). Code between '### BEGIN SOLUTION' and '### END SOLUTION' is replaced in the
student version.
"""
from __future__ import annotations

import re
from pathlib import Path

import nbformat as nbf

HERE = Path(__file__).parent

SETUP = '''# Setup: finds the project folder so the imports work from anywhere
import sys, pathlib
ROOT = pathlib.Path.cwd()
while not (ROOT / "passport").exists() and ROOT != ROOT.parent:
    ROOT = ROOT.parent
sys.path[:0] = [str(ROOT), str(ROOT / "course")]
from checks import *
ensure_sample_data()
import numpy as np
import pandas as pd'''


def md(s): return ("md", s.strip("\n"))
def code(s): return ("code", s.strip("\n"))


LESSONS: dict[str, list] = {}

# =====================================================================================
LESSONS["00_setup_and_tour"] = [
    md("""
# 00 · Setup and tour

**Course: Build your own cross-club GPS app**

A player arrives for an international camp, or you're checking on a loan player. Their club sends four weeks of GPS data, but it's from a different brand to yours, in a different file layout, and their "HSR" uses a different speed band. The numbers don't line up with yours, or with the next club's.

Over seven short lessons you'll build the fix, piece by piece: read any raw export, split it into sessions, and recalculate every session with **one set of thresholds**, so every player is measured the same way. It's the engine behind the GPS Passport app in this repository.

After each exercise, a **check** cell tells you whether your answer matches the app's own code. Every lesson starts from the reference answers to the earlier ones, so a mistake in lesson 2 never breaks lesson 5.

| Lesson | You'll build | The sport-science idea |
|---|---|---|
| 01 | Read three different exports | What differs between providers' files |
| 02 | Split weeks of data into sessions | Days, gaps and stray recordings |
| 03 | Distance and HSR with your thresholds | How much a speed band changes the number |
| 04 | Efforts and accelerations | Why accel counts depend on smoothing |
| 05 | Individual thresholds | Absolute bands vs % of max speed |
| 06 | Peaks and data checks | Best minutes, sample rate, glitches |
| 07 | Comparing across clubs | What one set of thresholds fixes, and what it can't |
| 08 | The full app | Putting it together and making it yours |

**You need:** Python 3.10+, the packages in `requirements-course.txt`, and about 45 minutes per lesson. No API keys, no accounts.
"""),
    md("## 1. Check your packages"),
    code('''
import importlib
for pkg in ["pandas", "numpy", "plotly", "streamlit", "matplotlib", "reportlab"]:
    try:
        importlib.import_module(pkg)
        print(f"\\u2705  {pkg}")
    except ImportError:
        print(f"\\u274c  {pkg} missing: run  pip install -r requirements-course.txt")
'''),
    md("""
## 2. Make the sample data

Everything in the course uses **synthetic** data: three made-up players at three made-up clubs, then an international camp. Each club exports in a different style, so you meet the same mess you'd get in real life. No real player data is used anywhere. This cell creates it if it isn't there yet (about 15 seconds).

The layouts are mock-ups of the styles different systems use, not copies of any vendor's real format.
"""),
    code(SETUP + '''
for f in sorted(DATA.rglob("*.csv"))[:3] + [FILE_B, FILE_C, FILE_CAMP]:
    print(f"{f.relative_to(DATA)!s:55s} {f.stat().st_size / 1e6:6.1f} MB")
print(f"... and {len(list((DATA / 'PlayerA_NorthfieldFC').glob('*.csv')))} session files for Player A in total")
'''),
    md("## 3. Three clubs, three layouts\n\nLook at the first lines of one file from each club. Spot the differences before lesson 01 deals with them."),
    code('''
for f in (FILE_A, FILE_B, FILE_C):
    print("=" * 20, f.name)
    with open(f) as fh:
        for _ in range(6):
            print(fh.readline().rstrip()[:110])
'''),
    md("""
You should spot: metadata lines above the header (different in each), `Velocity` vs `Speed (km/h)` vs `speed`, time of day only vs full dates vs a big number (unix milliseconds), and one file per session vs one file for four weeks.

## 4. Where you're heading

This runs the finished engine on everything: 3 players, 4 sources, 3 systems, one set of thresholds. You'll rebuild each part yourself.
"""),
    code('''
m = ref_all_metrics()
print(f"{m['player'].nunique()} players, {len(m)} sessions, sources: {', '.join(m['source'].unique())}")
m.groupby(["player", "source", "system"])[["distance_m", "hsr_m", "sprint_m"]].mean().round(0)
'''),
    md("Ready? Open **01_reading_exports.ipynb**."),
]

# =====================================================================================
LESSONS["01_reading_exports"] = [
    md("""
# 01 · Reading three different exports

**Why this matters.** Each GPS provider, and often each club, exports differently. Before you can compare anything, every file has to become the same clean table: `player`, `t` (timestamp), `speed` (m/s). Get one detail wrong (km/h read as m/s, a timestamp misread) and every number after it is wrong, usually without an error message.
"""),
    code(SETUP),
    md("""
## Exercise 1 · Skip the metadata lines

Player A's club sends one file per session, with a few lines starting with `#` above the real header. Read `FILE_A` into `a` with `pd.read_csv`, skipping exactly those lines.
"""),
    code('''
### BEGIN SOLUTION
with open(FILE_A) as f:
    n_meta = sum(1 for line in f if line.startswith("#"))
a = pd.read_csv(FILE_A, skiprows=n_meta)
### END SOLUTION
check_read_a(a)
a.head()
'''),
    md("""
Notice `Timestamp` has no date, only the time of day. The date is in the metadata line above the header. The app's loader puts the two together; we'll use its answer from here on.

## Exercise 2 · km/h to m/s

Player B's loan club exports speed in km/h. Load the file (done for you), then make a `speed` column in **m/s**.
"""),
    code('''
b = pd.read_csv(FILE_B, skiprows=3)
print(b.columns.tolist())
### BEGIN SOLUTION
b["speed"] = b["Speed (km/h)"] / 3.6
### END SOLUTION
check_kmh(b)
'''),
    md("""
## Exercise 3 · Unix timestamps

Player C's club records at 18 Hz and writes time as **milliseconds since 1 January 1970** (a unix timestamp). Turn the `timestamp` column into real datetimes in a column called `t`.
"""),
    code('''
c = pd.read_csv(FILE_C, skiprows=1)
print(c["timestamp"].head(3).tolist())
### BEGIN SOLUTION
c["t"] = pd.to_datetime(c["timestamp"], unit="ms")
### END SOLUTION
check_unix(c)
'''),
    md("""
## How the app does it

You've just handled three layouts by hand. The app's loader (`passport/loader.py`) does the same automatically: it finds the header row, guesses which columns are time, speed and player, recognises km/h, and works out the timestamp format (ISO dates, time of day, unix seconds or milliseconds, Excel serial days). It always shows its guesses so you can correct them.
"""),
    code('''
from passport.loader import read_csv_any, guess_columns
for f in (FILE_A, FILE_B, FILE_C, FILE_CAMP):
    print(f.name[:40].ljust(42), guess_columns(read_csv_any(f)))
'''),
    md("From now on we'll start each lesson from the loader's clean tables: `ref_player_a()`, `ref_player_b()` and `ref_player_c()`. Next: **02_sessions.ipynb**."),
]

# =====================================================================================
LESSONS["02_sessions"] = [
    md("""
# 02 · Splitting weeks of data into sessions

**Why this matters.** Some clubs send one file per session; others send one file with four weeks in it. To compare sessions you need to know where each starts and ends. The rule the app uses: a new session starts on a **new day** or after a **gap of more than 30 minutes**. Anything under 10 minutes (a unit switched on by mistake) is dropped.
"""),
    code(SETUP + '''
b = ref_player_b().sort_values("t").reset_index(drop=True)
print(f"{len(b):,} rows from {b['t'].min():%d %b} to {b['t'].max():%d %b}")
b.head(3)
'''),
    md("""
## Exercise 4 · Find where sessions start

Make `starts`: one True/False per row, True where a new session begins. That's the first row, any row more than 30 minutes after the previous one, and any row on a different date from the previous one.

Tip: `b["t"].diff().dt.total_seconds()` gives the seconds since the previous row; `b["t"].dt.normalize()` gives the date at midnight.
"""),
    code('''
### BEGIN SOLUTION
gap = b["t"].diff().dt.total_seconds()
new_day = b["t"].dt.normalize() != b["t"].shift().dt.normalize()
starts = gap.isna() | (gap > 30 * 60) | new_day
### END SOLUTION
check_session_starts(starts)
'''),
    md("""
## Exercise 5 · Number the sessions and drop the short ones

Turn `starts` into a session number per row (hint: `cumsum`), put it in a column called `session`, then keep only sessions that last **10 minutes or more** from first to last sample. Store the result in `sess`.
"""),
    code('''
### BEGIN SOLUTION
b["session"] = starts.cumsum()
span = b.groupby("session")["t"].agg(["min", "max"])
keep = span.index[(span["max"] - span["min"]).dt.total_seconds() >= 10 * 60]
sess = b[b["session"].isin(keep)].copy()
### END SOLUTION
check_sessions(sess)
sess.groupby("session")["t"].agg(start="min", end="max").head(8)
'''),
    md("""
Look at the list: Player B trains Tuesday to Friday, has a match on Saturday, and on two Sundays there's an extra short session. Those are top-ups for a player on the bench, which you'll see again in lesson 07.

The app's `split_sessions` does exactly this and names each session after the player and start time. Next: **03_thresholds.ipynb**.
"""),
]

# =====================================================================================
LESSONS["03_thresholds"] = [
    md("""
# 03 · Distance and HSR with one set of thresholds

**Why this matters.** This is the heart of the app. A club's "HSR distance" depends on the speed band it chose: 18, 19.8, 21 km/h are all common. Compare two players' HSR from two clubs and you may just be comparing two thresholds. Recalculate both from the raw speed with the same band and the difference goes away.

**Distance from speed:** each sample adds `speed × time since the previous sample`. If the gap is longer than 1 second the signal was lost, so that gap adds nothing: guessing what happened would invent running.
"""),
    code(SETUP + '''
a = ref_player_a().sort_values("t").reset_index(drop=True)
a.head(3)
'''),
    md("""
## Exercise 6 · Total distance

Make a `dt` column (seconds since the previous sample, 0 for the first row, and 0 wherever the gap is longer than `MAX_GAP`), then a `dist` column (`speed × dt`), and put the session total in `total`.
"""),
    code('''
### BEGIN SOLUTION
a["dt"] = a["t"].diff().dt.total_seconds().fillna(0)
a.loc[a["dt"] > MAX_GAP, "dt"] = 0
a["dist"] = a["speed"] * a["dt"]
total = a["dist"].sum()
### END SOLUTION
check_distance(total)
'''),
    md("""
## Exercise 7 · HSR distance for any threshold

Write `hsr_m(df, threshold)` that returns the distance covered at or above `threshold` (m/s). `df` has columns `v` (speed, already cleaned of glitches) and `dist`.
"""),
    code('''
def hsr_m(df, threshold):
    ### BEGIN SOLUTION
    return df.loc[df["v"] >= threshold, "dist"].sum()
    ### END SOLUTION

check_hsr_fn(hsr_m)
'''),
    md("""
## Exercise 8 · Three clubs, one session

`CLUB_BANDS` holds three clubs' HSR thresholds (converted to m/s). Build a table `tbl` with columns `club` and `hsr_m`: Player A's HSR for this one session under each club's band.
"""),
    code('''
p = ref_prepare(ref_player_a())     # the app's cleaned version: v, dist, dt ...
print(CLUB_BANDS)
### BEGIN SOLUTION
tbl = pd.DataFrame({"club": list(CLUB_BANDS), "hsr_m": [hsr_m(p, thr) for thr in CLUB_BANDS.values()]})
### END SOLUTION
check_threshold_table(tbl)
tbl
'''),
    code('''
import matplotlib.pyplot as plt
fig, ax = plt.subplots(figsize=(7, 2.6))
ax.barh(tbl["club"], tbl["hsr_m"], color="#C9A24A")
for y, v in enumerate(tbl["hsr_m"]):
    ax.text(v + 5, y, f"{v:.0f} m", va="center", fontsize=9)
ax.set_xlabel("HSR distance (m), same session")
ax.spines[["top", "right"]].set_visible(False)
plt.tight_layout(); plt.show()
'''),
    md("""
Same player, same session, very different "HSR". That gap is entirely the threshold. It's why the app ignores clubs' summary numbers and recalculates everything from the raw speed.

Next: **04_efforts_and_accels.ipynb**.
"""),
]

# =====================================================================================
LESSONS["04_efforts_and_accels"] = [
    md("""
# 04 · Efforts and accelerations

**Why this matters.** Counts of efforts and accelerations are even less comparable between clubs than distances, because they depend on more choices: the speed or acceleration threshold, how long an effort must last, and how much the speed is smoothed first. If two clubs make different choices, their counts can differ a lot for the same running.
"""),
    code(SETUP + '''
p = ref_prepare(ref_player_a())
v, dt = p["v"].values, p["dt"].values
'''),
    md("""
## Exercise 9 · Count efforts

Write `count_efforts(v, dt, threshold, min_s)`: the number of continuous stretches where speed is at or above `threshold` that last at least `min_s` seconds. A stretch's duration is the sum of `dt` over its samples.

The first lines find where each stretch starts and ends for you.
"""),
    code('''
def count_efforts(v, dt, threshold, min_s):
    mask = (v >= threshold).astype(int)
    edges = np.diff(np.concatenate([[0], mask, [0]]))
    starts, ends = np.where(edges == 1)[0], np.where(edges == -1)[0]   # each stretch is v[start:end]
    cs = np.concatenate([[0], np.cumsum(dt)])                          # running total of time
    ### BEGIN SOLUTION
    durations = cs[ends] - cs[starts]
    return int((durations >= min_s).sum())
    ### END SOLUTION

check_efforts(count_efforts)
print("HSR efforts:", count_efforts(v, dt, HSR, 1.0), "· sprint efforts:", count_efforts(v, dt, SPRINT, 1.0))
'''),
    md("""
## Exercise 10 · Accelerations, and why smoothing matters

GPS speed is noisy, so acceleration (change in speed ÷ time) is noisier still. The app smooths speed first with a **centred rolling mean over 0.5 s** (5 samples at 10 Hz), then counts accelerations of at least 3 m/s² lasting at least 0.5 s.

Make `vs` (smoothed speed), `acc` (change in `vs` ÷ `dt`, 0 where `dt` is 0) and `n_accels` using your `count_efforts` on `acc`.
"""),
    code('''
### BEGIN SOLUTION
vs = pd.Series(v).rolling(5, center=True, min_periods=1).mean().values
acc = np.zeros(len(vs))
acc[1:] = np.where(dt[1:] > 0, np.diff(vs) / np.where(dt[1:] > 0, dt[1:], 1), 0)
acc = np.clip(acc, -10, 10)
n_accels = count_efforts(acc, dt, 3.0, 0.5)
### END SOLUTION
check_accels(n_accels)
'''),
    md("Now see how much the smoothing choice alone changes the count, on exactly the same data:"),
    code('''
for w in (1, 3, 5, 10, 20):
    s = pd.Series(v).rolling(w, center=True, min_periods=1).mean().values
    a_ = np.zeros(len(s)); a_[1:] = np.where(dt[1:] > 0, np.diff(s) / np.where(dt[1:] > 0, dt[1:], 1), 0)
    print(f"smoothing over {w / 10:.1f} s: {count_efforts(np.clip(a_, -10, 10), dt, 3.0, 0.5):4d} accelerations")
'''),
    md("""
This is why the app lets you set the smoothing once, in the sidebar, and applies it to every file. Two clubs' accel counts can't be compared; two players recalculated with the same smoothing can.

## Decelerations and bands

Clubs don't only differ on smoothing. Many use a different threshold for decelerations than for accelerations, and many report counts in bands (2, 3, 4 m/s²). Your `count_efforts` handles all of it: a deceleration is just `acc` at or below a negative threshold.
"""),
    code('''
for band in (2, 3, 4):
    print(f"{band} m/s² or more:  {count_efforts(acc, dt, band, 0.5):3d} accelerations · {count_efforts(-acc, dt, band, 0.5):3d} decelerations")
'''),
    md("""
The app has separate accel and decel thresholds in the sidebar, plus a list of extra bands that are counted for every file and shown on the player profile.

Next: **05_individual_thresholds.ipynb**.
"""),
]

# =====================================================================================
LESSONS["05_individual_thresholds"] = [
    md("""
# 05 · Individual thresholds

**Why this matters.** A fixed 5.5 m/s band means something different for a centre-back whose top speed is 8.2 m/s and a winger who reaches 9.5. Many practitioners prefer bands as a **percentage of each player's max speed**. The app offers both: the same m/s bands for everyone, or a % of each player's max (from a speed test if you enter one, otherwise the highest speed in their uploaded data).

A raw top speed is easily inflated by one noisy sample, so the app takes the highest **0.5-second average**.
"""),
    code(SETUP + '''
p = ref_prepare(ref_player_a())
'''),
    md("""
## Exercise 11 · Top speed

Put the highest 0.5-second rolling average of `p["v"]` in `top` (5 samples at 10 Hz).
"""),
    code('''
### BEGIN SOLUTION
top = p["v"].rolling(5, min_periods=1).mean().max()
### END SOLUTION
check_top_speed(top)
print(f"Raw single-sample max for comparison: {p['v'].max():.2f} m/s")
'''),
    md("""
## Exercise 12 · Thresholds from max speed

Suppose Player A's tested max speed is 8.9 m/s. Set `hsr` to 65% of it and `sprint` to 85%.
"""),
    code('''
vmax = 8.9
### BEGIN SOLUTION
hsr = 0.65 * vmax
sprint = 0.85 * vmax
### END SOLUTION
check_relative(hsr, sprint, vmax)
'''),
    md("""
In the app, change **Speed thresholds** in the sidebar to *% of each player's max speed* and every session is recalculated with each player's own bands. Try it with the sample data and watch the HSR figures move.

## Presets: men's and women's football

Absolute thresholds built on men's football undercount high-speed running and sprinting in women's matches. The app starts from a preset you can then adjust:

- **Men's / general:** the common absolute zones: standing 0–0.2, walking 0.2–7.2, jogging 7.2–14.4, high-intensity running 14.4–19.8, HSR 19.8–25.2, sprinting above 25.2 km/h.
- **Women's (UEFA / FIFA tournament zones):** 0–7, 7–13, 13–19, 19–23 and above 23 km/h, as in the UEFA Women's EURO 2025 physical report. HSR there is zones 4 and 5 (above 19 km/h). Those reports use optical tracking, not GPS.
- **Women's (Bradley & Vescovi, 2015):** HSR from 15–16 km/h (the app uses 15.5) and sprinting from 20 km/h for senior players.

Run the cell to see how much the choice changes one session's HSR.
"""),
    code('''
from passport.metrics import PRESETS
for name, pr in PRESETS.items():
    hsr_ms = pr["hsr"] / 3.6
    print(f"{name:45s} HSR from {pr['hsr']:>4} km/h: {p.loc[p['v'] >= hsr_ms, 'dist'].sum():5.0f} m")
'''),
    md("""
The sample players are made up and their speeds are synthetic, so read this as how much a threshold moves the number, not as what a real player would cover.

Next: **06_peaks_and_checks.ipynb**.
"""),
]

# =====================================================================================
LESSONS["06_peaks_and_checks"] = [
    md("""
# 06 · Peaks and data checks

**Why this matters.** Two things before you trust any comparison. First, totals hide intensity: the **best minute** of running tells you more about what a player can produce than the session total does. Second, data from other clubs needs checking: the sample rate (10 or 18 Hz), lost signal and impossible speeds all change the numbers if you don't catch them.
"""),
    code(SETUP + '''
p = ref_prepare(ref_player_a())
'''),
    md("""
## Exercise 13 · Best minute

Add up `dist` in each whole second of the session (`p["sec"]` is seconds from the start), fill missing seconds with 0, take a 60-second rolling sum, and put its maximum (in metres per minute) in `best1`.
"""),
    code('''
### BEGIN SOLUTION
per_s = p.groupby(np.floor(p["sec"]).astype(int))["dist"].sum()
per_s = per_s.reindex(range(per_s.index.max() + 1), fill_value=0)
best1 = per_s.rolling(60).sum().max()
### END SOLUTION
check_peak(best1)
'''),
    md("""
## Exercise 14 · Checking a file from another club

One of Player C's sessions (18 Hz) contains a burst of impossible speeds. `g` holds that session. Make a dict `q` with:
- `hz`: the sample rate (number of samples ÷ seconds from the first to the last sample)
- `glitches`: the number of samples faster than `GLITCH` (10.5 m/s)
"""),
    code('''
c = ref_sessions(ref_player_c())
worst = c.groupby("session")["speed"].max().idxmax()
g = c[c["session"] == worst]
print(worst, f"· max speed in the file: {g['speed'].max():.1f} m/s")
### BEGIN SOLUTION
elapsed = (g["t"].iloc[-1] - g["t"].iloc[0]).total_seconds()
q = {"hz": round(len(g) / elapsed, 1), "glitches": int((g["speed"] > GLITCH).sum())}
### END SOLUTION
check_quality(q)
'''),
    md("""
A 14.8 m/s "sprint" is a GPS error, not a player. The app ignores those samples (no distance, not counted as top speed), and lists every session with glitches or lost signal on the Upload page, so you see them before you compare anyone.

Next: **07_comparing_clubs.ipynb**.
"""),
]

# =====================================================================================
LESSONS["07_comparing_clubs"] = [
    md("""
# 07 · Comparing across clubs

**Why this matters.** Now everything is measured the same way, you can put a player's club weeks next to their camp, or one loan player next to another club's player.

**What one set of thresholds fixes, and what it can't.** It removes the differences between clubs' speed bands, smoothing and effort rules. It does **not** remove differences between devices: GPS systems filter and read differently, more so at high speed. So the app keeps the system's name on every session, and you should read sprint numbers from different systems with care.
"""),
    code(SETUP + '''
m = ref_all_metrics()
m[["player", "date", "source", "system", "minutes", "distance_m", "hsr_m", "sprint_m"]].head()
'''),
    md("""
## Exercise 15 · 7 and 28-day totals

Build `tbl` with one row per player and columns `player`, `hsr_m_7d` and `hsr_m_28d`: total HSR over the 7 and 28 days up to and including `ref` (5 December 2026), across **every** source.

"Last 7 days" means dates after `ref - 7 days`, up to and including `ref`.
"""),
    code('''
ref = pd.Timestamp("2026-12-05")
### BEGIN SOLUTION
rows = []
for player, g in m.groupby("player"):
    rows.append({"player": player,
                 "hsr_m_7d": g.loc[(g["date"] > ref - pd.Timedelta(days=7)) & (g["date"] <= ref), "hsr_m"].sum(),
                 "hsr_m_28d": g.loc[(g["date"] > ref - pd.Timedelta(days=28)) & (g["date"] <= ref), "hsr_m"].sum()})
tbl = pd.DataFrame(rows)
### END SOLUTION
check_rolling(tbl)
tbl
'''),
    md("## One timeline, every source\n\nEach player's daily HSR, coloured by where it was done:"),
    code('''
import matplotlib.pyplot as plt
colours = {"Northfield FC": "#C9A24A", "Harbour Athletic (loan)": "#5B8DEF", "Rivermouth United": "#6A9F7E", "International camp": "#E07A5F"}
fig, axes = plt.subplots(3, 1, figsize=(9, 6), sharex=True)
for ax, (player, g) in zip(axes, m.groupby("player")):
    for src, s in g.groupby("source"):
        ax.bar(s["date"], s["hsr_m"], color=colours[src], label=src, width=0.8)
    ax.set_title(player, loc="left", fontsize=10, fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=7, frameon=False, loc="upper left")
axes[1].set_ylabel("HSR (m)")
import matplotlib.dates as mdates
axes[-1].xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=0))
axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
plt.tight_layout(); plt.show()
'''),
    md("""
Read it like a practitioner. Player B, on loan, has very little match HSR (he's mostly on the bench) and two short top-up sessions. Before camp, that's a player whose high-speed running may need building back up. That's the kind of decision this app is for.

## Open exercise (no check)

Add one more column to your table: HSR per minute of recorded time over 28 days (`hsr_m ÷ minutes`). Which player looks different once time on the pitch is taken into account?
"""),
    code('''
# Your code here
'''),
    md("Next: **08_the_full_app.ipynb**."),
]

# =====================================================================================
LESSONS["08_the_full_app"] = [
    md("""
# 08 · The full app

You've built every part of the engine. Here's where each lives in the app:

| You built | In the app |
|---|---|
| Reading exports (01) | `passport/loader.py`: `read_csv_any`, `guess_columns`, `load_gps` |
| Sessions (02) | `passport/loader.py`: `split_sessions` |
| Distance, HSR, efforts, accels, peaks (03, 04, 06) | `passport/metrics.py`: `prepare`, `session_metrics` |
| Individual thresholds (05) | `passport/metrics.py`: `Thresholds.for_player` |
| 7 and 28-day totals (07) | `passport/metrics.py`: `rolling_load` |
| Presets, decels and bands (04, 05) | `passport/metrics.py`: `PRESETS`, `Thresholds` |
| Player cards and profiles | `passport/people.py`, `views/2_Squad.py`, `views/1_Players.py` |
| The pages | `upload.py`, `views/1_Players.py` (profile), `views/2_Squad.py` (squad) |

## Run it
```bash
streamlit run app.py
```
Tick **Use sample data** on the Upload page and click **Load and calculate**. Open **Squad** for the group view, then click **Open profile** on any player card for their individual workload.
"""),
    code(SETUP + '''
from passport.metrics import Thresholds
m = ref_metrics(ref_player_a(), Thresholds(hsr=5.0, sprint=6.5))
m[["session", "distance_m", "hsr_m", "sprint_m", "accels", "max_speed", "peak_1min_m_per_min"]]
'''),
    md("""
## Make it yours: open exercises

No checks here. Try one or more.

1. **Your league's preset.** Add an entry to `PRESETS` in `passport/metrics.py` with your zones, HSR and sprint thresholds, and a note saying where they come from. It appears in the sidebar's *Starting point* list.
2. **A new metric.** Add HSR per minute to `session_metrics`: find where each `r = {...}` row is built and add `"hsr_per_min"`. Then show it on the Players page.
3. **A new export layout.** If a club's file doesn't load, add its column names to `CANDIDATES` in `passport/loader.py`, or a header phrase to `detect_system`. Then share it with everyone through a GitHub issue or pull request.
4. **Session periods.** Match-day exports often include the warm-up. Add a way to trim a session to a start and end time before it's measured.
5. **More on the profile.** Add a player detail (date of birth for age group, or dominant foot) to `passport/people.py` and show it on the squad cards.
6. **Your own data.** Once you have a data-sharing agreement, run a real club export through the app on your own machine. Never upload real player data to a public demo.

## Where next
- Run the tests (`pytest -q`) before and after any change.
- Questions or a file that won't load? Open an issue on GitHub and pick the form that fits.

**Well done.** You've built a tool that puts every club's GPS data on the same footing.
"""),
]


# =====================================================================================
SOL = re.compile(r"(?P<indent>[ \t]*)### BEGIN SOLUTION\n.*?[ \t]*### END SOLUTION\n?", re.S)


def student(src: str) -> str:
    return SOL.sub(lambda m: f"{m['indent']}# YOUR CODE HERE\n{m['indent']}raise NotImplementedError(\"Write your code here\")\n", src)


def solution(src: str) -> str:
    return re.sub(r"[ \t]*### (BEGIN|END) SOLUTION\n?", "", src)


def build() -> None:
    for folder, transform in (("notebooks", student), ("solutions", solution)):
        out = HERE / folder
        out.mkdir(exist_ok=True)
        for name, cells in LESSONS.items():
            nb = nbf.v4.new_notebook()
            nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
            for kind, src in cells:
                nb.cells.append(nbf.v4.new_markdown_cell(src) if kind == "md" else nbf.v4.new_code_cell(transform(src)))
            nbf.write(nb, out / f"{name}.ipynb")
    print(f"Built {len(LESSONS)} notebooks in course/notebooks and course/solutions")


if __name__ == "__main__":
    build()
