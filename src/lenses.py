"""Ways of looking at the season beyond the prediction rating.

  best     "Best so far": the results-only rating (this season's games, opponent
           adjusted, no preseason information). From src/live.py.
  earned   "Earned": strength of record. How likely a typical playoff-level
           team (the 12th best by results) would be to do at least as well
           against the same schedule, at the same sites. The lower that chance,
           the more impressive the record. Opponents are rated on results only,
           so no preseason opinion gets in.

Each lens gets its own 12-team field under the real selection rules
(sim.pick_field): conference champions (actual ones once their title game is
played, else the most likely), the top Group of 6 team, Notre Dame's rule.

Also here: likely rank ranges, and the season scorecard (our picks vs Vegas and
the AP poll).
"""
import math
from collections import defaultdict

import numpy as np

from src.sim import pick_field


def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def strength_of_record(week_data: dict, results: dict, fcs: float, hfa: float, sigma: float,
                       bench_rank: int = 12) -> dict:
    """team id (int) -> {"p": chance a bench_rank-th team does at least as well,
    "bench": that team's expected wins against the same schedule}."""
    if not results:
        return {}
    vals = sorted(results.values(), reverse=True)
    bench = vals[min(bench_rank, len(vals)) - 1]
    sched = defaultdict(list)      # team -> [(win prob for the bench team, won?)]
    for g in week_data["games_completed"]:
        for side, other, sign in (("home", "away", 1), ("away", "home", -1)):
            t = g[f"{side}_id"]
            if str(t) not in results:
                continue
            opp = results.get(str(g[f"{other}_id"]), fcs)
            edge = 0.0 if g["neutral"] else sign * hfa
            won = g[f"{side}_points"] > g[f"{other}_points"]
            sched[t].append((_phi((bench - opp + edge) / sigma), won))
    out = {}
    for t, games in sched.items():
        dist = np.zeros(len(games) + 1)          # bench team's wins, exactly
        dist[0] = 1.0
        for p, _ in games:
            dist[1:] = dist[1:] * (1 - p) + dist[:-1] * p
            dist[0] *= 1 - p
        wins = sum(w for _, w in games)
        out[int(t)] = {"p": float(dist[wins:].sum()), "bench": round(sum(p for p, _ in games), 1)}
    return out


def champions(week_data: dict, p_conf: dict) -> set:
    """Actual champions of conferences whose title game is final, else each
    conference's most likely champion (p_conf: team id -> chance)."""
    is_title = lambda g: "Championship" in (g.get("notes") or "") and g["home_fbs"] and g["away_fbs"]
    conf = {t["id"]: t["conference"] for t in week_data["teams"]}
    decided = {}
    for g in week_data["games_completed"]:
        if is_title(g):
            w = g["home_id"] if g["home_points"] > g["away_points"] else g["away_id"]
            decided[conf.get(w)] = w
    best = {}
    for t, p in p_conf.items():
        c = conf.get(t)
        if c in decided or p <= 0:
            continue
        if c not in best or p > best[c][0]:
            best[c] = (p, t)
    return set(decided.values()) | {t for _, t in best.values()}


def field(score: dict, champs: set, week_data: dict, cfg: dict) -> list[int]:
    """12 team ids in seed order, ranking teams by `score` (higher = better)."""
    teams = week_data["teams"]
    ids = [t["id"] for t in teams]
    s = np.array([score.get(t, -1e9) for t in ids], dtype=float)
    ch = np.array([t in champs for t in ids])
    pcfg = cfg["playoff"]
    nd = ids.index(pcfg["notre_dame_id"]) if pcfg["notre_dame_id"] in ids else None
    return [ids[i] for i in pick_field(s, ch, [t["conference"] for t in teams], nd, pcfg)]


def rank_ranges(rating: dict, sd: dict, n: int = 4000, seed: int = 7, q=(10, 90)) -> dict:
    """team -> (low, high) rank: the middle 80% of where the team would rank if
    every rating were off by its own uncertainty."""
    ids = list(rating)
    r = np.array([rating[t] for t in ids])
    s = np.array([sd.get(t, 0.0) for t in ids])
    draws = np.random.default_rng(seed).normal(r, s, size=(n, len(ids)))
    ranks = (-draws).argsort(1).argsort(1) + 1
    lo, hi = np.percentile(ranks, q, axis=0)
    return {t: (int(round(a)), int(round(b))) for t, a, b in zip(ids, lo, hi)}


def scorecard(games: list[dict]) -> dict:
    """games: completed games with "pred" (our home margin, made before the game),
    "line" (Vegas, same sign, or None), "ap" (+1 if the AP poll's higher-ranked
    team was home, -1 away, None if neither was ranked), "actual" (home margin).

    Totals and by-week counts, each source scored only on the games it had a say in."""
    def tally(rows):
        out = {"games": 0, "right": 0, "abs": 0.0,
               "vegas_games": 0, "vegas_right": 0, "vegas_abs": 0.0, "model_on_vegas_abs": 0.0, "model_on_vegas_right": 0,
               "ap_games": 0, "ap_right": 0, "model_on_ap_right": 0}
        for g in rows:
            a = g["actual"]
            if a == 0 or g["pred"] is None:
                continue
            ok = (g["pred"] > 0) == (a > 0)
            out["games"] += 1; out["right"] += ok; out["abs"] += abs(g["pred"] - a)
            if g.get("line") is not None and g["line"] != 0:
                out["vegas_games"] += 1
                out["vegas_right"] += (g["line"] > 0) == (a > 0)
                out["vegas_abs"] += abs(g["line"] - a)
                out["model_on_vegas_abs"] += abs(g["pred"] - a)
                out["model_on_vegas_right"] += ok
            if g.get("ap"):
                out["ap_games"] += 1
                out["ap_right"] += (g["ap"] > 0) == (a > 0)
                out["model_on_ap_right"] += ok
        for k in [k for k in out if k.endswith("abs")]:
            out[k] = round(out[k], 1)
        return out
    weeks = sorted({g["week"] for g in games})
    return {"total": tally(games), "weeks": {w: tally([g for g in games if g["week"] == w]) for w in weeks}}
