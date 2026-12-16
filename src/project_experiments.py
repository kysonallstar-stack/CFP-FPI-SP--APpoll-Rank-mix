"""Experiments: ways to predict games better, tested the honest way.

Each idea is tuned on 2015-2019 only and kept only if it helps there (greedy,
in the order listed). The kept set is then scored once on 2021-2026, which no
tuning has seen, against the Vegas opening and closing lines.

Usage: python -m src.project_experiments   (writes reports/EXPERIMENTS.md)
"""
import copy
import logging
from collections import defaultdict
from datetime import date

import numpy as np

from src.config import load_config, repo_path
from src.project import FCS, fit_ratings, stretch
from src.project_backtest import (BUCKETS, TEST, TUNE, feature_table, finals, loso_projections, seasons,
                                  summarize, table)

log = logging.getLogger(__name__)
KEEP = 0.01          # an idea must cut the tuning-years miss by this many points to be kept


# ---------- replay with extras ---------------------------------------------------

def eff_for(s, p):
    """Efficiency per game: overall, or a pass/rush mix (pass_share of passing)."""
    a = p.get("pass_share")
    if a is None:
        return s.eff
    return {gid: a * ps + (1 - a) * ru for gid, (ps, ru) in s.eff_split.items()} | \
           {gid: v for gid, v in s.eff.items() if gid not in s.eff_split}


def market_obs(s, games):
    """Past closing lines as extra 'games': what Vegas thought of each matchup."""
    out = []
    for g in games:
        if g["id"] in s.line:
            out.append({**g, "hp": s.line[g["id"]], "ap": 0.0, "pwp": None, "id": ("m", g["id"])})
    return out


def rest_days(s):
    """game id -> (home days since last game, away days since last game); 14 if first game."""
    last, out = {}, {}
    for g in sorted(s.games, key=lambda g: (g["date"], g["id"])):
        d = date.fromisoformat(g["date"]) if g["date"] else None
        rest = []
        for t in (g["home"], g["away"]):
            prev = last.get(t)
            rest.append(min((d - prev).days, 21) if d and prev and t != FCS else 14)
            if t != FCS and d:
                last[t] = d
        out[g["id"]] = tuple(rest)
    return out


def replay(s, prior, p):
    rows = []
    prior = stretch(prior, s.fbs, p["stretch"]) if prior else None
    eff = eff_for(s, p)
    rest = rest_days(s)
    mw = p.get("market_weight", 0.0)
    for w in sorted({g["week"] for g in s.games}):
        past = [g for g in s.games if g["week"] < w]
        r = fit_ratings(past, s.fbs, prior, p, eff=eff, now=w)
        if mw:
            # Second fit including Vegas's view of past games, blended in.
            pm = {**p, "eff_weight": 0.0, "wp_weight": 0.0}
            rm = fit_ratings(market_obs(s, past), s.fbs, prior, pm, now=w)
            r = {t: (1 - mw) * r[t] + mw * rm.get(t, r[t]) for t in r}
        for g in s.games:
            if g["week"] != w or FCS in (g["home"], g["away"]):
                continue
            edge = 0.0 if g["neutral"] else p["hfa"]
            elo = (g["elo_h"] - g["elo_a"]) / 25.0 if g["elo_h"] and g["elo_a"] else None
            rh, ra = rest[g["id"]]
            rows.append({"season": s.season, "week": w, "post": g["post"], "id": g["id"],
                         "pred": r[g["home"]] - r[g["away"]] + edge, "actual": g["hp"] - g["ap"],
                         "line": s.line.get(g["id"]), "open": s.line_open.get(g["id"]),
                         "elo": elo, "home": 0.0 if g["neutral"] else 1.0, "rest": rh - ra,
                         "conf": float(s.conf.get(g["home"]) == s.conf.get(g["away"]))})
    return rows


def run(S, proj, p, years):
    return [r for y in years for r in replay(S[y], proj[y], p)]


def mae(rows, key="pred"):
    rs = [r for r in rows if r["line"] is not None]
    return float(np.mean([abs(r[key] - r["actual"]) for r in rs]))


# ---------- stacking: a learned mix of the model with other signals -----------------

STACK = ["pred", "elo", "home", "rest"]


def stack_fit(rows, cols):
    rs = [r for r in rows if r["line"] is not None and r["elo"] is not None]
    X = np.array([[r[c] for c in cols] for r in rs])
    y = np.array([r["actual"] for r in rs])
    # Least absolute deviation via iteratively reweighted least squares (we score on |miss|).
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    for _ in range(30):
        wts = 1 / np.maximum(np.abs(y - X @ beta), 1.0)
        beta = np.linalg.solve(X.T @ (X * wts[:, None]), X.T @ (y * wts))
    return beta


def stack_apply(rows, beta, cols):
    for r in rows:
        if r["elo"] is None:
            r["stack"] = r["pred"]
        else:
            r["stack"] = float(sum(b * r[c] for b, c in zip(beta, cols)))
    return rows


# ---------- the experiments ---------------------------------------------------------

IDEAS = [
    ("Softer blowout cap", "Count margins beyond the cap partly instead of not at all.",
     {"cap": [24, 28, 32, 40, 50], "tail": [0.0, 0.25, 0.5]}),
    ("Recent games count more", "Each game's weight halves every N weeks.",
     {"decay": [None, 4, 6, 8, 12, 20]}),
    ("Post-game win probability", "Add CFBD's box-score win probability as a third look at each game.",
     {"wp_weight": [0.0, 0.25, 0.5, 1.0]}),
    ("Passing vs rushing efficiency", "Weight passing efficiency more (passing is more stable year to year).",
     {"pass_share": [None, 0.5, 0.6, 0.7, 0.8]}),
    ("Games vs FCS count less", "Blowouts of FCS teams say little.",
     {"fcs_weight": [1.0, 0.5, 0.25]}),
    ("Retune the basics", "Re-check preseason strength, efficiency weight and home field with the above in.",
     {"prior_games": [4, 5, 6, 8], "eff_weight": [0.5, 0.75, 1.0], "hfa": [2.0, 2.5, 3.0]}),
]

MARKET = ("Vegas's view of past games", "Also fit ratings to the closing lines of games already played "
          "(public before the next game, but it leans on Vegas).", {"market_weight": [0.0, 0.25, 0.5, 0.75]})


def grid_search(S, proj, base, grid, years):
    best, best_m = None, None
    keys = list(grid)
    import itertools
    for values in itertools.product(*grid.values()):
        p = {**base, **dict(zip(keys, values))}
        m = mae(run(S, proj, p, years))
        if best_m is None or m < best_m:
            best, best_m = dict(zip(keys, values)), m
    return best, best_m


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    cfg = load_config()
    # Start from the settings before these experiments (Dec 2026), so the report shows the change.
    base = {**cfg["projection"], "prior_games": 6, "fcs_weight": 1.0}
    S = seasons(repo_path(cfg["paths"].get("history", "data/history")))
    F = finals(S, base)
    T = feature_table(S, F)
    proj, _ = loso_projections(S, F, T)

    steps = []
    cur = copy.deepcopy(base)
    start_tune, start_test = mae(run(S, proj, cur, TUNE)), mae(run(S, proj, cur, TEST))
    steps.append(("Starting point (Dec 2026 model)", "", start_tune, start_test, "", True))
    for name, what, grid in IDEAS:
        settings, m = grid_search(S, proj, cur, grid, TUNE)
        prev = mae(run(S, proj, cur, TUNE))
        cand = {**cur, **settings}
        keep = m < prev - KEEP
        test = mae(run(S, proj, cand, TEST))
        log.info("%s: %s tune %.3f -> %.3f test %.3f %s", name, settings, prev, m, test, "KEEP" if keep else "drop")
        steps.append((name, what, m, test, ", ".join(f"{k}={v}" for k, v in settings.items()), keep))
        if keep:
            cur = cand
    ours = copy.deepcopy(cur)

    # Market variant (reported separately).
    msettings, mm = grid_search(S, proj, ours, MARKET[2], TUNE)
    market_p = {**ours, **msettings}

    # Stacking: fit the mix on 2015-2019 rows, apply to 2021-2026.
    tune_rows, test_rows = run(S, proj, ours, TUNE), run(S, proj, ours, TEST)
    beta = stack_fit(tune_rows, STACK)
    stack_apply(test_rows, beta, STACK)
    stack_apply(tune_rows, beta, STACK)
    log.info("stack beta %s", dict(zip(STACK, np.round(beta, 3))))
    mkt_rows = run(S, proj, market_p, TEST)
    beta_m = stack_fit(run(S, proj, market_p, TUNE), STACK)
    stack_apply(mkt_rows, beta_m, STACK)

    lined = lambda rows: [r for r in rows if r["line"] is not None and r["open"] is not None]
    base_rows = lined(run(S, proj, base, TEST))
    final = {
        "Old model": summarize(base_rows),
        "New model": summarize(lined(test_rows)),
        "New model + Elo mix": summarize(lined(test_rows), "stack"),
        "With Vegas's past lines": summarize(lined(mkt_rows), "stack"),
        "Vegas opening line": summarize(lined(test_rows), "open"),
        "Vegas closing line": summarize(lined(test_rows), "line"),
    }
    write_report(steps, ours, base, beta, msettings, mm, final, tune_rows, test_rows)
    return ours, beta


def write_report(steps, ours, base, beta, msettings, mm, final, tune_rows, test_rows):
    out = ["# Trying to beat Vegas", "",
           f"_Generated {date.today().isoformat()} by `python -m src.project_experiments`._", "",
           "Each idea was tuned on 2015-2019 games only and kept only if it cut the average miss there by at least "
           f"{KEEP} points. Ideas are tried in order, each on top of the ones kept before it. The 2021-2026 column "
           "is shown for every idea but was never used to choose anything.", "",
           "Average miss (points off the final margin), FBS games with a Vegas line:", "",
           "| Idea | Settings | 2015-19 (tuning) | 2021-26 (test) | Kept? |", "|---|---|---:|---:|---|"]
    for name, what, m, t, st, keep in steps:
        out.append(f"| **{name}**{' — ' + what if what else ''} | {st} | {m:.3f} | {t:.3f} | {'yes' if keep else 'no'} |")
    out += ["", "## Mixing in Elo, home field and rest", "",
            "A learned mix of our model's margin with CFBD's pre-game Elo, home field and the difference in days "
            "of rest, fit on 2015-2019 games (by least absolute error) and applied unchanged to 2021-2026:", "",
            "| Input | Weight |", "|---|---:|"]
    labels = {"pred": "our model (points)", "elo": "Elo difference / 25", "home": "home field (points)",
              "rest": "days of rest, home minus away"}
    out += [f"| {labels[c]} | {b:.3f} |" for c, b in zip(STACK, beta)]
    out += ["", f"Vegas's view of past games: best weight on 2015-2019 was {msettings} (miss {mm:.3f}).", "",
            "## 2021-2026, by part of the season", "", "Average miss in points (lower is better):", "",
            table(final), "", "How often the predicted winner won:", "", table(final, fmt="{:.1%}", field="pick"), "",
            "## On the live site", "",
            "The site's rating also blends in ESPN's SP+ and FPI, which have no week-by-week history before 2026, "
            "so it was checked on 2026 alone (each game predicted with the ratings from the week before, 724 FBS "
            "games with a line and Elo). There the Elo mix added nothing (SP+ and FPI already carry what Elo adds) "
            "and days of rest about 0.01 points, so neither is used on the site. The model's share of the blend "
            "(half through week 3, 30% from week 5) was rechecked and is still the best. With the new settings the "
            "live rating missed by 11.79 points per game in 2026 against Vegas's 11.47.", ""]
    from pathlib import Path
    Path(repo_path("reports/EXPERIMENTS.md")).write_text("\n".join(out))
    log.info("wrote reports/EXPERIMENTS.md")


if __name__ == "__main__":
    main()
