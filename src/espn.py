"""Fresher ratings and polls straight from ESPN.

CFBD is the backbone (games, schedule, teams, Elo), but it lags ESPN on SP+
and FPI by an unpredictable number of days and only carries the AP Top 25.
ESPN publishes:
  - SP+   weekly, Sunday morning, as a table in Bill Connelly's rankings article
          (read from ESPN's article feed, where the table is structured data;
          the web page itself isn't served to cloud machines like GitHub's)
  - FPI   daily, as JSON behind espn.com/college-football/fpi
  - polls the AP Top 25 *plus others receiving votes* (and CFP rankings when
          they exist), as JSON behind the rankings page
ESPN's team ids are the same ids CFBD uses, so only SP+ (names) needs matching.

These are unofficial sources that can change without notice, so every fetch is
optional: on any error or surprise (a team missing, a table that doesn't
parse) we log a warning, write nothing, and the pipeline uses CFBD's numbers.
Three requests per run.

Snapshots go in the latest week's folder next to CFBD's:
  espn_sp.json, espn_fpi.json, espn_polls.json, and in December/January
  espn_playoff.json (the announced playoff teams, from the postseason schedule)
"""
import html
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

import requests

from src.teams import TeamRegistry

log = logging.getLogger(__name__)

SP_TEAM = re.compile(r"^(\d+)\.\s*(.+?)\s*\((\d+)-(\d+)\)$")   # "2. Ohio St. (4-1)"
POLL_TYPES = {"ap": "ap", "cfp": "cfp"}   # ESPN poll type -> our key
# Fields that change without the numbers changing.
VOLATILE = {"fetched_at", "updated", "modified", "ap_updated", "cfp_updated"}


def _get(url: str, ecfg: dict) -> requests.Response:
    resp = requests.get(url, headers={"User-Agent": ecfg["user_agent"]}, timeout=ecfg.get("timeout_seconds", 30))
    resp.raise_for_status()
    return resp


MAX_SP_SKIPPED = 3   # unknown names tolerated in the SP+ table (those teams use CFBD's SP+)


def parse_sp(article: dict, reg: TeamRegistry, overrides: dict) -> dict:
    """SP+ ratings from the article's first table whose columns start Team, Rating.

    A name that lands on a team already taken means the matching is wrong, so
    the whole table is refused. A name we simply don't recognize (a new
    abbreviation like "N. Mex. St.") is skipped and listed under "skipped", up
    to MAX_SP_SKIPPED of them: in 2026 one unknown name threw away the other
    137 rows for nine weeks. More unknowns than that, or FBS teams missing for
    any other reason, and the table is refused."""
    head = article["headlines"][0]
    table = next((m["json"] for m in head.get("inlines", [])
                  if m.get("moduleType") == "table" and m.get("json", {}).get("header", [])[:2] == ["Team", "Rating"]), None)
    if table is None:
        raise ValueError("SP+ article has no Team/Rating table")
    teams, seen, skipped = [], set(), []
    for row in table["body"]:
        m = SP_TEAM.match(html.unescape(row[0]).strip())
        if not m:
            raise ValueError(f"SP+ table: can't read row {row[0]!r}")
        rank, name, wins, losses = m.groups()
        tid = reg.match(overrides.get(name, name), source="espn_sp")
        if tid in seen:
            raise ValueError(f"SP+ table: can't place {name!r} (duplicate)")
        if tid is None:
            skipped.append(name)
            continue
        seen.add(tid)
        teams.append({"id": tid, "rank": int(rank), "rating": float(row[1]), "wins": int(wins), "losses": int(losses)})
    missing = set(reg.by_id) - seen
    if not teams or len(skipped) > MAX_SP_SKIPPED or len(missing) > len(skipped):
        raise ValueError(f"SP+ table: {len(teams)} teams parsed, unknown names {skipped[:5]}, "
                         f"missing {sorted(reg.name(t) for t in missing)[:5]}")
    if skipped:
        log.warning("SP+ table: unknown names %s skipped (their SP+ comes from CFBD); "
                    "add them to config/team_aliases.yaml", skipped)
    return {"modified": head.get("lastModified"), "teams": teams, "skipped": skipped}


def parse_fpi(data: dict, reg: TeamRegistry) -> dict:
    names = next(c["names"] for c in data["categories"] if c["name"] == "fpi")
    col = names.index("fpi")
    teams = []
    for t in data["teams"]:
        tid = int(t["team"]["id"])
        values = next(c["values"] for c in t["categories"] if c["name"] == "fpi")
        if reg.is_fbs(tid) and values[col] is not None:
            teams.append({"id": tid, "fpi": float(values[col])})
    missing = set(reg.by_id) - {t["id"] for t in teams}
    if missing:
        raise ValueError(f"FPI: missing {sorted(reg.name(t) for t in missing)[:5]}")
    return {"updated": data.get("lastUpdated"), "teams": teams}


def parse_polls(data: dict, reg: TeamRegistry) -> dict:
    """AP (ranked teams + others receiving votes, rank None) and CFP rankings if present."""
    out = {}
    for poll in data.get("rankings", []):
        key = POLL_TYPES.get(poll.get("type"))
        if not key:
            continue
        entries = []
        for e in poll.get("ranks", []) + poll.get("others", []):
            tid = int(e["team"]["id"])
            if not reg.is_fbs(tid):
                continue
            rank = e.get("current") or None                # others receiving votes come as 0
            entries.append({"id": tid, "rank": rank, "points": e.get("points"),
                            "first_place_votes": e.get("firstPlaceVotes")})
        if entries:
            out[key] = entries
            out[f"{key}_week"] = poll.get("occurrence", {}).get("number")
            out[f"{key}_updated"] = poll.get("lastUpdated")
    return out


PLAYOFF_GAME = re.compile(r"College Football Playoff (First Round|Quarterfinal)")


def parse_playoff(data: dict, reg: TeamRegistry) -> dict:
    """The announced playoff teams, from ESPN's postseason schedule: everyone in a
    first-round game plus the bye teams already placed in a quarterfinal. Raises
    ValueError until the bracket is out (games listed with TBD teams)."""
    teams = set()
    for e in data.get("events", []):
        comp = e["competitions"][0]
        if not any(PLAYOFF_GAME.search(n.get("headline") or "") for n in comp.get("notes", [])):
            continue
        for c in comp["competitors"]:
            tid = c.get("team", {}).get("id")
            if tid and str(tid).isdigit() and reg.is_fbs(int(tid)):
                teams.add(int(tid))
    if not teams:
        raise ValueError("playoff field not announced yet")
    return {"teams": sorted(teams)}


def snapshot(season: int, raw_root: Path, latest_week: int, reg: TeamRegistry, cfg: dict, get=_get,
             today=None) -> list[str]:
    """Fetch what ESPN has now into the latest week's folder. Returns the names saved."""
    ecfg = cfg["espn"]
    wdir = raw_root / str(season) / f"week_{latest_week}"
    saved = []

    def save(name: str, build):
        try:
            data = build()
            path = wdir / name
            # Rewrite only when the numbers changed (timestamps alone don't count),
            # so a run with nothing new leaves the repo untouched.
            strip = lambda d: {k: v for k, v in d.items() if k not in VOLATILE}
            old = json.loads(path.read_text()) if path.exists() else None
            if old is None or strip(old) != strip(data):
                data["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                wdir.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data, indent=1, ensure_ascii=False))
            saved.append(name)
        except Exception as e:  # noqa: BLE001 - any ESPN problem must not stop the weekly run
            log.warning("ESPN %s skipped (%s); using CFBD for this.", name, e)

    def polls():
        data = parse_polls(get(ecfg["rankings_url"], ecfg).json(), reg)
        # CFBD-style week mapping: the poll labeled week n+1 is the one released after week n.
        for key in ("ap", "cfp"):
            if key in data and data[f"{key}_week"] != latest_week + 1:
                log.info("ESPN %s poll is for week %s, not week %s yet; ignoring it.", key, data[f"{key}_week"], latest_week + 1)
                data.pop(key)
        if "ap" not in data and "cfp" not in data:
            raise ValueError("no poll for this week yet")
        return data

    article_id = (ecfg.get("sp_article_id") or {}).get(season)
    if article_id:
        url = ecfg["article_url"].format(id=article_id)
        save("espn_sp.json", lambda: parse_sp(get(url, ecfg).json(), reg, ecfg.get("sp_name_overrides") or {}))
    else:
        log.warning("No ESPN SP+ article configured for %s (config espn.sp_article_id); using CFBD's SP+.", season)
    save("espn_fpi.json", lambda: parse_fpi(get(ecfg["fpi_url"], ecfg).json(), reg))
    save("espn_polls.json", polls)
    # The bracket is announced on Selection Day (early December).
    if ecfg.get("postseason_url") and (today or datetime.now(timezone.utc)).month in (12, 1):
        try:
            field = parse_playoff(get(ecfg["postseason_url"], ecfg).json(), reg)
        except ValueError as e:
            log.info("ESPN playoff field: %s", e)
        else:
            save("espn_playoff.json", lambda: field)
    return saved
