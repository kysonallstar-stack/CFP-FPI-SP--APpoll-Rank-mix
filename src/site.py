"""Build site/data.json: everything the static page shows, in one file.

The page is plain HTML/CSS/JS that fetches this file, so the site needs no
server and no build step. Keys are short to keep the file small on phones.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from src import lenses
from src.config import repo_path
from src.rating import blend_week, expected_score, scoring
from src.sim import run as run_sim


def _latest_week(proc: Path) -> int:
    return max(int(p.stem.split("_")[1]) for p in proc.glob("week_[0-9]*.json"))


def _load(proc: Path, n: int) -> dict:
    return json.loads((proc / f"week_{n}.json").read_text())


def _change(hist: list, week: int, sources: dict) -> dict:
    """Change in blend rank and rating since last week. d_rank > 0 = moved up.
    None when there's no prior week, or the two weeks used different computer
    inputs (e.g. Elo early, SP+/FPI later), which would look like a fake jump."""
    by_week = {w: (rank, rating) for w, rank, rating in hist}
    if week not in by_week or week - 1 not in by_week or sources.get(week) != sources.get(week - 1):
        return {"d_rank": None, "d_rating": None}
    (r1, x1), (r0, x0) = by_week[week], by_week[week - 1]
    return {"d_rank": r0 - r1, "d_rating": round(x1 - x0, 1)}


def _expected_margins(proc: Path, week: int) -> dict:
    """game id -> predicted home margin, from the simulation saved the week before each game."""
    out = {}
    for k in range(1, week + 1):
        path = proc / f"sim_week_{k - 1}.json"
        if path.exists():
            for g in json.loads(path.read_text()).get("remaining_games", []):
                if g["week"] == k:
                    out[g["game_id"]] = g["predicted_margin"]
    return out


def _lines(season: int, cfg: dict) -> dict:
    """game id -> Vegas predicted home margin (median closing spread), from the
    weekly files, else the season's history file."""
    out = {}
    files = list((repo_path(cfg["paths"]["raw"]) / str(season)).glob("week_*/lines.json"))
    hist = repo_path(cfg["paths"].get("history", "data/history")) / str(season) / "lines.json"
    for path in ([hist] if hist.exists() else []) + files:      # weekly files win
        for g in json.loads(path.read_text()):
            spreads = [x["spread"] for x in g.get("lines") or [] if x.get("spread") is not None]
            if spreads:
                out[g["id"]] = -float(np.median(spreads))
    return out


def _ap_ranks(wd: dict) -> dict:
    return {p["id"]: p["rank"] for p in (wd["polls"].get("ap") or []) if p.get("rank")}


def input_problems(wd: dict, cfg: dict, season: int) -> list[str]:
    """Inputs that should have come from ESPN but didn't, in plain words.
    The notifier pings when a new one appears, so a broken reader can't go
    unnoticed for weeks again (2026: SP+ fell back for nine weeks)."""
    ecfg = cfg.get("espn") or {}
    if not ecfg.get("enabled"):
        return []
    expected = ["fpi"] + (["sp"] if (ecfg.get("sp_article_id") or {}).get(season) else [])
    label = {"sp": "SP+", "fpi": "FPI"}
    out = [f"{label[k]} came from CollegeFootballData: ESPN's couldn't be read (see the Actions log)"
           for k in expected if (wd.get("origins") or {}).get(k) == "cfbd"]
    if wd.get("sp_skipped"):
        out.append("SP+ names not recognized: " + ", ".join(wd["sp_skipped"])
                   + " (add to config/team_aliases.yaml)")
    return out


def build(season: int, proc: Path, cfg: dict, n_sims: int, seed) -> tuple[dict, dict, dict]:
    """Returns (site data, ratings output, sim output) for the latest processed week."""
    week = _latest_week(proc)
    wd = _load(proc, week)
    ratings = blend_week(wd, cfg)
    sim = run_sim(wd, cfg, n_sims, seed)

    # Rank history: re-rate every earlier week with the same method. The ratings
    # (and AP ranks) from the week before each game also score our picks.
    history, history_sources, rated, ap_before = {}, {}, {}, {}
    for k in range(0, week + 1):
        if not (proc / f"week_{k}.json").exists():
            continue
        wk = _load(proc, k)
        try:
            r = blend_week(wk, cfg)
        except ValueError:            # nothing to rate yet (e.g. no preseason ratings)
            continue
        rated[k] = {t["id"]: t["rating"] for t in r["teams"]}
        ap_before[k] = _ap_ranks(wk)
        if k == 0:
            continue
        history_sources[k] = r["metric_sources"]
        for t in r["teams"]:
            history.setdefault(t["id"], []).append([k, t["rank"], t["rating"]])

    # The projection model's own numbers and the two "should" lenses.
    model = wd.get("model") or {}
    pcfg = cfg["projection"]
    best = {int(t): v for t, v in (model.get("results") or {}).items()}
    sor = lenses.strength_of_record(wd, model.get("results") or {}, model.get("fcs", -30.0),
                                    pcfg["hfa"], pcfg["resid_sd"])
    best_rank = {t: i + 1 for i, t in enumerate(sorted(best, key=best.get, reverse=True))}
    earned_rank = {t: i + 1 for i, t in enumerate(sorted(sor, key=lambda t: (sor[t]["p"], -best.get(t, 0))))}
    sd = {int(t): v for t, v in (model.get("sd") or {}).items()}
    ranges = lenses.rank_ranges({t["id"]: t["rating"] for t in ratings["teams"]}, sd) if sd else {}

    odds = {t["id"]: t for t in sim["teams"]}
    info = {t["id"]: t for t in wd["teams"]}
    teams = []
    for t in ratings["teams"]:
        o, i = odds[t["id"]], info[t["id"]]
        teams.append({
            "id": t["id"], "name": t["team"], "abbr": i.get("abbreviation"), "conf": t["conference"],
            "color": i.get("color"), "logo": i.get("logo"),
            "rank": t["rank"], "rating": t["rating"], "sel_rank": t["selection_rank"],
            "w": t["wins"], "l": t["losses"], "cw": t["conf_wins"], "cl": t["conf_losses"],
            "ap": t["ap_rank"], "ap_pts": t["ap_points"], "cfp": t["cfp_rank"],
            "sp": t["sp_rank"], "fpi": t["fpi_rank"], "elo": t["elo_rank"], "srs": t["srs_rank"], "metrics": t["metrics_rank"],
            "gap": t["poll_vs_metrics"],
            "p_title": o["p_title_game"], "p_conf": o["p_win_conference"],
            "p_playoff": o["p_playoff"], "p_bye": o["p_bye"], "xw": o["expected_wins"], "wr": o["wins_range"],
            # projection model: its rating, preseason projection, preseason share, uncertainty
            "mdl": (model.get("rating") or {}).get(str(t["id"])), "pre": (model.get("preseason") or {}).get(str(t["id"])),
            "share": (model.get("share") or {}).get(str(t["id"])), "sd": sd.get(t["id"]),
            "rr": ranges.get(t["id"]), "new_fbs": str(t["id"]) in (model.get("new_fbs") or []),
            "best": best.get(t["id"]), "best_rank": best_rank.get(t["id"]),
            "earned_rank": earned_rank.get(t["id"]),
            "sor": round(sor[t["id"]]["p"], 4) if t["id"] in sor else None,
            "bench_w": sor[t["id"]]["bench"] if t["id"] in sor else None,
            "hist": history.get(t["id"], []),
            **_change(history.get(t["id"], []), week, history_sources),
        })

    expected = _expected_margins(proc, week)
    # Expected final scores for games still to be played: [home, away].
    rcfg = cfg["rating"]
    sc = scoring(wd["games_completed"], [str(t["id"]) for t in wd["teams"]], cfg["sim"]["hfa"],
                 rcfg.get("scoring_lambda", 2.0))
    xs = {g["game_id"]: expected_score(sc, g["home_id"], g["away_id"], g["predicted_margin"],
                                       rcfg.get("scoring_default_avg", 27.0))
          for g in sim["remaining_games"]}
    games = []
    for g in wd["games_completed"]:
        if g["home_fbs"] or g["away_fbs"]:
            games.append({"id": g["id"], "wk": g["week"], "start": g["start"], "n": g["neutral"],
                          "h": g["home_id"], "a": g["away_id"], "hn": g["home_name"], "an": g["away_name"],
                          "hp": g["home_points"], "apts": g["away_points"],
                          # what the model predicted before the game (home margin), if we saved it
                          "exp": expected.get(g["id"])})
    for g in sim["remaining_games"]:
        games.append({"id": g["game_id"], "wk": g["week"], "start": g["start"], "n": g["neutral"],
                      "h": g["home_id"], "a": g["away_id"], "hn": g["home"], "an": g["away"],
                      "p": g["home_win_prob"], "m": g["predicted_margin"], "xs": xs[g["game_id"]],
                      "ph": g["placeholder"]})

    # Scorecard: each completed FBS-vs-FBS game, predicted with the ratings from
    # the week before it (the formula as it is today, data as it was then).
    k_scale, k_hfa = sim["settings"]["margin_scale"], sim["settings"]["hfa"]
    lines = _lines(season, cfg)
    scored, replayed = [], {}
    for g in wd["games_completed"]:
        before = rated.get(g["week"] - 1, {})
        h, a = g["home_id"], g["away_id"]
        if not (g["home_fbs"] and g["away_fbs"]) or h not in before or a not in before:
            continue
        edge = 0.0 if g["neutral"] else k_hfa
        apr = ap_before.get(g["week"] - 1, {})
        rh, ra = apr.get(h, 99), apr.get(a, 99)
        replayed[g["id"]] = round(k_scale * (before[h] - before[a]) + edge, 1)
        scored.append({"week": g["week"], "actual": g["home_points"] - g["away_points"],
                       "pred": k_scale * (before[h] - before[a]) + edge, "line": lines.get(g["id"]),
                       "ap": None if rh == ra == 99 else (1 if rh < ra else -1)})
    card = lenses.scorecard(scored)
    for g in games:                      # same predictions on the team pages
        if g.get("hp") is not None and g["id"] in replayed:
            g["exp"] = replayed[g["id"]]

    # Playoff fields: the committee's (actual, else projected) and each lens's.
    p_conf = {t["id"]: t["p_win_conference"] for t in sim["teams"]}
    champs = lenses.champions(wd, p_conf)
    if sim["final_field"]:
        committee = [x["id"] for x in sim["final_field"]["seeds"]]
    else:
        inp = sim["inputs"]
        committee = lenses.field({int(i): v for i, v in zip(inp["ids"], inp["projection"]["score"])}, champs, wd, cfg)
    fields = {"committee": committee}
    if best:
        fields["best"] = lenses.field(best, champs, wd, cfg)
        fields["earned"] = lenses.field({t: -v["p"] for t, v in sor.items()}, champs, wd, cfg)

    gaps = [t for t in teams if t["gap"] is not None]
    site = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "season": season, "week": week, "next_week": sim["next_week"],
        "poll": ratings["poll_source"], "poll_weight": ratings["poll_weight"],
        "selection_poll": ratings["selection_poll_source"],
        "metric_sources": ratings["metric_sources"], "history_sources": history_sources,
        "missing": wd["missing"], "stale": wd.get("stale", {}),
        "input_problems": input_problems(wd, cfg, season),
        "sims": sim["sims"], "settings": sim["settings"],
        "teams": teams,
        "disagree": {
            "poll_higher": sorted((t for t in gaps if t["gap"] > 0), key=lambda t: -t["gap"])[:10],
            "metrics_higher": sorted((t for t in gaps if t["gap"] < 0), key=lambda t: t["gap"])[:10],
        },
        "week_games": [{**g, "expected_score": xs[g["game_id"]]} for g in sim["week_games"]],
        "final_field": sim["final_field"],   # Selection Day bracket, else None
        "fields": fields,                    # 12-team fields: committee (actual/projected), best, earned
        "champions": sorted(champs),         # conference champions (actual or most likely)
        "scorecard": card,
        "model": {k: pcfg[k] for k in ("prior_games", "eff_weight", "hfa", "stretch")} | {
            "efficiency_games": model.get("efficiency_games")} if model else None,
        "whatif": sim["inputs"],             # inputs for the in-browser what-if simulator
        "games": sorted(games, key=lambda g: (g["wk"], g["start"] or "")),
    }
    # The disagreement lists only need ids; the page looks teams up.
    site["disagree"] = {k: [t["id"] for t in v] for k, v in site["disagree"].items()}
    return site, ratings, sim


def write(site: dict, site_dir: Path) -> Path:
    path = site_dir / "data.json"
    path.write_text(json.dumps(site, ensure_ascii=False, separators=(",", ":")))
    return path
