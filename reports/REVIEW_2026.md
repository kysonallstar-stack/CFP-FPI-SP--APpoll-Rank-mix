# 2026 regular-season review

Written 2026-12-12, after Selection Day. Every number below uses only what the
site knew at the time: the ratings saved each week (`ratings_week_N`,
`sim_week_N`) scored against the following week's results. The scoring script
is a one-off and isn't part of the pipeline.

**Sample:** 559 FBS-vs-FBS games in weeks 5–14 (predicted from week 4–13
ratings). Weeks 1–3 have no saved predictions. There are no 2026 Vegas lines in
the repo, so this season can't be compared with the betting market.

## The short version

1. **The site is showing the wrong 12 seed right now.** It lists Air Force (9-3,
   not a champion, our #61). The real 12 seed is **Boise State**, which plays at
   Texas. No Group of 6 team made the committee's final Top 25, and the
   Selection Day code breaks ties among unranked teams by list order, which is
   alphabetical. Air Force comes first. The other 11 seeds are correct.
2. **ESPN's SP+ was silently dropped for 27 straight runs (weeks 6–14).** Two
   abbreviations in Bill Connelly's table ("J'ville St.", then "N. Mex. St.")
   weren't recognized. The reader rejects the whole table if one name fails,
   so the pipeline fell back to CollegeFootballData's copy. That copy was a week
   old in weeks 9 and 12. Every run still reported success, and no notification
   went out.
3. **Game predictions were fine and the formula barely mattered.** The blend
   picked 69% of winners with an average miss of 12.0 points. Every variant
   (no poll, different poll weights, no Elo, SP+/FPI only) landed within noise
   of it. The AP poll added nothing measurable. Elo and our margin rating cost
   about 0.1 points, borderline significant, and didn't help even in the weeks
   SP+ was stale.
4. **The committee model penalizes losses too much.** With the real
   2026 inputs, the loss penalty that best fits the committee's weekly rankings
   is 2.5–4 points, not 8.5. The 8.5 was fitted on the Elo + margin-rating
   stand-in, and was never the best value in any 2026 week.
5. **Playoff odds were no better than the polls until late.** In weeks 4–9, the
   12 teams with the best odds held 7–8 of the eventual field. The AP or CFP
   Top 12 held about the same (7–8). The two were even in weeks 10–11, and by
   week 13 the committee's own Top 12 (11 of 12) beat ours (10 of 12).

## 1. Things that broke

### Selection Day bracket (live on the site now)

`sim.final_field()` scores every unranked team as `-(100 + list position)`.
When the Group of 6 auto-bid has to go to an unranked team, the tie is broken
alphabetically. ESPN's schedule shows the actual first round: BYU–Indiana,
Tennessee–Iowa, Texas–Boise State, Miami–Texas Tech.

Fix: break ties among unranked teams by our selection score (rating minus loss
penalty), never by list order. Better still, read the real bracket from ESPN's
postseason schedule (the "College Football Playoff First Round Game" entries)
once it's announced, and use the computed field only before that. Add a test
with no Group of 6 team in the Top 25.

### SP+ from ESPN

| Weeks | SP+ came from | Why |
|---|---|---|
| 5 | ESPN | worked |
| 6–7 | CollegeFootballData | "J'ville St." unknown |
| 8–14 | CollegeFootballData | "N. Mex. St." unknown |

Fixes:
- Add both names to `config/team_aliases.yaml`.
- Accept the table if only one or two rows fail to match (fill those teams from
  CollegeFootballData), instead of discarding 138 good rows over one bad one.
- Send a notification whenever any input falls back. The notifier only looks at
  `data.json`, which doesn't record where each input came from.

### Smaller

- GitHub started the scheduled runs 5–14 hours late (the Sunday 1:17 p.m. run
  went out at 6:52 p.m.; the Wednesday 10:17 a.m. run near midnight). It didn't
  break anything this year, but the "about an hour after the AP poll" promise
  doesn't hold.

## 2. Game predictions

Same 559 games for every row. Pick % = winners picked; MAE = average miss on
the margin; log loss scores the win probabilities (lower is better).

| Ratings used | Pick % | MAE | Log loss | Slope* |
|---|---|---|---|---|
| **Blend, as shipped** | 69.1 | 12.05 | 0.580 | 0.91 |
| Computers only (no poll) | 69.1 | 12.07 | 0.581 | 0.91 |
| SP+ + FPI + AP (no Elo, no margin rating) | 69.8 | 11.95 | 0.576 | 0.96 |
| SP+ + FPI only | 70.5 | 11.98 | 0.577 | 0.97 |
| FPI only | 71.0 | 11.83 | 0.572 | 1.05 |
| SP+ only (mostly CollegeFootballData's copy) | 68.9 | 12.29 | 0.589 | 0.87 |
| Elo only | 70.3 | 12.54 | 0.592 | 0.78 |
| Margin rating only | 68.9 | 12.95 | 0.624 | 0.72 |
| Poll weight 0.15 all season | 69.1 | 12.06 | 0.581 | 0.91 |
| Poll weight 0.40 all season | 69.2 | 12.04 | 0.581 | 0.91 |

\*1.0 means predicted margins were the right size.

How sure can we be? Paired against the shipped blend, on the same games
(± is the 95% range):

| Change | MAE | Log loss |
|---|---|---|
| Drop the poll | +0.02 ± 0.08 | +0.001 ± 0.004 |
| Drop Elo and the margin rating | −0.10 ± 0.09 | −0.004 ± 0.004 |
| FPI alone | −0.22 ± 0.21 | −0.008 ± 0.010 |

What this says:
- **The poll's weight doesn't matter for games.** 0.15, 0.25→0.40 and 0.40 give
  identical results. Between conferences the poll helped a little, as the
  backtest found (MAE 9.7 vs 10.0), but that's only 30 games.
- **Elo and the margin rating were a small drag**, including in the two weeks
  when SP+ was a week old (weeks 10 and 13: 13.48 vs 13.45 and 11.65 vs 11.69).
  FPI never went stale, so there was always one fresh rating.
- **FPI beat SP+.** That's partly unfair to SP+: after week 5 we were reading
  CollegeFootballData's slower copy. Fix the ESPN reader before deciding
  anything about SP+'s weight.
- **Margin scale 0.9 is about right.** 0.8 is marginally better (12.01 vs 12.05),
  well within noise. The leftover spread of results around predictions was 15.4
  points, a little under the 16 we use.

### Are the win probabilities honest?

| Favorite's predicted chance | Games | Predicted | Favorite actually won |
|---|---|---|---|
| 50–60% | 140 | 55% | 49% |
| 60–70% | 144 | 65% | 73% |
| 70–80% | 131 | 75% | 68% |
| 80–90% | 99 | 85% | 85% |
| 90–100% | 45 | 94% | 87% |

Mostly honest. The heaviest favorites were a bit overconfident (6 upsets in 45
games we called 90%+, e.g. San Diego State at Boise State, Buffalo at Toledo,
Rutgers at Penn State).

## 3. Playoff odds

Each week's odds scored against the real field (with Boise State).

| As of week | Top 12 by odds in field | Same from AP/CFP Top 12 | Odds total on the real 12 | Log loss |
|---|---|---|---|---|
| 4 | 7 | 7 (AP) | 6.2 | 0.127 |
| 5 | 8 | 8 (AP) | 6.5 | 0.129 |
| 6 | 8 | 8 (AP) | 6.9 | 0.112 |
| 7 | 7 | 8 (AP) | 6.8 | 0.112 |
| 8 | 7 | 7 (AP) | 6.5 | 0.132 |
| 9 | 8 | 7 (CFP) | 6.9 | 0.110 |
| 10 | 9 | 9 (CFP) | 7.6 | 0.095 |
| 11 | 10 | 10 (CFP) | 8.8 | 0.077 |
| 12 | 10 | 9 (CFP) | 9.0 | 0.070 |
| 13 | 10 | 11 (CFP) | 9.3 | 0.060 |

The teams the odds missed longest:
- **Wake Forest** (ACC champion, CFP #4): 6% in week 4, under 50% until week 10.
  It rose 20.6 rating points after week 4, the most of any team. No rating saw
  it coming.
- **Iowa** (CFP #11): 5–36% until week 12.
- **Tennessee** (CFP #6): around 20% until week 10.
- **Alabama** (CFP #13, left out): 89–96% from week 10 on.
- **Liberty vs. Boise State for the Group of 6 bid**: Liberty was the favorite
  in most weeks (59% in week 13), then lost the Conference USA title game.

The rating-uncertainty setting (how far ratings still move before season's end)
was larger than what happened in 2026 at every week (e.g. week 10: 3.0 actual
vs 3.6 assumed). It was measured on the noisier Elo + margin-rating stand-in. One season
isn't enough to change it, but the direction is "slightly too cautious".

## 4. The committee model

The model's committee score is our rating minus 8.5 points per loss, plus 0.5
for a conference title. Fitted to each 2026 CFP ranking using computer
ratings only:

| CFP ranking (week) | Best loss penalty | Rank error at best | Rank error at 8.5 |
|---|---|---|---|
| 9 | 2.5 | 107 | 138 |
| 10 | 2.5 | 129 | 142 |
| 11 | 2.5 | 125 | 154 |
| 12 | 3.0 | 111 | 139 |
| 13 | 4.0 | 105 | 115 |
| 14 (final) | 4.0 | 100 | 107 |

Predicting *next* week's ranking from this week's information, penalties of 4–6
did best in most weeks; 8.5 was never best. A no-model guess ("last week's CFP
Top 12 stays in") was about as good as ours at naming the Top 12 (10, 11, 11, 9,
12 vs ours 10, 12, 11, 11, 11).

Where the final ranking differed most from our week-13 projection: Texas
(CFP 5, ours 10: kept high after losing the SEC title game), Alabama (13 vs 8),
Oklahoma (14 vs 22), Wake Forest (4 vs 7), Indiana (9 vs 12).

## 5. The goal of the site

Right now the site tries to do three things with one number:
1. **Rank teams** (a "fair" blend of computers and voters);
2. **Predict games** (rating differences as point spreads);
3. **Predict the playoff** (odds, brackets, what-if).

This season shows these goals pull apart. The poll share in the main rating
doesn't help predict games. Predicting the playoff depends mostly on modeling
the committee, which is a separate formula anyway. And "fair ranking" has no
yardstick, so there's no way to tell if a change made it better.

**Proposed goal:** *Explain the playoff race each week: who's likely in, which
games decide it, and where the committee and the numbers disagree.*

Under that goal, each part of the formula has one job and one test:

| Part | Its job | Scored by | Must beat |
|---|---|---|---|
| Power rating | predict games | log loss and MAE on next week's games | SP+ + FPI averaged, no extras |
| Committee model | predict the committee | rank error on next week's CFP ranking | last week's CFP ranking |
| Season sim | predict the field | log loss vs the actual field | AP/CFP Top 12 |
| Ranking page | show the race | (not a prediction; no score) | — |

If the AP poll stays in the main rating, it would be for display reasons. The
numbers give it no predictive role.

## 6. Suggested changes for 2027 (not made yet)

Now, before the first round on Dec 19:
1. Fix the Selection Day tie bug and correct the 12 seed.

Before next August:
2. Fix the SP+ reader (aliases, tolerate a stray row, notify on any fallback).
3. Re-run this review each season automatically: a `--season-review` step that
   writes this scorecard, so every formula change is tested against the
   baselines in section 5.
4. Loss penalty: refit on 2026 with the real inputs (likely 4–5).
5. Elo and the margin rating: drop them or cut them to about 0.25 each. Their
   reason to exist was stale SP+/FPI, and the real fix for that is item 2.
6. Decide the AP poll's role once the goal is settled: keep it as a displayed
   column and a pre-November stand-in for the committee, or keep it in the main
   rating for display reasons.
7. Save the Vegas closing line for every game during the season, so next year's
   review has a market benchmark.

## Caveats

- One season, 559 games. Most differences between formulas are within noise.
- SP+ after week 5 is CollegeFootballData's copy, so "SP+ only" is understated.
- The FPI snapshot for a week is re-taken until the next week finishes, so a few
  Tuesday/Wednesday games may have been played before the saved FPI. That would
  flatter FPI slightly.
- 2026 is the first season with real SP+/FPI history. Last year's backtest used a stand-in.
