"""The projection model (src/project.py) run on the current season, week by week.

normalize.build_week calls model_week() and stores the result in each processed
week, so every later step sees the model's numbers as one more rating source.

The preseason formula is fit on every past season in data/history/ (2020 left
out), using the season's own preseason inputs (returning production, talent,
recruiting, transfers, coaches), which the weekly job keeps downloaded.
"""
import json
import logging
from functools import lru_cache
from pathlib import Path

from src.config import repo_path
from src.project import (FCS, FEATURES, apply_preseason, final_ratings, fit_preseason, fit_ratings,
                         load_season, preseason_features, stretch)

log = logging.getLogger(__name__)
FIRST_HISTORY = 2014
SKIP = {2020}


def _key(p: dict) -> tuple:
    return tuple(sorted((k, v) for k, v in p.items() if not isinstance(v, (dict, list))))


@lru_cache(maxsize=4)
def _preseason(root: str, season: int, pkey: tuple) -> dict:
    """team id (int) -> stretched preseason projection for `season`, or {} if the
    inputs aren't there (e.g. history not downloaded)."""
    p = dict(pkey)
    years = list(range(FIRST_HISTORY, season + 1))
    if not (Path(root) / str(season) / "teams_fbs.json").exists() or not (Path(root) / str(season - 1)).exists():
        return {}
    S = {y: load_season(root, y) for y in years if (Path(root) / str(y)).exists()}
    F = {y: final_ratings(S[y], p) for y in S if y < season and S[y].games}
    T = {y: preseason_features(S[y], S[y - 1], S.get(y - 2), F[y - 1], F.get(y - 2))
         for y in S if y - 1 in F and (y == season or y in F)}
    rows = [(T[y][t], F[y][t]) for y in T if y < season and y not in SKIP for t in S[y].fbs]
    if not rows or season not in T:
        return {}
    coef = fit_preseason(rows, FEATURES)
    proj = apply_preseason(coef, T[season], FEATURES)
    return stretch(proj, S[season].fbs, p["stretch"])


def _previous_fbs(cfg: dict, season: int) -> set:
    root = repo_path(cfg["paths"].get("history", "data/history"))
    if not (root / str(season - 1) / "teams_fbs.json").exists():
        return set()
    return set(load_season(str(root), season - 1).fbs)


def preseason(cfg: dict, season: int) -> dict:
    root = str(repo_path(cfg["paths"].get("history", "data/history")))
    return _preseason(root, season, _key(cfg["projection"]))


def efficiency(games: list[dict], ppa_rows: list[dict]) -> dict:
    """game id -> home team's net points added per play (offense minus defense),
    from CFBD ppa/games rows (one per team per game)."""
    names = {g["id"]: g["home_name"] for g in games}
    out = {}
    for r in ppa_rows:
        home = names.get(r.get("gameId"))
        off, dfn = (r.get("offense") or {}).get("overall"), (r.get("defense") or {}).get("overall")
        if home is None or off is None or dfn is None:
            continue
        net = off - dfn
        if r["team"] == home:
            out[r["gameId"]] = net
        else:
            out.setdefault(r["gameId"], -net)
    return out


def load_ppa(season_dir: Path, history_dir: Path, n: int) -> list[dict]:
    """Efficiency rows for weeks 1..n: the weekly files, else the season's history file."""
    rows, missing = [], []
    for k in range(1, n + 1):
        path = season_dir / f"week_{k}" / "ppa.json"
        if path.exists():
            rows += json.loads(path.read_text())
        else:
            missing.append(k)
    if missing:
        hist = history_dir / season_dir.name / "ppa_games.json"
        if hist.exists():
            rows += [r for r in json.loads(hist.read_text())
                     if r.get("seasonType", "regular") == "regular" and r.get("week") in missing]
    return rows


def model_week(week_data: dict, ppa_rows: list[dict], cfg: dict) -> dict | None:
    """The model's numbers for this week, keyed by team id (string):
      rating      projection updated with every game so far (what predicts games)
      results     results only: the same fit with no preseason information
      preseason   the preseason projection
      share       preseason share of `rating` (0-1)
      sd          uncertainty of `rating`, points
    None if there's no preseason projection (history missing)."""
    p = cfg["projection"]
    pre = preseason(cfg, week_data["season"])
    if not pre:
        log.warning("No preseason projection for %s (is data/history downloaded?)", week_data["season"])
        return None
    fbs = [t["id"] for t in week_data["teams"]]
    fbs_set = set(fbs)
    games = [{"id": g["id"], "week": g["week"], "neutral": g["neutral"],
              "home": g["home_id"] if g["home_id"] in fbs_set else FCS,
              "away": g["away_id"] if g["away_id"] in fbs_set else FCS,
              "hp": g["home_points"], "ap": g["away_points"], "home_name": g.get("home_cfbd", g["home_name"])}
             for g in week_data["games_completed"]]
    eff = efficiency(games, ppa_rows)
    # A team new to FBS this season has no projection: start it near the bottom.
    low = min(pre.values())
    prior = {t: pre.get(t, low) for t in fbs}
    rating, info = fit_ratings(games, fbs, prior, p, eff, details=True)
    results = fit_ratings(games, fbs, None, p, eff, prior_games=p["target_prior_games"]) if games else {}
    show_results = week_data["week"] >= p.get("min_week_results", 4)
    r1 = lambda x: round(x, 2)
    prev_fbs = _previous_fbs(cfg, week_data["season"])
    return {
        "rating": {str(t): r1(rating[t]) for t in fbs},
        "results": {str(t): r1(results[t]) for t in fbs} if show_results and results else {},
        "preseason": {str(t): r1(prior[t]) for t in fbs},
        "share": {str(t): round(info[t]["share"], 3) for t in fbs},
        "sd": {str(t): r1(info[t]["sd"]) for t in fbs},
        "fcs": r1(rating[FCS]),
        # New to FBS: no FBS history, so the projection just starts them near the bottom.
        "new_fbs": [str(t) for t in fbs if t not in pre or (prev_fbs and t not in prev_fbs)],
        "efficiency_games": len(eff),
    }
