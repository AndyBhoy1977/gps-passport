# GPS Passport

**Try the demo:** [gps-passport.streamlit.app](https://gps-passport.streamlit.app/) (made-up sample data only, so never upload real players' files to it). **The course:** [course/](course/).

One view of a player's running, whichever club or GPS system recorded it.

International call-ups and loan players arrive with GPS data from clubs that use different systems and different speed bands, so their reports never line up. GPS Passport takes each club's **raw export** and recalculates every session with **one set of thresholds**, so you compare like with like: the player's last four weeks at their club next to what they do in camp, or a loan player's week next to what they'd do at the parent club.

Built by Andy Wiseman · Soccer Science Mentor.

## What it does

- **Reads raw exports from any system.** One file per session, one file per player covering weeks, or one file with several players. Metadata lines above the header, m/s or km/h, 10 Hz or 18 Hz, ISO dates, time of day only, unix or Excel timestamps. The column guesses are shown so you can check them.
- **Splits long exports into sessions** at each new day and at long gaps.
- **One set of thresholds** (sidebar), starting from a preset you can then adjust:
  - *Men's / general*: the common absolute zones (standing 0–0.2, walking 0.2–7.2, jogging 7.2–14.4, high-intensity running 14.4–19.8, HSR 19.8–25.2, sprinting >25.2 km/h).
  - *Women's (UEFA / FIFA tournament zones)*: 0–7, 7–13, 13–19, 19–23, >23 km/h, with HSR from 19 km/h, as in the UEFA Women's EURO 2025 physical report (which uses optical tracking).
  - *Women's (Bradley & Vescovi, 2015)*: HSR from 15.5 km/h (they recommend 15–16) and sprinting from 20 km/h.
  - *Custom*: your own.

  HSR and sprint in km/h, or as a % of each player's max speed (tested, or the highest in the data). Separate acceleration and deceleration thresholds, extra accel/decel bands counted for every file (default 2, 3 and 4 m/s²), minimum durations, speed smoothing, glitch filter and lost-signal gap. Change one and every session is recalculated.
- **Per session:** distance, m/min, distance in each zone, HSR and sprint distance and efforts, accelerations and decelerations, top speed, best 1, 3 and 5-minute running rates, sample rate, signal lost and glitches.
- **Players page (the profile):** last 7 days against the 4-week weekly average, a six-week timeline coloured by source (club, loan club, camp), averages by session type and source, speed profile by source, the intensity–duration curve, and a PDF player profile.
- **Squad page:** a card for each player (picture, number, position, where they've been playing, recent numbers) that opens their profile; everyone's last 7 or 28 days stacked by source; 7 and 28-day totals; match exposure; data quality.
- **Player profiles:** picture, number and position, the sources and systems their data came from, weekly workload (totals per week stacked by source, with the weekly average), plus everything on the Players page. Pictures are drawn placeholders unless you upload a photo, which stays in the browser session and isn't saved.
- **Summary sentence:** each profile and the Squad page open with a plain-English line written from the numbers, such as "Player B's last 7 days came from the International camp. HSR was 133% of their usual week. The weeks before came from Harbour Athletic (loan)." It's worked out with fixed rules, not AI, and lists what's missing or worth checking: gaps with no data, a club that hasn't sent the latest week, exports without heart rate, more than one GPS system, values above the tested max.
- **What we have:** a coverage table and timeline per player and for the squad. It shows each club, federation or camp that sent data, the system, first and last day, days since the last file, days with data, the longest gap and whether it has heart rate. Check it first when a new export arrives.
- **Testing data:** enter each player's tested max speed, max heart rate and test date (on the profile, or for the whole squad on the Squad page). Every club's sessions are then reported against them: top speed as a % of tested max, efforts at or above 90% of it and days since the last one, peak heart rate, minutes above 85% and 90% of HRmax, and time in heart-rate zones. It flags data that goes above the tested value (a retest is due, or the file has a spike). In "% of each player's max speed" mode, the thresholds use the tested max speed.
- **Heart rate:** read from the export when there's a heart-rate column (picked up automatically, or chosen on the Upload page). Sources without it are listed, not guessed.

## References for the presets

- Bradley PS, Vescovi JD. Velocity thresholds for women's soccer matches: sex specificity dictates high-speed-running and sprinting thresholds. *IJSPP* 2015;10:112–116.
- UEFA. *UEFA Women's EURO 2025 Physical Analysis* (speed zones as used for the UEFA Women's Champions League and FIFA Women's World Cup).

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
passport/people.py      player details and placeholder pictures
tools/make_sample.py    synthetic sample data (mock layouts, not real vendor exports)
course/                 build-it-yourself notebooks, checks and solutions
tests/                  pytest
```

## Licence

MIT. See LICENSE.
