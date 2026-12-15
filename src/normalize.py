"""Turn raw cached JSON into one clean file per week, keyed by team ID.

data/processed/<season>/week_<n>.json describes the world as of the end of
week n and never includes anything learned later:
  - completed games: weeks 1..n, from the frozen week folders
  - remaining games: weeks > n, with scores removed
  - ratings/polls: from week n; if missing, carried forward from the most
    recent earlier week (recorded under "sources"), never borrowed from later
Unmatched team names go to data/processed/<season>/unmatched.log.

Usage: python -m src.normalize [--season 2026]
"""
import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from src.config import load_config, repo_path
from src.live import load_ppa, model_week
from src.teams import TeamRegistry

log = logging.getLogger(__name__)


def _read(path: Path):
    return json.loads(path.read_text()) if path.exists() else None


def _game(g: dict, reg: TeamRegistry, hide_score: bool) -> dict:
    out = {"id": g["id"], "week": g["week"], "start": g.get("startDate"),
           "neutral": bool(g.get("neutralSite")), "conference_game": bool(g.get("conferenceGame")),
           "completed": bool(g.get("completed")) and not hide_score, "notes": g.get("notes")}
    for side in ("home", "away"):
        tid = g.get(f"{side}Id")
        fbs = reg.is_fbs(tid)
        if g.get(f"{side}Classification") == "fbs" and not fbs:
            reg.unmatched.append(("games", f"{g.get(f'{side}Team')} (id {tid})"))
        out[f"{side}_id"] = tid
        out[f"{side}_name"] = reg.name(tid) if fbs else g.get(f"{side}Team")
        out[f"{side}_cfbd"] = g.get(f"{side}Team")     # CFBD's spelling, to match its other feeds
        out[f"{side}_fbs"] = fbs
        out[f"{side}_conference"] = g.get(f"{side}Conference")
        out[f"{side}_points"] = None if hide_score else g.get(f"{side}Points")
    return out


def _poll(poll_list: list[dict], name: str, reg: TeamRegistry) -> list[dict] | None:
    poll = next((p for p in poll_list if p["poll"] == name), None)
    if poll is None:
        return None
    out = []
    for r in poll["ranks"]:
        tid = r.get("teamId")
        if not reg.is_fbs(tid):  # fall back to the name if the ID is unknown
            tid = reg.match(r["school"], source=name)
        if tid is not None:
            out.append({"id": tid, "rank": r["rank"], "points": r.get("points"),
                        "first_place_votes": r.get("firstPlaceVotes")})
    return out


def _ratings(rows: list[dict], field, reg: TeamRegistry, source: str) -> dict[int, float]:
    out = {}
    for r in rows:
        if r["team"] == "nationalAverages":  # SP+ includes a league-average row
            continue
        tid = reg.match(r["team"], source=source)
        val = field(r)
        if tid is not None and val is not None:
            out[tid] = val
    return out


# key -> (CFBD file, how to read a value from a CFBD row, ESPN file, value field in an ESPN team entry)
RATING_SOURCES = {
    "sp": ("sp.json", lambda r: r.get("rating"), "espn_sp.json", "rating"),
    "fpi": ("fpi.json", lambda r: r.get("fpi"), "espn_fpi.json", "fpi"),
    "elo": ("elo.json", lambda r: r.get("elo"), None, None),
}


def _load_rating(wdir: Path, key: str, reg: TeamRegistry) -> tuple[dict[int, float], str] | None:
    """One week's snapshot of a rating as ({team id: value}, origin). ESPN's copy
    (fresher) wins when it exists; otherwise CFBD's."""
    cfbd_file, field, espn_file, espn_field = RATING_SOURCES[key]
    espn = _read(wdir / espn_file) if espn_file else None
    rows = _read(wdir / cfbd_file)
    cfbd = _ratings(rows, field, reg, key) if rows else {}
    if espn and espn.get("teams"):
        # Teams ESPN's table skipped (an unrecognized name) keep CFBD's value.
        return {**cfbd, **{t["id"]: t[espn_field] for t in espn["teams"]}}, "espn"
    if cfbd:
        return cfbd, "cfbd"
    return None


def _load_poll(wdir: Path, key: str, cfbd_name: str, reg: TeamRegistry) -> tuple[list[dict], str] | None:
    """One week's poll. ESPN's AP includes others receiving votes (rank None)."""
    espn = _read(wdir / "espn_polls.json")
    if espn and espn.get(key):
        return espn[key], "espn"
    p = _poll(_read(wdir / "polls.json") or [], cfbd_name, reg)
    return (p, "cfbd") if p is not None else None


def build_week(season_dir: Path, n: int, reg: TeamRegistry, cfg: dict) -> dict:
    wdirs = {k: season_dir / f"week_{k}" for k in range(n + 1)}
    missing, sources = [], {}

    def latest_file(name: str):
        """Newest copy of `name` from week n back to week 0 (carry-forward, never look-ahead)."""
        for k in range(n, -1, -1):
            data = _read(wdirs[k] / name)
            if data:
                return k, data
        return None, None

    completed = []
    for k in range(1, n + 1):
        wk_games = _read(wdirs[k] / "games.json")
        if wk_games is None:
            missing.append(f"games for week {k}")
            continue
        completed += [_game(g, reg, hide_score=False) for g in wk_games]

    schedule = _read(season_dir / "schedule.json") or []
    remaining = [_game(g, reg, hide_score=True) for g in schedule if g["week"] > n]

    ratings, origins = {}, {}
    for key in RATING_SOURCES:
        ratings[key], sources[key] = {}, None
        for k in range(n, -1, -1):            # newest snapshot at or before week n (never look ahead)
            found = _load_rating(wdirs[k], key, reg)
            if not found:
                continue
            ratings[key], origins[key] = found
            # A snapshot can be fresh on disk but unchanged at the source. If it's
            # identical to earlier weeks' snapshots, report the week the numbers
            # really date from.
            while k > 0:
                prev = _load_rating(wdirs[k - 1], key, reg)
                if not prev or prev[0] != ratings[key]:
                    break
                k -= 1
            sources[key] = k
            break
        if sources[key] is None:
            missing.append(key)

    polls = {}
    for key in ("ap", "cfp"):
        polls[key], sources[key] = None, None
        for k in range(n, -1, -1):
            found = _load_poll(wdirs[k], key, cfg["polls"][key], reg)
            if found:
                polls[key], origins[key] = found
                sources[key] = k
                break
        if polls[key] is None and key == "ap":
            missing.append("ap")
    _, playoff = latest_file("espn_playoff.json")

    out = {
        "season": int(season_dir.name), "week": n,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "teams": list(reg.by_id.values()),
        # JSON keys must be strings; team IDs are stored as strings here.
        "ratings": {k: {str(t): v for t, v in r.items()} for k, r in ratings.items()},
        "polls": polls,
        "games_completed": [g for g in completed if g["completed"]],
        "games_remaining": remaining + [g for g in completed if not g["completed"]],
        "sources": sources,   # week each input came from (None = unavailable)
        "origins": origins,   # which provider each input came from: "espn" or "cfbd"
        # Inputs carried forward from an earlier week because this week's hasn't
        # been released yet (e.g. Monday, before Tuesday's CFP rankings).
        "stale": {k: w for k, w in sources.items() if w is not None and w < n},
        "missing": missing,
        # The announced playoff teams (ESPN's postseason schedule), once they're out.
        "playoff_field": playoff["teams"] if playoff else None,
        # SP+ rows ESPN's table had under names we don't recognize (those teams use CFBD).
        "sp_skipped": (_read(wdirs[n] / "espn_sp.json") or {}).get("skipped") or [],
    }
    # Our projection model (src/live.py): its rating joins SP+ and FPI as a source.
    if cfg.get("projection"):
        hist = repo_path(cfg["paths"].get("history", "data/history"))
        model = model_week(out, load_ppa(season_dir, hist, n), cfg)
        if model:
            out["model"] = model
            out["ratings"]["model"] = model["rating"]
            out["sources"]["model"] = n
        else:
            missing.append("model")
    return out


def normalize_season(season: int, cfg: dict) -> list[Path]:
    raw = repo_path(cfg["paths"]["raw"]) / str(season)
    out_dir = repo_path(cfg["paths"]["processed"]) / str(season)
    out_dir.mkdir(parents=True, exist_ok=True)
    reg = TeamRegistry.from_files(_read(raw / "teams_fbs.json"), repo_path(cfg["paths"]["aliases"]))

    written = []
    weeks = sorted(int(p.name.split("_")[1]) for p in raw.glob("week_*"))
    for n in weeks:
        data = build_week(raw, n, reg, cfg)
        path = out_dir / f"week_{n}.json"
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False))
        written.append(path)

    unmatched = sorted(set(reg.unmatched))
    (out_dir / "unmatched.log").write_text("".join(f"{src}\t{name}\n" for src, name in unmatched))
    for src, name in unmatched:
        log.warning("unmatched team from %s: %r", src, name)
    return written


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--season", type=int, default=cfg["season"])
    args = ap.parse_args()
    for p in normalize_season(args.season, cfg):
        log.info("wrote %s", p.relative_to(repo_path(".")))


if __name__ == "__main__":
    main()
