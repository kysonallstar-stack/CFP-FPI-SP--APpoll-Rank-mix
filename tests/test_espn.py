import json

import pytest

from src import espn
from src.normalize import build_week
from src.teams import TeamRegistry

TEAMS = [
    {"id": 1, "school": "Kansas State", "alternateNames": ["KSU"], "conference": "Big 12"},
    {"id": 2, "school": "Kennesaw State", "alternateNames": [], "conference": "Conference USA"},
    {"id": 3, "school": "Ohio State", "alternateNames": [], "conference": "Big Ten"},
]
def article(rows):
    return {"headlines": [{"lastModified": "2026-10-04T15:09:21Z", "inlines": [
        {"moduleType": "photo", "json": {}},
        {"moduleType": "table", "json": {"header": ["Team", "Rating", "Offense"], "body": rows}},
        {"moduleType": "table", "json": {"header": ["Team", "Resume"], "body": [["1. Ohio St. (4-1)", "99.9"]]}},
    ]}]}


ROWS = [["1. Ohio St. (4-1)", "30.3", "42.0 (3)"], ["2. Kansas St. (3-1)", "13.8", "30.0 (40)"],
        ["3. KSU (1-3)", "-11.5", "20.0 (100)"]]
SP_PAGE = article(ROWS)
OVERRIDES = {"KSU": "Kennesaw State"}


def reg():
    return TeamRegistry(TEAMS)


def test_sp_table_parses_first_table_only_with_overrides():
    out = espn.parse_sp(SP_PAGE, reg(), OVERRIDES)
    assert out["modified"] == "2026-10-04T15:09:21Z"
    assert {t["id"]: t["rating"] for t in out["teams"]} == {3: 30.3, 1: 13.8, 2: -11.5}   # not the 99.9 table


def test_sp_table_rejected_when_a_name_lands_on_the_wrong_team():
    # Without the override, "KSU" matches Kansas State a second time: refuse the whole table.
    with pytest.raises(ValueError, match="duplicate"):
        espn.parse_sp(SP_PAGE, reg(), {})


def test_sp_table_rejected_when_a_team_is_missing():
    with pytest.raises(ValueError, match="missing"):
        espn.parse_sp(article(ROWS[:2]), reg(), OVERRIDES)
    with pytest.raises(ValueError, match="no Team/Rating table"):
        espn.parse_sp({"headlines": [{"inlines": []}]}, reg(), OVERRIDES)


def team(tid):
    return {"team": {"id": str(tid)}}


def test_polls_include_others_receiving_votes_as_unranked():
    data = {"rankings": [
        {"type": "ap", "occurrence": {"number": 6}, "lastUpdated": "x",
         "ranks": [{**team(3), "current": 1, "points": 1500.0, "firstPlaceVotes": 60}],
         "others": [{**team(1), "current": 0, "points": 12.0}, {**team(999), "current": 0, "points": 5.0}]},
        {"type": "usa", "occurrence": {"number": 6}, "ranks": [{**team(3), "current": 1, "points": 1.0}]},
    ]}
    out = espn.parse_polls(data, reg())
    assert out["ap_week"] == 6 and "cfp" not in out
    assert out["ap"] == [{"id": 3, "rank": 1, "points": 1500.0, "first_place_votes": 60},
                         {"id": 1, "rank": None, "points": 12.0, "first_place_votes": None}]   # 999 isn't FBS


def test_fpi_requires_every_team():
    data = {"lastUpdated": "t", "categories": [{"name": "fpi", "names": ["fpi", "fpirank"]}],
            "teams": [{**team(i), "categories": [{"name": "fpi", "values": [10.0 - i, i]}]} for i in (1, 2, 3)]}
    assert {t["id"]: t["fpi"] for t in espn.parse_fpi(data, reg())["teams"]} == {1: 9.0, 2: 8.0, 3: 7.0}
    data["teams"].pop()
    with pytest.raises(ValueError):
        espn.parse_fpi(data, reg())


class Resp:
    def __init__(self, payload):
        self.payload = payload
        self.text = payload if isinstance(payload, str) else ""

    def json(self):
        return self.payload


CFG = {"espn": {"user_agent": "t", "rankings_url": "R", "fpi_url": "F", "article_url": "S{id}",
                "sp_article_id": {2026: 7}, "sp_name_overrides": OVERRIDES},
       "polls": {"ap": "AP Top 25", "cfp": "Playoff Committee Rankings"}}


def test_snapshot_survives_failures_and_normalize_prefers_espn(tmp_path):
    fpi = {"lastUpdated": "t", "categories": [{"name": "fpi", "names": ["fpi"]}],
           "teams": [{**team(i), "categories": [{"name": "fpi", "values": [10.0 - i]}]} for i in (1, 2, 3)]}

    def get(url, ecfg):
        if url == "S7":
            return Resp(SP_PAGE)
        if url == "F":
            return Resp(fpi)
        raise RuntimeError("ESPN rankings are down")          # polls fail: must not stop anything

    wdir = tmp_path / "2026" / "week_1"
    wdir.mkdir(parents=True)
    (wdir / "sp.json").write_text(json.dumps([{"team": "Ohio State", "rating": 1.0}]))     # stale CFBD copy
    (wdir / "polls.json").write_text(json.dumps([{"poll": "AP Top 25", "ranks": [
        {"rank": 1, "teamId": 3, "school": "Ohio State", "points": 100}]}]))
    (wdir / "games.json").write_text("[]")
    saved = espn.snapshot(2026, tmp_path, 1, reg(), CFG, get=get)
    assert saved == ["espn_sp.json", "espn_fpi.json"]

    out = build_week(tmp_path / "2026", 1, reg(), CFG)
    assert out["origins"] == {"sp": "espn", "fpi": "espn", "ap": "cfbd"}     # ESPN where it worked, CFBD where not
    assert out["ratings"]["sp"]["3"] == 30.3 and out["polls"]["ap"][0]["points"] == 100


def test_poll_for_the_wrong_week_is_ignored(tmp_path):
    polls = {"rankings": [{"type": "ap", "occurrence": {"number": 6}, "ranks": [{**team(3), "current": 1, "points": 9.0}]}]}
    get = lambda url, ecfg: Resp(polls)
    cfg = {"espn": {**CFG["espn"], "sp_article_id": {}}}
    assert "espn_polls.json" in espn.snapshot(2026, tmp_path, 5, reg(), cfg, get=get)       # week 6 poll follows week 5
    assert "espn_polls.json" not in espn.snapshot(2026, tmp_path, 6, reg(), cfg, get=get)   # not out yet for week 6


def test_snapshot_is_not_rewritten_when_only_timestamps_change(tmp_path):
    def fpi(stamp):
        return {"lastUpdated": stamp, "categories": [{"name": "fpi", "names": ["fpi"]}],
                "teams": [{**team(i), "categories": [{"name": "fpi", "values": [10.0 - i]}]} for i in (1, 2, 3)]}
    cfg = {"espn": {**CFG["espn"], "sp_article_id": {}}}
    feed = {"F": fpi("monday")}
    get = lambda url, ecfg: Resp(feed[url])                    # "R" (polls) raises KeyError: skipped
    espn.snapshot(2026, tmp_path, 1, reg(), cfg, get=get)
    path = tmp_path / "2026" / "week_1" / "espn_fpi.json"
    first = path.read_text()

    feed["F"] = fpi("tuesday")                                 # same numbers, new timestamp
    espn.snapshot(2026, tmp_path, 1, reg(), cfg, get=get)
    assert path.read_text() == first

    feed["F"]["teams"][0]["categories"][0]["values"] = [5.5]   # a real change
    espn.snapshot(2026, tmp_path, 1, reg(), cfg, get=get)
    assert json.loads(path.read_text())["teams"][0]["fpi"] == 5.5


def test_sp_table_skips_a_few_unknown_names_and_normalize_fills_them_from_cfbd(tmp_path):
    # 2026: one new abbreviation ("N. Mex. St.") used to throw away the whole table.
    rows = [ROWS[0], ["2. Kan. Stte (3-1)", "13.8", "30.0 (40)"], ROWS[2]]
    out = espn.parse_sp(article(rows), reg(), OVERRIDES)
    assert out["skipped"] == ["Kan. Stte"] and {t["id"] for t in out["teams"]} == {2, 3}

    wdir = tmp_path / "2026" / "week_1"
    wdir.mkdir(parents=True)
    (wdir / "espn_sp.json").write_text(json.dumps(out))
    (wdir / "sp.json").write_text(json.dumps([{"team": "Kansas State", "rating": 12.0},
                                              {"team": "Ohio State", "rating": 1.0}]))
    (wdir / "games.json").write_text("[]")
    week = build_week(tmp_path / "2026", 1, reg(), CFG)
    assert week["ratings"]["sp"] == {"1": 12.0, "2": -11.5, "3": 30.3}     # ESPN where it has the team
    assert week["origins"]["sp"] == "espn" and week["sp_skipped"] == ["Kan. Stte"]


def test_sp_table_rejected_when_too_many_names_are_unknown(monkeypatch):
    monkeypatch.setattr(espn, "MAX_SP_SKIPPED", 1)
    rows = [ROWS[0], ["2. Kan. Stte (3-1)", "13.8", "x"], ["3. Kenn. Stte (1-3)", "-11.5", "x"]]
    with pytest.raises(ValueError, match="unknown names"):
        espn.parse_sp(article(rows), reg(), OVERRIDES)


def test_2026_sp_abbreviations_match():
    teams = TEAMS + [{"id": 55, "school": "Jacksonville State"}, {"id": 166, "school": "New Mexico State"},
                     {"id": 167, "school": "New Mexico"}]
    from pathlib import Path
    r = TeamRegistry.from_files(teams, Path(__file__).parent.parent / "config/team_aliases.yaml")
    assert r.match("J'ville St.") == 55 and r.match("N. Mex. St.") == 166


def game(note, *ids):
    return {"competitions": [{"notes": [{"headline": note}],
                              "competitors": [{"team": {"id": str(i)}} for i in ids]}]}


def test_playoff_field_read_from_postseason_schedule():
    data = {"events": [game("College Football Playoff First Round Game", 1, 2),
                       game("College Football Playoff Quarterfinal at the Rose Bowl", 3, -1),   # bye team vs TBD
                       game("Las Vegas Bowl", 1, 3),
                       game("College Football Playoff Semifinal at the Orange Bowl", -1, -1)]}
    assert espn.parse_playoff(data, reg()) == {"teams": [1, 2, 3]}
    with pytest.raises(ValueError, match="not announced"):
        espn.parse_playoff({"events": [game("College Football Playoff First Round Game", -1, -1)]}, reg())


def test_playoff_field_only_fetched_in_december_and_january(tmp_path):
    from datetime import datetime
    calls = []
    def get(url, ecfg):
        calls.append(url)
        if url == "P":
            return Resp({"events": [game("College Football Playoff First Round Game", 1, 2)]})
        raise RuntimeError("down")
    cfg = {"espn": {**CFG["espn"], "sp_article_id": {}, "postseason_url": "P"}}
    assert "espn_playoff.json" not in espn.snapshot(2026, tmp_path, 9, reg(), cfg, get=get, today=datetime(2026, 11, 1))
    assert "P" not in calls
    assert "espn_playoff.json" in espn.snapshot(2026, tmp_path, 14, reg(), cfg, get=get, today=datetime(2026, 12, 7))
