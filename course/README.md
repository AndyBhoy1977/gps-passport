# Course: Build your own cross-club GPS app

Nine short Jupyter notebooks that take you from three messy GPS exports, from three different clubs and systems, to the engine behind GPS Passport: every session recalculated with one set of thresholds.

| # | Lesson | Checked exercises |
|---|---|---|
| 00 | Setup and tour | – |
| 01 | Reading three different exports | 3 |
| 02 | Splitting weeks of data into sessions | 2 |
| 03 | Distance and HSR with one set of thresholds | 3 |
| 04 | Efforts and accelerations | 2 |
| 05 | Individual thresholds | 2 |
| 06 | Peaks and data checks | 2 |
| 07 | Comparing across clubs | 1 + an open exercise |
| 08 | The full app | open exercises |

15 checked exercises in total. Lessons 04 and 05 also cover separate deceleration thresholds, accel/decel bands, and the men's and women's threshold presets the app offers. Each check compares your answer with the app's own code, and every lesson starts from the reference answers to the earlier ones, so a mistake never carries forward.

## Start
```bash
pip install -r requirements-course.txt
jupyter lab course/notebooks
```
Open `00_setup_and_tour.ipynb`. The sample data is made on first use (about 15 seconds). Stuck? Complete answers are in `course/solutions/`.

All data in the course is synthetic. The export layouts are mock-ups of the styles different systems use, not copies of any vendor's real format.

To rebuild the notebooks after editing `build_course.py`: `python course/build_course.py`.
