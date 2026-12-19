# GPS Passport

One view of a player's running, whichever club or GPS system recorded it.

International call-ups and loan players arrive with GPS data from clubs that use different systems and different speed bands, so their reports never line up. GPS Passport takes each club's **raw export** and recalculates every session with **one set of thresholds**, so you compare like with like: the player's last four weeks at their club next to what they do in camp, or a loan player's week next to what they'd do at the parent club.

Built by Andy Wiseman · Soccer Science Mentor.

## What it does

- **Reads raw exports from any system.** One file per session, one file per player covering weeks, or one file with several players. Metadata lines above the header, m/s or km/h, 10 Hz or 18 Hz, ISO dates, time of day only, unix or Excel timestamps. The column guesses are shown so you can check them.
- **Splits long exports into sessions** at each new day and at long gaps.
- **One set of thresholds** (sidebar): HSR and sprint in m/s, or as a % of each player's max speed (tested, or the highest in the data); acceleration and deceleration size and minimum duration; speed zones; glitch filter; lost-signal gap. Change one and every session is recalculated.
- **Per session:** distance, m/min, distance in each zone, HSR and sprint distance and efforts, accelerations and decelerations, top speed, best 1, 3 and 5-minute running rates, sample rate, signal lost and glitches.
- **Players page:** last 7 days against the 4-week weekly average, a six-week timeline coloured by source (club, loan club, camp), averages by session type and source, speed profile by source, the intensity–duration curve, and a PDF player profile.
- **Squad page:** everyone's last 7 or 28 days stacked by source, 7 and 28-day totals, match exposure, and data quality.

## What it can't fix

The same thresholds remove the differences between clubs' speed bands. They don't remove differences between devices: GPS systems filter differently and read differently, more so at high speed. Every session keeps the name of its system, and the app says so whenever a player's sessions come from more than one. Compare sprint numbers across systems with care.

Session summaries (totals per session or drill) can't be recalculated. Ask for the raw second-by-second export.

## Run it

**In the browser (GitHub Codespaces):** Code → Codespaces → Create codespace. It installs, makes the sample data and opens the app.

**On your laptop:**
```bash
pip install -r requirements.txt
python tools/make_sample.py --out sample_data   # optional: the app makes it on first use
streamlit run app.py
```
Tick **Use sample data** on the Upload page to try it: three made-up players at three made-up clubs, each club exporting in a different style, then an international camp.

## Course

The `course/` folder has nine Jupyter notebooks that walk you through building the engine yourself, with 15 exercises that check your answers against the app's own code. See [course/README.md](course/README.md).

## Getting help

Open an issue on GitHub (**Issues → New issue**) and pick the form that fits: *My GPS export won't load*, *Bug report*, *Question* or *Feature idea*. Issues are public, so never attach real player data: paste the first lines of a file with names replaced, or reproduce the problem with the sample data.

## Data protection

This is other clubs' player data. Use it under a data-sharing agreement, and run the app on your own machine or your organisation's approved server. Never upload real player data to a public hosted demo. CSV files are git-ignored so they can't be committed by accident.

## Project structure
```
app.py                  starts the app and its page menu
upload.py               Upload: files, columns, sources, sessions, data checks
views/1_Players.py      one player across every source
views/2_Squad.py        everyone side by side
passport/loader.py      reads any export (shared with the SSM match assistant)
passport/metrics.py     thresholds and every calculation
passport/report.py      PDF player profile
passport/ui.py          sidebar, loading, caching, chart style
tools/make_sample.py    synthetic sample data (mock layouts, not real vendor exports)
course/                 build-it-yourself notebooks, checks and solutions
tests/                  pytest
```

## Licence

MIT. See LICENSE.
