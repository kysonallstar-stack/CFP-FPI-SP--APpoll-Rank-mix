# Projection model: how well it works

Generated 2026-12-15 by `python -m src.project_backtest`, from the
CFBD history in `data/history/` (2014–2026). The model is in `src/project.py`.

## What it is

One number per team, its **rating**: points better than an average FBS team on a
neutral field. Rating A − rating B + home field = predicted margin.

- **Preseason projection.** A formula fit on past seasons: last season's rating,
  returning production, roster talent, recruiting, transfers and coaching changes.
  It's then stretched by ×1.4: last season's rating is itself a noisy
  measurement, and fitting on noisy inputs pulls every projection toward average
  (high-end teams too low, low-end teams too high). The stretch undoes that.
- **During the season**, every game gives two looks at how good each team is: the
  final margin and the play-by-play efficiency (points added per play, garbage time
  removed). Each is adjusted for the opponent. The preseason projection counts as
  **6 games' worth** of evidence, so after *n* games a team's rating
  is about 6/(6 + 1.5*n*) preseason (each game counts once
  for the margin and 0.5 more for efficiency): 50%
  after 4 games, 25% after 12.

## How it was tested

Everything is out of sample. The preseason formula for each season is fit on the
*other* seasons. Each week's predictions use only games already played. The model's
four settings (stretch, preseason weight, efficiency weight, home field) were
tuned on 2015–2019 and then scored on **2021–2026**, which the tuning never saw.
2020 (COVID) is left out. 4,719 FBS-vs-FBS games with a Vegas line were scored.

## Preseason: who's good before anyone plays

Compared against each season's final results-only rating (2015–2025):

| Preseason inputs | Rating error (pts) | Rank correlation | Final top 25 found |
|---|---:|---:|---:|
| Everyone average | 11.82 | 0.01 | 4.3 |
| Last season only | 8.25 | 0.70 | 14.2 |
| Last two seasons | 8.18 | 0.71 | 14.6 |
| + returning production | 8.02 | 0.73 | 14.3 |
| + talent, recruiting, transfers, coach (full) | 7.53 | 0.77 | 15.6 |

The full preseason formula (fit on 2015–2025, used for 2026):

| Input | Weight |
|---|---:|
| Last season's rating | +0.43 |
| Rating two seasons ago | +0.04 |
| Last season's rating × returning production | +0.12 |
| Returning production (share of last year's production back) | +6.57 |
| Returning passing production | +0.00 |
| Roster talent (247 composite, z) | +0.55 |
| Recruiting, last 3 classes (z) | +3.80 |
| Transfer portal, net in minus out (z) | +0.67 |
| New head coach | -1.51 |

The preseason AP poll was also tried as an input. Once the inputs above are in, it
adds nothing.

## Game predictions, 2021–2026

Average miss on the final margin, in points (lower is better):

| | wk 1-2 | wk 3-5 | wk 6-9 | wk 10+ | bowls | all |
|---|---:|---:|---:|---:|---:|---:|
| Projection model | 12.92 | 12.62 | 12.56 | 12.48 | 13.30 | 12.62 |
| Same, scores only (no efficiency) | 12.97 | 12.70 | 12.60 | 12.62 | 13.41 | 12.71 |
| Same, last season as the only preseason input | 13.80 | 13.01 | 12.78 | 12.51 | 13.24 | 12.88 |
| Results only (no preseason at all) | 18.01 | 14.30 | 13.18 | 12.52 | 13.13 | 13.77 |
| Preseason only (never updates) | 13.29 | 13.53 | 13.79 | 14.73 | 16.07 | 14.11 |
| Vegas closing line | 11.91 | 11.88 | 11.98 | 12.20 | 11.90 | 12.03 |

Picking the winner (% right):

| | wk 1-2 | wk 3-5 | wk 6-9 | wk 10+ | bowls | all |
|---|---:|---:|---:|---:|---:|---:|
| Projection model | 76.0 | 75.6 | 70.0 | 70.7 | 57.5 | 71.6 |
| Same, scores only (no efficiency) | 76.4 | 74.5 | 69.4 | 69.9 | 57.5 | 70.9 |
| Same, last season as the only preseason input | 74.0 | 73.7 | 69.1 | 70.5 | 56.5 | 70.6 |
| Results only (no preseason at all) | 69.1 | 70.2 | 68.1 | 71.8 | 56.5 | 69.4 |
| Preseason only (never updates) | 75.7 | 70.1 | 65.7 | 64.1 | 48.6 | 66.5 |
| Vegas closing line | 76.9 | 76.1 | 71.8 | 71.7 | 65.4 | 73.0 |

By season:

| Season | Games | Model miss | Vegas miss | Model picks | Vegas picks |
|---|---:|---:|---:|---:|---:|
| 2021 | 770 | 13.34 | 12.54 | 70.1% | 73.0% |
| 2022 | 776 | 12.44 | 12.02 | 70.2% | 72.6% |
| 2023 | 792 | 12.62 | 12.12 | 73.5% | 73.3% |
| 2024 | 798 | 12.60 | 12.07 | 71.4% | 70.8% |
| 2025 | 808 | 12.37 | 11.81 | 71.9% | 73.6% |
| 2026 | 775 | 12.38 | 11.60 | 72.3% | 74.7% |

The leftover spread of results around the model's predictions is 15.9 points
(its average bias -0.52). That spread is what the win probabilities use.

## Tuning (2015–2019)

Best settings by average miss:

| stretch | prior_games | eff_weight | hfa | Miss |
|---|---|---|---|---:|
| 1.4 | 6 | 0.5 | 2.0 | 12.853 |
| 1.4 | 6 | 0.5 | 2.5 | 12.854 |
| 1.4 | 4 | 0.5 | 2.0 | 12.866 |
| 1.4 | 6 | 0.5 | 3.0 | 12.870 |
| 1.4 | 4 | 0.5 | 2.5 | 12.871 |
| 1.2 | 6 | 0.5 | 2.5 | 12.878 |
| 1.4 | 8 | 0.5 | 2.5 | 12.878 |
| 1.4 | 8 | 1.0 | 2.0 | 12.880 |
