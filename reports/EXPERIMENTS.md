# Trying to beat Vegas

_Generated 2026-12-16 by `python -m src.project_experiments`._

Each idea was tuned on 2015-2019 games only and kept only if it cut the average miss there by at least 0.01 points. Ideas are tried in order, each on top of the ones kept before it. The 2021-2026 column is shown for every idea but was never used to choose anything.

Average miss (points off the final margin), FBS games with a Vegas line:

| Idea | Settings | 2015-19 (tuning) | 2021-26 (test) | Kept? |
|---|---|---:|---:|---|
| **Starting point (Dec 2026 model)** |  | 12.856 | 12.626 | yes |
| **Softer blowout cap** — Count margins beyond the cap partly instead of not at all. | cap=50, tail=0.0 | 12.848 | 12.648 | no |
| **Recent games count more** — Each game's weight halves every N weeks. | decay=None | 12.856 | 12.626 | no |
| **Post-game win probability** — Add CFBD's box-score win probability as a third look at each game. | wp_weight=0.25 | 12.847 | 12.617 | no |
| **Passing vs rushing efficiency** — Weight passing efficiency more (passing is more stable year to year). | pass_share=0.5 | 12.848 | 12.633 | no |
| **Games vs FCS count less** — Blowouts of FCS teams say little. | fcs_weight=0.5 | 12.838 | 12.620 | yes |
| **Retune the basics** — Re-check preseason strength, efficiency weight and home field with the above in. | prior_games=4, eff_weight=0.5, hfa=2.0 | 12.823 | 12.578 | yes |

## Mixing in Elo, home field and rest

A learned mix of our model's margin with CFBD's pre-game Elo, home field and the difference in days of rest, fit on 2015-2019 games (by least absolute error) and applied unchanged to 2021-2026:

| Input | Weight |
|---|---:|
| our model (points) | 0.825 |
| Elo difference / 25 | 0.195 |
| home field (points) | 0.728 |
| days of rest, home minus away | 0.151 |

Vegas's view of past games: best weight on 2015-2019 was {'market_weight': 0.0} (miss 12.823).

## 2021-2026, by part of the season

Average miss in points (lower is better):

| | wk 1-2 | wk 3-5 | wk 6-9 | wk 10+ | bowls | all |
|---|---:|---:|---:|---:|---:|---:|
| Old model | 12.92 | 12.63 | 12.56 | 12.46 | 13.30 | 12.62 |
| New model | 12.95 | 12.56 | 12.51 | 12.40 | 13.20 | 12.57 |
| New model + Elo mix | 12.91 | 12.47 | 12.41 | 12.36 | 13.17 | 12.50 |
| With Vegas's past lines | 12.91 | 12.47 | 12.41 | 12.36 | 13.17 | 12.50 |
| Vegas opening line | 11.96 | 11.96 | 12.09 | 12.35 | 12.62 | 12.16 |
| Vegas closing line | 11.91 | 11.88 | 11.99 | 12.17 | 11.90 | 12.02 |


How often the predicted winner won:

| | wk 1-2 | wk 3-5 | wk 6-9 | wk 10+ | bowls | all |
|---|---:|---:|---:|---:|---:|---:|
| Old model | 76.9% | 75.3% | 69.7% | 70.4% | 57.0% | 71.5% |
| New model | 77.6% | 75.2% | 70.4% | 71.5% | 57.9% | 72.1% |
| New model + Elo mix | 77.1% | 74.6% | 70.0% | 71.4% | 59.3% | 71.8% |
| With Vegas's past lines | 77.1% | 74.6% | 70.0% | 71.4% | 59.3% | 71.8% |
| Vegas opening line | 77.2% | 76.0% | 71.5% | 71.7% | 60.5% | 72.7% |
| Vegas closing line | 76.9% | 76.1% | 71.8% | 71.6% | 65.4% | 73.0% |


## On the live site

The site's rating also blends in ESPN's SP+ and FPI, which have no week-by-week history before 2026, so it was checked on 2026 alone (each game predicted with the ratings from the week before, 724 FBS games with a line and Elo). There the Elo mix added nothing (SP+ and FPI already carry what Elo adds) and days of rest about 0.01 points, so neither is used on the site. The model's share of the blend (half through week 3, 30% from week 5) was rechecked and is still the best. With the new settings the live rating missed by 11.79 points per game in 2026 against Vegas's 11.47.
