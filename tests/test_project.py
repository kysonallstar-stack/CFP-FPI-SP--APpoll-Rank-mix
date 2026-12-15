"""The projection model (src/project.py), its live wrapper (src/live.py) and the
lenses built on it (src/lenses.py)."""
import pytest

from src import lenses, live
from src.project import FCS, fit_ratings, stretch

P = {"hfa": 2.0, "cap": 40, "prior_games": 6, "eff_weight": 0.5, "eff_scale": 52.0,
     "fcs_prior": -25.0, "resid_sd": 16.0}


def g(i, home, away, hp, ap, neutral=True, week=1):
    return {"id": i, "week": week, "home": home, "away": away, "hp": hp, "ap": ap, "neutral": neutral}


def test_no_games_means_the_projection_unchanged():
    r, info = fit_ratings([], [1, 2], {1: 10.0, 2: -5.0}, P, details=True)
    assert r[1] == pytest.approx(10.0) and r[2] == pytest.approx(-5.0)
    assert info[1]["share"] == pytest.approx(1.0)


def test_results_pull_ratings_away_from_the_projection_and_the_share_fades():
    games = [g(i, 2, 1, 21, 0, week=i) for i in range(1, 7)]        # team 2 beats team 1 by 21, six times
    r, info = fit_ratings(games, [1, 2], {1: 10.0, 2: -5.0}, P, details=True)
    assert r[2] > r[1]
    # 6 games, no efficiency data: evidence 6 vs a prior worth 6 -> half preseason.
    assert info[2]["share"] == pytest.approx(0.5)
    assert info[2]["sd"] < fit_ratings([], [1, 2], {1: 0, 2: 0}, P, details=True)[1][2]["sd"]


def test_efficiency_counts_as_extra_evidence_and_home_field_is_removed():
    games = [g(1, 1, 2, 10, 7, neutral=False)]
    base = fit_ratings(games, [1, 2], None, P, prior_games=0.01)
    assert base[1] - base[2] == pytest.approx(1.0, abs=0.05)          # 3-point win minus 2 of home field
    eff = {1: 0.2}                                                  # 0.2 * 52 = 10.4 points, minus home field
    both = fit_ratings(games, [1, 2], None, P, eff, prior_games=0.01)
    assert both[1] - both[2] == pytest.approx((1.0 + 0.5 * 8.4) / 1.5, abs=0.05)


def test_fcs_opponents_share_one_rating():
    r = fit_ratings([g(1, 1, FCS, 50, 0)], [1], {1: 0.0}, P)
    assert FCS in r and r[FCS] < -20


def test_stretch_spreads_around_the_fbs_average():
    s = stretch({1: 10.0, 2: 0.0, 3: -10.0}, [1, 2, 3], 1.5)
    assert s == {1: 15.0, 2: 0.0, 3: -15.0}


def test_efficiency_rows_map_to_the_home_side():
    games = [{"id": 7, "home_name": "Alpha"}]
    rows = [{"gameId": 7, "team": "Beta", "offense": {"overall": 0.1}, "defense": {"overall": 0.3}},
            {"gameId": 7, "team": "Alpha", "offense": {"overall": 0.3}, "defense": {"overall": 0.1}}]
    assert live.efficiency(games, rows) == {7: pytest.approx(0.2)}
    assert live.efficiency(games, rows[:1]) == {7: pytest.approx(0.2)}   # away row alone, sign flipped


# ---------- lenses ----------------------------------------------------------

def week(games, teams=(1, 2, 3, 4)):
    return {"teams": [{"id": t, "conference": "X"} for t in teams],
            "games_completed": [{"home_id": h, "away_id": a, "home_points": hp, "away_points": ap,
                                 "neutral": True, "home_fbs": True, "away_fbs": True, "notes": n}
                                for h, a, hp, ap, n in games]}


def test_strength_of_record_rewards_beating_good_teams():
    # Team 1 beat the two best teams; team 4 beat the two worst. Same 2-0 record.
    results = {"1": 10.0, "2": 20.0, "3": 15.0, "4": 0.0, "5": -10.0, "6": -15.0}
    wd = week([(1, 2, 30, 20, ""), (1, 3, 30, 20, ""), (4, 5, 30, 20, ""), (4, 6, 30, 20, "")],
              teams=(1, 2, 3, 4, 5, 6))
    sor = lenses.strength_of_record(wd, results, -30.0, 2.0, 16.0, bench_rank=2)
    assert sor[1]["p"] < sor[4]["p"]
    assert sor[4]["bench"] > sor[1]["bench"]       # the benchmark team expects more wins vs the easy schedule


def test_champions_are_actual_once_the_title_game_is_played():
    wd = week([(1, 2, 10, 20, "Big Conf Championship")])
    assert lenses.champions(wd, {1: 0.9, 2: 0.1}) == {2}
    assert lenses.champions(week([]), {1: 0.9, 2: 0.1}) == {1}


def test_rank_ranges_are_tight_when_certain_and_wide_when_not():
    rr = lenses.rank_ranges({1: 30.0, 2: 0.0, 3: 0.5, 4: -30.0}, {1: 0.1, 2: 5.0, 3: 5.0, 4: 0.1})
    assert rr[1] == (1, 1) and rr[4] == (4, 4)
    assert rr[2] == (2, 3) and rr[3] == (2, 3)


def test_scorecard_scores_each_source_only_where_it_had_a_say():
    games = [{"week": 1, "actual": 7, "pred": 3.0, "line": -2.0, "ap": 1},
             {"week": 1, "actual": -3, "pred": 1.0, "line": None, "ap": None},
             {"week": 2, "actual": 10, "pred": 4.0, "line": 6.0, "ap": -1}]
    c = lenses.scorecard(games)["total"]
    assert (c["games"], c["right"]) == (3, 2)
    assert (c["vegas_games"], c["vegas_right"]) == (2, 1)
    assert (c["ap_games"], c["ap_right"], c["model_on_ap_right"]) == (2, 1, 2)
    assert c["abs"] == pytest.approx(4 + 4 + 6)
