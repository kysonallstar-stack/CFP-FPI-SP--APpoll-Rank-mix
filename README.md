# CFB Blend

A weekly college football projection system: our own preseason-to-postseason team
ratings, game predictions, who *should* make the playoff (two ways), and 12-team
playoff odds from 10,000 simulated seasons. Think of the baseball projection
systems (FanGraphs, Baseball-Reference), for college football.

**Site:** https://kysonallstar-stack.github.io/CFP-FPI-SP--APpoll-Rank-mix/
(updates Sunday 1:17 p.m. Mountain, about an hour after the AP poll, with follow-up
checks Monday and Wednesday mornings; takes the offseason off)

## The method, in plain language

**1. Our model** (`src/project.py`, tested in [reports/PROJECTION.md](reports/PROJECTION.md)).
- *Preseason:* a regression fit on 2014–2025 using last season's rating (and the
  one before), returning production, roster talent, recruiting, transfers and
  coaching changes. The projections are spread back out ×1.4, because last
  season's rating is itself noisy and pulls everything toward average.
- *In season:* every game adds two opponent-adjusted looks at each team, the final
  margin (capped at 40) and play-by-play efficiency without garbage time
  (`src/live.py`). Games against FCS teams count half. The preseason projection
  counts as 4 games of evidence, so a team is under half preseason after 3 games
  and under a fifth by season's end.
- Tested on 2021–2026 using only what was known each week: it misses the final
  margin by 12.6 points per game, against Vegas's 12.0 (closing) and 12.2
  (opening). Ideas tried to close the gap: [reports/EXPERIMENTS.md](reports/EXPERIMENTS.md).

**2. The rating** blends our model with ESPN's **SP+** and **FPI** (z-scores):
half ours through week 3, 30% ours from week 5. On 2026 games that mix predicted
as well as SP+ and FPI alone. SP+ and FPI are read straight from ESPN, falling
back to CollegeFootballData's copy. **The AP poll is not in the rating:** it
didn't improve predictions, so it's shown for comparison only. The rating is in
points, so the difference between two teams is a predicted margin.

**3. Who should be in?** (`src/lenses.py`). Two views next to the committee's,
from week 4 on:
- *Best so far:* our model fit on this season's results only (no preseason, no polls).
- *Earned:* strength of record, the chance that the 12th-best team by results
  would do at least as well against the same schedule.
Each gets a 12-team field under the real rules (conference champions, the best
Group of 6 team, Notre Dame's rule). Each team also gets a *likely rank* range
(where it lands 80% of the time, given the model's uncertainty).

**4. The committee.** Playoff odds predict the *real* committee, so they use a
separate *selection rating*: the rating blended with the AP poll (25% → 40% over
weeks 5–12), with the committee's own rankings replacing the AP once released.

**5. Game odds.** Predicted margin = rating difference × 0.9 + 2.7 points for
the home team (0 at a neutral site). A normal distribution with a standard
deviation of 16 points turns that into a win probability. Home field and the
standard deviation were measured from 2025 games, and the 0.9 comes from the
backtest.

Each upcoming game also shows an expected score beside the win chances. The gap
between the two numbers is the predicted margin; the total comes from a separate
fit of how many points each team's games have had this season (offense and
defense, adjusted for opponents). It is a typical score, not a prediction that
the game lands exactly there.

**6. The season simulation.** 10,000 times over, we:
- play every remaining game;
- set up each conference title game from the simulated standings (top two by
  conference win percentage; the Sun Belt uses its East and West division
  winners). Ties go to the team with the better record against the other tied
  teams, then against common conference opponents, then the higher rating;
- give each Pac-12 team a stand-in game in the conference's late-scheduled
  "flex week" until the real matchups are announced (neutral site, against an
  opponent rated at the Group of 6 median);
- simulate the title games;
- pick the 12-team field using the 2026-27 rules. The four Power 4 champions
  get automatic bids. So does the highest-ranked Group of 6 team, champion or
  not. Notre Dame gets one if it's in the committee's top 12. The rest are
  at-large picks. The top four teams get byes.

Each simulated season also draws how much better or worse each team *really*
is than its current rating, based on how much ratings actually moved in past
seasons. A team that's secretly better wins more of *all* its games, which
keeps the odds from being overconfident.

**7. This week's games.** Every game next week, sortable three ways:
- *Best games*: both teams are good (ranked by the weaker team's rating).
- *Playoff swing*: how much the result changes playoff odds, added up over
  every team it affects. Small changes that could just be random noise from
  the simulation are left out.
- *Closest*: nearest to a coin flip.

**Change from last week.** The rankings show how many places each team moved
(±) and how much its rating changed (Rtg ±). Each team page shows rank and
rating by week, and for finished games how the result compared with what the
model predicted beforehand. Beating expectations is what raises a rating.
If SP+ or FPI hasn't been updated at the source since an earlier week, the
footer says which week the numbers date from; in those weeks, changes come
only from the poll.

**8. What if.** Pick winners of any remaining games and re-run 5,000 seasons
with those results locked in. The simulation runs in your browser
(`site/sim.js`, a copy of the Python simulator; a test checks the two agree).
Each team's page has a "What if they win out?" shortcut.

**Projected bracket.** The Bracket tab shows the field "if the season went as
expected": each conference's most likely champion, then the selection rules
applied to each team's average committee score across the simulations. Every
matchup shows win chances (first round at the higher seed, later rounds
neutral), and each team's title odds are worked out exactly through the
bracket. The What-if tab redraws it with your picks.

**9. Selection Day.** Once every conference title game is final and the
committee's final rankings are out, the site stops simulating and shows the
real field: seeds, byes and first-round matchups, taken from the committee's
ranking and the actual champions. Replaying 2025 this way reproduces the
actual 2025 bracket exactly. The committee only publishes a Top 25, so when an
automatic bid goes to an unranked team (2026: no Group of 6 team was ranked),
the teams in the announced bracket (read from ESPN's postseason schedule) come
first, then our own committee score.

**10. The offseason.** From February through July the weekly job exits
without doing anything. In August it picks up the new season on its own.

## When polls come out on different days

Polls don't arrive on a fixed schedule. The AP is usually Sunday; CFP rankings
come out Tuesday nights in November and on Sunday of Selection Day; either can
be late. So:
- A week's *games* are frozen once they're final, but its *polls* are
  re-downloaded on every run (one API call covers the whole season). A late
  poll is picked up by the next run.
- ESPN publishes SP+ on Sunday mornings (about 10:45 a.m. Eastern), updates FPI
  daily, and posts the AP poll Sunday afternoon, so all three are read from
  ESPN. CollegeFootballData's copies arrive on no fixed schedule (more than
  three days behind in early October 2026); each time they change, the date is
  logged in `data/raw/<season>/source_updates.json`.
- The job runs Sunday at 1:17 p.m. Mountain, about an hour after the AP poll, with
  follow-up checks Monday and Wednesday at 10:17 (anything late or failed, and
  the committee's Tuesday rankings). If nothing new was downloaded, nothing is
  published.
- Until a poll is released, the site uses the most recent one and says so in
  the footer, e.g. "CFP rankings is from week 9 (this week's isn't out yet)".
- The latest SP+/FPI snapshot is re-taken on each run until the next week
  finishes, so a mid-week update to those ratings is also picked up.

## Known weaknesses

- **The preseason projection is a guess.** It counts as 4 games of evidence, so
  a team far better or worse than projected takes about a month to fully show
  up. The *Best so far* view and the *Likely rank* ranges exist so the site stays
  useful when the projection is wrong.
- **Vegas is better.** Our model alone misses by about half a point more per game
  than the closing line over 2021–2026, most in the first two weeks.
- **Few games between conferences.** Conferences mostly play themselves, so
  cross-conference strength rests on a small number of non-conference games
  (about 160–175 FBS-vs-FBS games a season). One lopsided September result can
  shift a whole conference.
- **The committee is an approximation.** The simulated committee ranks teams by
  rating, subtracts 8.5 points per loss and adds 0.5 for a conference title.
  Those numbers were fitted to the 2024 and 2025 final rankings, and got 9–10
  of each season's top 12 right. The real committee weighs head-to-head
  results, strength of schedule, "eye test" and much more. Treat playoff odds
  as "what usually happens", not a prediction of the committee's thinking.
- **Injuries aren't modeled**, especially quarterback injuries. A team that
  loses its starting QB keeps its rating until its results drag it down.
- **Simplified tiebreakers.** Conference ties are broken by record among the
  tied teams, then record against common opponents, then rating. Real
  tiebreakers go further (opponents' records, the ACC's new "body of work"
  step, the American's computer average).
- **Data gaps.**
  - The data source (CollegeFootballData) only serves current SP+ and FPI
    values, so this project saves a weekly snapshot starting with 2026 week 4.
  - SP+, FPI and the AP poll come from ESPN pages and feeds that aren't official
    data products and can change without notice. Each one falls back to
    CollegeFootballData (older SP+/FPI, Top 25 only) if it can't be read, and
    the pipeline logs a warning.
  - ESPN's SP+ table abbreviates names ("N. Mex. St."). Up to three names we
    don't recognize are skipped (those teams use CollegeFootballData's SP+);
    more than that and the whole table falls back. Either way the phone
    notification says so; add the name to `config/team_aliases.yaml`.
  - ESPN's SP+ article gets a new id each season (the number in its web
    address); add it to `espn.sp_article_id` in `config.yaml`.
  - Committee rankings have no points, so rank *r* is treated as 26 − *r*.
  - The Pac-12's "flex week" games are stand-ins against a generic opponent
    until the real matchups are scheduled.

## How well does it work?

The 2026 season is reviewed in [reports/REVIEW_2026.md](reports/REVIEW_2026.md):
real SP+/FPI predictions scored week by week, playoff odds against the actual
field, and the committee model against the weekly CFP rankings.

The projection model is tested in [reports/PROJECTION.md](reports/PROJECTION.md)
(tuned on 2015–2019, scored on 2021–2026). The older blend's backtest is
[reports/BACKTEST.md](reports/BACKTEST.md). In short, replaying 2024 and
2025 week by week (with Elo and our own margin rating standing in for SP+/FPI,
which have no weekly history):
- the blend picked winners about 69–73% of the time, about as often as Vegas;
- its average miss on the margin was about 1 point worse than Vegas;
- it beat computer ratings alone on games between conferences;
- adding rating uncertainty to the simulation made its playoff odds better
  calibrated at every point checked.

## Run it yourself

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export CFBD_API_KEY=your-key          # free key: https://collegefootballdata.com/key
.venv/bin/python -m src.pipeline      # fetch -> normalize -> rate -> simulate -> site/data.json
python3 -m http.server 8765 --directory site   # then open http://localhost:8765
```

Individual steps:

| Command | What it does |
|---|---|
| `python -m src.fetch` | Download and cache raw data. Finished weeks are never re-downloaded. |
| `python -m src.normalize` | One clean file per week, keyed by team ID |
| `python -m src.rating` | Print the blended ranking |
| `python -m src.sim --seed 42` | Playoff odds, leverage, top matchups |
| `python -m src.backtest` | Re-run the 2024/2025 backtest |
| `python -m pytest -q` | Run the tests |

Every tunable number lives in [config.yaml](config.yaml), with a note on where
it came from.

## Project layout

```
config.yaml            all constants (weights, home field, sigma, committee, playoff rules)
config/team_aliases.yaml   extra team-name spellings for matching
src/fetch.py           API download + cache       data/raw/<season>/week_<n>/
src/normalize.py       clean per-week files       data/processed/<season>/week_<n>.json
src/teams.py           one team ID across all sources
src/espn.py            SP+, FPI and polls straight from ESPN (optional, falls back to CFBD)
src/rating.py          the blend
src/sim.py             game odds + season simulation
src/backtest.py        historical accuracy and tuning
src/site.py            builds site/data.json
src/pipeline.py        runs all of the above (what the weekly job runs)
src/notify.py          phone push notification when the numbers change
site/                  the static page (HTML/CSS/JS, no framework)
.github/workflows/update.yml   Sun/Mon/Wed job: pipeline -> commit -> deploy to Pages
site/sim.js            browser copy of the simulator (the What-if tab)
```

## Automation setup (one time)

1. Add the API key as a repository secret named `CFBD_API_KEY` (Settings → Secrets
   and variables → Actions). It's never stored in the code.
2. Set GitHub Pages to deploy from GitHub Actions (Settings → Pages → Source).
3. The workflow then runs Sunday afternoon plus Monday and Wednesday mornings, and also on demand from
   the Actions tab ("Run workflow").

### Phone notifications

The workflow sends a push notification through [ntfy](https://ntfy.sh) only
when something worth knowing changed:
- a new week of results;
- a new AP poll or new CFP rankings;
- an input that had been out of date catching up (for example SP+ arriving late);
- the playoff field being set;
- a real move in the rankings: a top-25 team moving two or more places, or any
  team's playoff odds moving five points or more.

Smaller day-to-day drift updates the site without a notification. The message
has the reason, the top playoff odds, the biggest movers, the game of the
week, and anything still out of date. Tapping it opens the site.

1. Install the free ntfy app (iOS or Android).
2. Subscribe to the topic stored in the `NTFY_TOPIC` repository secret.
   The topic name works like a password, so keep it private.
3. Test it with `NTFY_TOPIC=<topic> python -m src.notify --test`.

Data from [CollegeFootballData.com](https://collegefootballdata.com) (games,
schedule, Elo) and ESPN (SP+ by Bill Connelly, FPI, AP poll). Not
affiliated with the College Football Playoff, the AP or ESPN.
