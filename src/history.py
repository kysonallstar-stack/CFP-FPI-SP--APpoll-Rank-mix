"""Download season-level history from CFBD, for building and testing projections.

One file per endpoint per season, under data/history/<season>/. Files already
on disk are kept (use --refresh to download them again), so a re-run after a
failure only fetches what's missing. An endpoint that fails or isn't available
for a season (e.g. the transfer portal before 2021) is recorded in
data/history/manifest.json and skipped; it doesn't stop the run.

Files are written compact (no indentation) because they're large and only read
by code.

Usage: python -m src.history --start 2014 --end 2026 [--refresh 2026]
"""
import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from src.cfbd import CFBDClient
from src.config import load_config, repo_path

log = logging.getLogger(__name__)

# name -> (endpoint, extra params, first season with data or None)
ENDPOINTS = {
    "teams_fbs": ("teams/fbs", {}, None),
    "games": ("games", {"seasonType": "both"}, None),              # every division; filter later
    "lines": ("lines", {"seasonType": "both"}, None),
    "rankings": ("rankings", {"seasonType": "both"}, None),        # AP, Coaches, CFP by week
    "sp": ("ratings/sp", {}, None),                                 # end-of-season SP+
    "fpi": ("ratings/fpi", {}, None),
    "srs": ("ratings/srs", {}, None),
    "elo": ("ratings/elo", {}, None),                               # end-of-season Elo
    "advanced_season": ("stats/season/advanced", {"excludeGarbageTime": "true"}, None),
    "ppa_games": ("ppa/games", {"excludeGarbageTime": "true"}, None),   # per-game EPA, off/def
    "returning": ("player/returning", {}, None),                    # returning production
    "talent": ("talent", {}, 2015),                                 # 247 roster talent composite
    "recruiting": ("recruiting/teams", {}, None),
    "portal": ("player/portal", {}, 2021),
    "coaches": ("coaches", {}, None),
}


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))


def fetch_history(client, root: Path, seasons: list[int], refresh: set[int] = frozenset(),
                  only: list[str] | None = None) -> dict:
    """Fetch every endpoint for every season. Returns the manifest."""
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    for season in seasons:
        entry = manifest.setdefault(str(season), {})
        for name, (endpoint, params, first) in ENDPOINTS.items():
            if only and name not in only:
                continue
            path = root / str(season) / f"{name}.json"
            if first and season < first:
                entry[name] = "not available"
                continue
            if path.exists() and season not in refresh:
                continue
            try:
                data = client.get(endpoint, year=season, **params)
            except Exception as e:  # keep going: one bad endpoint shouldn't lose the rest
                log.warning("%d %s: %s", season, name, e)
                entry[name] = f"error: {e}"
                continue
            if not data:
                entry[name] = "empty"
                continue
            _write(path, data)
            entry[name] = {"rows": len(data), "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            log.info("%d %s: %d rows", season, name, len(data))
        _write(manifest_path, manifest)
    return manifest


# What the preseason projection needs from the season about to start, and what
# a finished season adds once its bowls are over.
PRESEASON = ["teams_fbs", "returning", "talent", "recruiting", "portal", "coaches"]
FINISHED = ["games", "lines", "rankings", "sp", "fpi", "srs", "elo", "advanced_season", "ppa_games"]


def keep_current(client, root: Path, season: int, now: datetime | None = None) -> dict:
    """Run by the weekly job. Downloads this season's preseason inputs if missing
    (re-downloaded through August, while rosters and the portal still change),
    and re-downloads last season's results once, after its bowls (any file
    fetched before February 1 of this year is from before the title game)."""
    now = now or datetime.now(timezone.utc)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    def fetched(s, name):
        v = manifest.get(str(s), {}).get(name)
        return datetime.fromisoformat(v["fetched_at"]) if isinstance(v, dict) else None

    pre_stale = [n for n in PRESEASON if (f := fetched(season, n)) is None
                 or (now.month == 8 and f < now.replace(day=1, hour=0, minute=0, second=0, microsecond=0))]
    cutoff = datetime(season, 2, 1, tzinfo=timezone.utc)
    post_stale = [n for n in FINISHED if (f := fetched(season - 1, n)) is None or f < cutoff]
    if pre_stale:
        fetch_history(client, root, [season], refresh={season}, only=pre_stale)
    if post_stale:
        fetch_history(client, root, [season - 1], refresh={season - 1}, only=post_stale)
    return {"preseason": pre_stale, "last_season": post_stale}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start", type=int, default=2014)
    ap.add_argument("--end", type=int, default=cfg["season"])
    ap.add_argument("--refresh", type=int, nargs="*", default=[], help="seasons to download again")
    ap.add_argument("--only", nargs="*", help=f"endpoint names: {', '.join(ENDPOINTS)}")
    args = ap.parse_args()

    client = CFBDClient.from_config(cfg)
    root = repo_path(cfg["paths"].get("history", "data/history"))
    manifest = fetch_history(client, root, list(range(args.start, args.end + 1)), set(args.refresh), args.only)
    errors = [(s, n, v) for s, e in manifest.items() for n, v in e.items() if isinstance(v, str) and v.startswith("error")]
    log.info("API calls this run: %d; errors: %d", client.calls, len(errors))
    for s, n, v in errors:
        log.info("  %s %s %s", s, n, v)


if __name__ == "__main__":
    main()
