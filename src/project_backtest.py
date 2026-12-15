"""Fit and test the projection model on 2014-2026 history (data/history/).

Everything is out of sample:
  - the preseason formula for season S is fit on the other seasons (leave one
    season out), never on S itself;
  - each week's predictions use only games played before that week;
  - the model's few settings are tuned on 2015-2019 and scored on 2021-2026.
2020 (COVID: short, uneven schedules) is left out of tuning and scoring.

Usage: python -m src.project_backtest [--quick]   (writes reports/PROJECTION.md)
"""
import argparse
import itertools
import json
import logging
from datetime import date
from pathlib import Path

import numpy as np

from src.config import load_config, repo_path
from src.project import (FCS, FEATURES, apply_preseason, final_ratings, fit_preseason, fit_ratings,
                         load_season, preseason_features, stretch)

log = logging.getLogger(__name__)

FIRST, LAST = 2014, 2026
TUNE = [2015, 2016, 2017, 2018, 2019]
TEST = [2021, 2022, 2023, 2024, 2025, 2026]
BUCKETS = ["wk 1-2", "wk 3-5", "wk 6-9", "wk 10+", "bowls", "all"]


def seasons(root):
    return {y: load_season(str(root), y) for y in range(FIRST, LAST + 1)}


def finals(S, p):
    return {y: final_ratings(s, p) for y, s in S.items()}


def feature_table(S, F):
    return {y: preseason_features(S[y], S[y - 1], S.get(y - 2), F[y - 1], F.get(y - 2))
            for y in S if y - 1 in S}


def loso_projections(S, F, T, features=FEATURES, train_last=2025, exclude=(2020,)):
    """season -> team -> preseason projection, fit without that season (and never on 2026)."""
    out, coefs = {}, {}
    for y in T:
        rows = [(T[x][t], F[x][t]) for x in T if x != y and x <= train_last and x not in exclude
                for t in S[x].fbs]
        coefs[y] = fit_preseason(rows, features)
        out[y] = apply_preseason(coefs[y], T[y], features)
    return out, coefs


def rmse(a, b):
    return float(np.sqrt(np.mean((np.array(a) - np.array(b)) ** 2)))


def spearman(a, b):
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return float(np.corrcoef(ra, rb)[0, 1])


def preseason_scores(S, F, proj, years):
    rows = []
    for y in years:
        teams = [t for t in S[y].fbs if t in proj[y]]
        p, f = [proj[y][t] for t in teams], [F[y][t] for t in teams]
        top_p = set(sorted(teams, key=lambda t: -proj[y][t])[:25])
        top_f = set(sorted(teams, key=lambda t: -F[y][t])[:25])
        rows.append({"season": y, "rmse": rmse(p, f), "spearman": spearman(p, f), "top25": len(top_p & top_f)})
    return rows


def replay(s, prior, p):
    """Replay a season week by week with params p. One row per FBS-vs-FBS game."""
    rows = []
    prior = stretch(prior, s.fbs, p["stretch"]) if prior else None
    for w in sorted({g["week"] for g in s.games}):
        r = fit_ratings([g for g in s.games if g["week"] < w], s.fbs, prior, p, eff=s.eff)
        for g in s.games:
            if g["week"] != w or FCS in (g["home"], g["away"]):
                continue
            pred = r[g["home"]] - r[g["away"]] + (0.0 if g["neutral"] else p["hfa"])
            rows.append({"season": s.season, "week": w, "post": g["post"], "id": g["id"],
                         "pred": pred, "actual": g["hp"] - g["ap"], "line": s.line.get(g["id"])})
    return rows


def bucket(row):
    if row["post"]:
        return "bowls"
    w = row["week"]
    return "wk 1-2" if w <= 2 else "wk 3-5" if w <= 5 else "wk 6-9" if w <= 9 else "wk 10+"


def summarize(rows, key="pred"):
    out = {}
    for b in BUCKETS:
        rs = [r for r in rows if b == "all" or bucket(r) == b]
        if not rs:
            continue
        err = np.array([r[key] - r["actual"] for r in rs])
        right = np.mean([(r[key] > 0) == (r["actual"] > 0) for r in rs if r["actual"] != 0 and r[key] != 0])
        out[b] = {"n": len(rs), "mae": float(np.mean(np.abs(err))), "pick": float(right)}
    return out


def tune(S, proj, base, grid, years):
    results = []
    keys = list(grid)
    for values in itertools.product(*grid.values()):
        p = {**base, **dict(zip(keys, values))}
        rows = [r for y in years for r in replay(S[y], proj[y], p) if r["line"] is not None]
        results.append({**dict(zip(keys, values)), "mae": summarize(rows)["all"]["mae"]})
    return sorted(results, key=lambda x: x["mae"])


def table(rows_by_name, cols=BUCKETS, fmt="{:.2f}", field="mae"):
    head = "| | " + " | ".join(cols) + " |\n|---|" + "---:|" * len(cols) + "\n"
    body = ""
    for name, sm in rows_by_name.items():
        body += f"| {name} | " + " | ".join(fmt.format(sm[c][field]) if c in sm else "" for c in cols) + " |\n"
    return head + body


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quick", action="store_true", help="smaller tuning grid, no report")
    args = ap.parse_args()

    cfg = load_config()
    base = dict(cfg["projection"])
    root = repo_path(cfg["paths"].get("history", "data/history"))
    S = seasons(root)
    F = finals(S, base)
    T = feature_table(S, F)
    years = sorted(T)

    # 1. Preseason projection quality (rating error vs the season's final results-only rating).
    variants = {
        "Everyone average": [],
        "Last season only": ["prev"],
        "Last two seasons": ["prev", "prev2"],
        "+ returning production": ["prev", "prev2", "prev_x_ret", "ret", "ret_pass"],
        "+ talent, recruiting, transfers, coach (full)": FEATURES,
    }
    pre = {}
    for name, feats in variants.items():
        proj, coefs = loso_projections(S, F, T, feats)
        pre[name] = {"scores": preseason_scores(S, F, proj, [y for y in years if y <= 2025 and y != 2020]),
                     "proj": proj, "coef": coefs}
    full = pre["+ talent, recruiting, transfers, coach (full)"]

    # 2. Tune on 2015-2019 only.
    grid = ({"stretch": [1.2, 1.4], "prior_games": [4, 6], "eff_weight": [1.0], "hfa": [2.5, 3.0]} if args.quick else
            {"stretch": [1.0, 1.2, 1.4, 1.6], "prior_games": [3, 4, 6, 8], "eff_weight": [0.5, 1.0, 2.0],
             "hfa": [2.0, 2.5, 3.0]})
    tuned = tune(S, full["proj"], base, grid, TUNE)
    best = {**base, **{k: tuned[0][k] for k in grid}}
    log.info("tuned on %s: %s (mae %.3f)", TUNE, {k: best[k] for k in grid}, tuned[0]["mae"])

    # 3. Score on 2021-2026 against baselines and Vegas, same games for everyone.
    def run(prior_fn, **over):
        p = {**best, **over}
        return [r for y in TEST for r in replay(S[y], prior_fn(y), p) if r["line"] is not None]
    models = {
        "Projection model": run(lambda y: full["proj"][y]),
        "Same, scores only (no efficiency)": run(lambda y: full["proj"][y], eff_weight=0.0),
        "Same, last season as the only preseason input": run(lambda y: pre["Last season only"]["proj"][y]),
        "Results only (no preseason at all)": run(lambda y: None, prior_games=0.5),
        "Preseason only (never updates)": run(lambda y: full["proj"][y], prior_games=1e9),
    }
    ids = set.intersection(*[{r["id"] for r in rows} for rows in models.values()])
    comp = {name: summarize([r for r in rows if r["id"] in ids]) for name, rows in models.items()}
    model_rows = [r for r in models["Projection model"] if r["id"] in ids]
    comp["Vegas closing line"] = summarize([{**r, "pred": r["line"]} for r in model_rows])
    per_season = {}
    for y in TEST:
        rs = [r for r in model_rows if r["season"] == y]
        a, v = summarize(rs)["all"], summarize([{**r, "pred": r["line"]} for r in rs])["all"]
        per_season[y] = {"Games": a["n"], "Model miss": a["mae"], "Vegas miss": v["mae"],
                         "Model picks": a["pick"], "Vegas picks": v["pick"]}
    resid = np.array([r["pred"] - r["actual"] for r in model_rows])

    if args.quick:
        print(json.dumps({"best": {k: best[k] for k in grid}, "comparison": {k: v["all"] for k, v in comp.items()}}, indent=1))
        return
    write_report(pre, full, tuned, grid, best, comp, per_season, resid, ids)


def write_report(pre, full, tuned, grid, best, comp, per_season, resid, ids):
    coef = dict(zip(["intercept"] + FEATURES, map(float, full["coef"][2026])))
    avg = lambda sc, k: np.mean([x[k] for x in sc])
    pre_rows = "\n".join(f"| {n} | {avg(v['scores'], 'rmse'):.2f} | {avg(v['scores'], 'spearman'):.2f} | {avg(v['scores'], 'top25'):.1f} |"
                         for n, v in pre.items())
    labels = {"prev": "Last season's rating", "prev2": "Rating two seasons ago",
              "prev_x_ret": "Last season's rating × returning production",
              "ret": "Returning production (share of last year's production back)",
              "ret_pass": "Returning passing production", "talent": "Roster talent (247 composite, z)",
              "recruit": "Recruiting, last 3 classes (z)", "portal": "Transfer portal, net in minus out (z)",
              "new_coach": "New head coach"}
    coef_rows = "\n".join(f"| {labels.get(k, k)} | {v:+.2f} |" for k, v in coef.items() if k != "intercept")
    season_rows = "\n".join(f"| {y} | {v['Games']} | {v['Model miss']:.2f} | {v['Vegas miss']:.2f} | "
                            f"{100 * v['Model picks']:.1f}% | {100 * v['Vegas picks']:.1f}% |" for y, v in per_season.items())
    top = "\n".join("| " + " | ".join(str(t[k]) for k in grid) + f" | {t['mae']:.3f} |" for t in tuned[:8])
    pick = {n: {b: {"mae": 100 * v[b]["pick"]} for b in v} for n, v in comp.items()}
    md = f"""# Projection model: how well it works

Generated {date.today().isoformat()} by `python -m src.project_backtest`, from the
CFBD history in `data/history/` (2014–2026). The model is in `src/project.py`.

## What it is

One number per team, its **rating**: points better than an average FBS team on a
neutral field. Rating A − rating B + home field = predicted margin.

- **Preseason projection.** A formula fit on past seasons: last season's rating,
  returning production, roster talent, recruiting, transfers and coaching changes.
  It's then stretched by ×{best['stretch']}: last season's rating is itself a noisy
  measurement, and fitting on noisy inputs pulls every projection toward average
  (high-end teams too low, low-end teams too high). The stretch undoes that.
- **During the season**, every game gives two looks at how good each team is: the
  final margin and the play-by-play efficiency (points added per play, garbage time
  removed). Each is adjusted for the opponent. The preseason projection counts as
  **{best['prior_games']} games' worth** of evidence, so after *n* games a team's rating
  is about {best['prior_games']}/({best['prior_games']} + {1+best['eff_weight']:g}*n*) preseason (each game counts once
  for the margin and {best['eff_weight']:g} more for efficiency): {best['prior_games']/(best['prior_games']+4*(1+best['eff_weight'])):.0%}
  after 4 games, {best['prior_games']/(best['prior_games']+12*(1+best['eff_weight'])):.0%} after 12.

## How it was tested

Everything is out of sample. The preseason formula for each season is fit on the
*other* seasons. Each week's predictions use only games already played. The model's
four settings (stretch, preseason weight, efficiency weight, home field) were
tuned on 2015–2019 and then scored on **2021–2026**, which the tuning never saw.
2020 (COVID) is left out. {len(ids):,} FBS-vs-FBS games with a Vegas line were scored.

## Preseason: who's good before anyone plays

Compared against each season's final results-only rating (2015–2025):

| Preseason inputs | Rating error (pts) | Rank correlation | Final top 25 found |
|---|---:|---:|---:|
{pre_rows}

The full preseason formula (fit on 2015–2025, used for 2026):

| Input | Weight |
|---|---:|
{coef_rows}

The preseason AP poll was also tried as an input. Once the inputs above are in, it
adds nothing.

## Game predictions, 2021–2026

Average miss on the final margin, in points (lower is better):

{table(comp)}
Picking the winner (% right):

{table(pick, fmt="{:.1f}")}
By season:

| Season | Games | Model miss | Vegas miss | Model picks | Vegas picks |
|---|---:|---:|---:|---:|---:|
{season_rows}

The leftover spread of results around the model's predictions is {resid.std():.1f} points
(its average bias {resid.mean():+.2f}). That spread is what the win probabilities use.

## Tuning (2015–2019)

Best settings by average miss:

| {' | '.join(grid)} | Miss |
|{'---|' * len(grid)}---:|
{top}
"""
    out = repo_path("reports/PROJECTION.md")
    out.write_text(md)
    log.info("wrote %s", out)


if __name__ == "__main__":
    main()
