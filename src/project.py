"""The projection model: a preseason projection, updated with every game.

Each team has one number, its rating: points better than an average FBS team
on a neutral field. A - B + home field = predicted margin.

In-season (fit_ratings):
    Every game gives two noisy looks at (rating_home - rating_away):
      margin      the final margin (capped, home field removed)
      efficiency  net points added per play (offense minus defense, garbage time
                  removed) times a plays-per-game factor, so it's in points too.
                  It's steadier than the score: fewer bounces and turnovers.
    Ratings are the weighted least-squares fit to all of them, with every team
    pulled toward its preseason projection by `prior_games` games' worth of
    weight. That pull is the whole update rule: after n games a team's rating
    is roughly prior_games / (prior_games + n) preseason.

Preseason (preseason_features / fit_preseason):
    Next season's rating from last season's and the one before, returning
    production, recruiting, roster talent, transfers and coaching changes.
    Fit on past seasons by least squares.

Results only ("best so far"): the same in-season fit with a weak pull toward
average instead of the projection. No preseason information.
"""
import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np

FCS = "FCS"            # every non-FBS team shares one rating


# ---------- data --------------------------------------------------------------

class Season:
    """One season of history (data/history/<season>/), keyed by CFBD team id."""

    def __init__(self, root: Path, season: int):
        self.season = season
        d = root / str(season)
        load = lambda n: json.loads((d / f"{n}.json").read_text()) if (d / f"{n}.json").exists() else []
        teams = load("teams_fbs")
        self.fbs = [t["id"] for t in teams]
        self.info = {t["id"]: t for t in teams}
        self.by_name = {t["school"]: t["id"] for t in teams}
        self.conf = {t["id"]: t.get("conference") for t in teams}
        fbs = set(self.fbs)

        # Games: completed, at least one FBS team. Postseason weeks come after the
        # regular season (week 1 of the postseason = last regular week + 1).
        raw = [g for g in load("games") if g.get("completed") and g.get("homePoints") is not None
               and (g["homeId"] in fbs or g["awayId"] in fbs)]
        last_reg = max((g["week"] for g in raw if g["seasonType"] == "regular"), default=0)
        self.games = []
        for g in raw:
            post = g["seasonType"] != "regular"
            self.games.append({
                "id": g["id"], "week": g["week"] + (last_reg if post else 0), "post": post,
                "home": g["homeId"] if g["homeId"] in fbs else FCS,
                "away": g["awayId"] if g["awayId"] in fbs else FCS,
                "hp": g["homePoints"], "ap": g["awayPoints"], "neutral": bool(g.get("neutralSite")),
                "home_name": g["homeTeam"], "away_name": g["awayTeam"],
                # Known before kickoff: CFBD's Elo. Known after: its post-game win
                # probability (how likely the home team was to win given the box score).
                "elo_h": g.get("homePregameElo"), "elo_a": g.get("awayPregameElo"),
                "pwp": g.get("homePostgameWinProbability"), "date": (g.get("startDate") or "")[:10],
            })
        self.games.sort(key=lambda g: (g["week"], g["id"]))
        self.last_regular_week = last_reg

        # Net efficiency per game, from the home side: (home off - home def) PPA per play.
        by_game = {g["id"]: g for g in self.games}
        self.eff, self.eff_split = {}, {}
        for r in load("ppa_games"):
            g = by_game.get(r["gameId"])
            off, dfn = (r.get("offense") or {}).get("overall"), (r.get("defense") or {}).get("overall")
            if g is None or off is None or dfn is None or g["id"] in self.eff and r["team"] != g["home_name"]:
                continue
            net = off - dfn
            sign = 1 if r["team"] == g["home_name"] else -1
            self.eff[g["id"]] = sign * net
            o, df = r.get("offense") or {}, r.get("defense") or {}
            if None not in (o.get("passing"), df.get("passing"), o.get("rushing"), df.get("rushing")):
                self.eff_split[g["id"]] = (sign * (o["passing"] - df["passing"]), sign * (o["rushing"] - df["rushing"]))

        # Closing lines: median spread across books, as a predicted home margin.
        self.line, self.line_open = {}, {}
        for l in load("lines"):
            spreads = [x["spread"] for x in l.get("lines") or [] if x.get("spread") is not None]
            if spreads:
                self.line[l["id"]] = -float(np.median(spreads))
            opens = [x["spreadOpen"] for x in l.get("lines") or [] if x.get("spreadOpen") is not None]
            if opens:
                self.line_open[l["id"]] = -float(np.median(opens))

        self.returning = {self.by_name[r["team"]]: r for r in load("returning") if r["team"] in self.by_name}
        self.talent = {self.by_name[r["team"]]: float(r["talent"]) for r in load("talent") if r["team"] in self.by_name}
        self.recruiting = {self.by_name[r["team"]]: float(r["points"]) for r in load("recruiting") if r["team"] in self.by_name}
        self.portal = load("portal")
        self.coaches = load("coaches")
        self.rankings = load("rankings")
        self.sp = {self.by_name[r["team"]]: r["rating"] for r in load("sp") if r["team"] in self.by_name and r.get("rating") is not None}

    def head_coach(self) -> dict[int, str]:
        """team id -> the coach who coached the most games that season."""
        best = {}
        for c in self.coaches:
            for s in c.get("seasons") or []:
                t = self.by_name.get(s["school"])
                if t is None or s["year"] != self.season:
                    continue
                games = s.get("games") or 0
                if t not in best or games > best[t][0]:
                    best[t] = (games, f'{c["firstName"]} {c["lastName"]}')
        return {t: name for t, (_, name) in best.items()}

    def first_coach(self) -> dict[int, str]:
        """team id -> the coach listed for the start of the season (earliest hire date)."""
        first = {}
        for c in self.coaches:
            for s in c.get("seasons") or []:
                t = self.by_name.get(s["school"])
                if t is None or s["year"] != self.season:
                    continue
                key = c.get("hireDate") or ""
                if t not in first or key < first[t][0]:
                    first[t] = (key, f'{c["firstName"]} {c["lastName"]}')
        return {t: name for t, (_, name) in first.items()}


@lru_cache(maxsize=None)
def load_season(root: str, season: int) -> Season:
    return Season(Path(root), season)


# ---------- in-season fit ------------------------------------------------------

def fit_ratings(games: list[dict], teams: list, prior: dict | None, p: dict,
                eff: dict | None = None, *, prior_games: float | None = None, cap: float | None = None,
                details: bool = False, now: int | None = None, prior_scale: dict | None = None) -> dict:
    """Weighted least squares, ridge-pulled toward `prior` (average if None).

    Each margin counts with weight 1, each efficiency look with p["eff_weight"].
    The pull toward the prior is p["prior_games"] margins' worth (overridable).
    A team with no games keeps its prior. Returns {team: rating} including FCS.

    details=True returns (ratings, info) where info[team] has
      evidence   how many margins' worth of games went into the rating
      share      the preseason projection's share of it: prior_games / (prior_games + evidence)
      sd         the rating's uncertainty in points, per p["resid_sd"] of noise per margin
    """
    prior_games = p["prior_games"] if prior_games is None else prior_games
    cap = p["cap"] if cap is None else cap
    hfa, ew, k = p["hfa"], p["eff_weight"], p["eff_scale"]
    ids = list(teams) + [FCS]
    idx = {t: i for i, t in enumerate(ids)}
    n = len(ids)
    A = np.zeros((n, n))
    b = np.zeros(n)
    m0 = np.array([(prior or {}).get(t, 0.0) for t in ids])
    if prior and FCS not in prior:
        m0[idx[FCS]] = p["fcs_prior"]

    def add(h, a, y, w):          # observation y ~ r_h - r_a, weight w
        A[h, h] += w; A[a, a] += w; A[h, a] -= w; A[a, h] -= w
        b[h] += w * y; b[a] -= w * y

    # Optional knobs (experiments; all off by default):
    #   decay       half-life in weeks: older games count less (needs `now`)
    #   tail        slope of the margin beyond the cap (0 = hard cap)
    #   wp_weight   weight of CFBD's post-game win probability, as points
    #   fcs_weight  weight of games against FCS teams
    decay, tail = p.get("decay"), p.get("tail", 0.0)
    wpw, fcsw = p.get("wp_weight", 0.0), p.get("fcs_weight", 1.0)
    for g in games:
        h, a = idx.get(g["home"]), idx.get(g["away"])
        if h is None or a is None or h == a:
            continue
        edge = 0.0 if g["neutral"] else hfa
        w = 0.5 ** ((now - g["week"]) / decay) if decay and now is not None else 1.0
        if FCS in (g["home"], g["away"]):
            w *= fcsw
        m = g["hp"] - g["ap"]
        m = float(np.clip(m, -cap, cap)) + tail * (m - np.clip(m, -cap, cap))
        add(h, a, m - edge, w)
        if ew and eff and g["id"] in eff:
            add(h, a, k * eff[g["id"]] - edge, ew * w)
        if wpw and g.get("pwp") is not None:
            z = _probit(min(max(g["pwp"], 0.01), 0.99))
            add(h, a, p.get("resid_sd", 16.0) * z - edge, wpw * w)
    lam = np.full(n, float(prior_games))
    if prior_scale:
        lam *= np.array([prior_scale.get(t, 1.0) for t in ids])
    M = A + np.diag(lam)
    r = np.linalg.solve(M, b + lam * m0)
    ratings = {t: float(r[i]) for t, i in idx.items()}
    if not details:
        return ratings
    var = np.diag(np.linalg.inv(M)) * p.get("resid_sd", 16.0) ** 2
    info = {t: {"evidence": float(A[i, i]), "share": float(lam[i] / (lam[i] + A[i, i])),
                "sd": float(np.sqrt(var[i]))} for t, i in idx.items()}
    return ratings, info


def _probit(x: float) -> float:
    """Inverse standard normal CDF."""
    from statistics import NormalDist
    return NormalDist().inv_cdf(x)


def stretch(prior: dict, teams: list, factor: float) -> dict:
    """Spread projections out around their FBS average by `factor` (see module doc)."""
    m = float(np.mean([prior[t] for t in teams if t in prior]))
    return {t: m + factor * (v - m) for t, v in prior.items()}


def games_played(games: list[dict]) -> dict:
    n = defaultdict(int)
    for g in games:
        n[g["home"]] += 1
        n[g["away"]] += 1
    return n


# ---------- preseason ---------------------------------------------------------

FEATURES = ["prev", "prev2", "prev_x_ret", "ret", "ret_pass", "talent", "recruit", "portal", "new_coach"]


def final_ratings(s: Season, p: dict) -> dict:
    """End-of-season results-only rating (all games incl. bowls): what the
    preseason projection is fit to. Barely pulled toward average, blowouts
    barely capped, so it keeps the real spread between teams."""
    return fit_ratings(s.games, s.fbs, None, {**p, "fcs_weight": 1.0}, s.eff,
                       prior_games=p["target_prior_games"], cap=p["target_cap"])


def _z(d: dict, keys) -> dict:
    vals = np.array([d[k] for k in keys if k in d], dtype=float)
    if len(vals) < 2:
        return {k: 0.0 for k in keys}
    m, sd = vals.mean(), vals.std() or 1.0
    lo = (vals.min() - m) / sd
    return {k: (d[k] - m) / sd if k in d else lo for k in keys}   # missing = worst


def portal_score(s: Season) -> dict:
    """Net incoming transfer value: stars-weighted (2*=0.5 ... 5*=4), in minus out."""
    w = {0: 0.25, 1: 0.25, 2: 0.5, 3: 1.0, 4: 2.0, 5: 4.0}
    net = defaultdict(float)
    for p in s.portal:
        v = w.get(p.get("stars") or 0, 0.25)
        if p.get("destination") in s.by_name:
            net[s.by_name[p["destination"]]] += v
        if p.get("origin") in s.by_name:
            net[s.by_name[p["origin"]]] -= v
    return net


def preseason_features(s: Season, prev: Season, prev2: Season | None, prev_final: dict, prev2_final: dict | None) -> dict:
    """team -> feature vector (dict) for season s, using only what's known before it starts."""
    teams = s.fbs
    talent = _z(s.talent, teams)
    rec = defaultdict(float)                       # last three classes, recent ones count more
    for season, w in ((s, 0.45), (prev, 0.35), (prev2, 0.2)):
        if season is None:
            continue
        z = _z(season.recruiting, teams)
        for t in teams:
            rec[t] += w * z[t]
    portal = portal_score(s)
    pz = _z({t: portal.get(t, 0.0) for t in teams}, teams) if s.portal else {t: 0.0 for t in teams}
    coach_now, coach_prev = s.first_coach(), prev.head_coach()
    lo = min(prev_final[t] for t in prev.fbs) if prev.fbs else -20.0
    out = {}
    for t in teams:
        p1 = prev_final.get(t, lo)          # new to FBS: start near the bottom
        p2 = (prev2_final or {}).get(t, p1)
        ret = s.returning.get(t)
        ret_all = ret["percentPPA"] if ret and ret.get("percentPPA") is not None else 0.5
        ret_pass = ret["percentPassingPPA"] if ret and ret.get("percentPassingPPA") is not None else 0.5
        out[t] = {
            "prev": p1, "prev2": p2,
            "prev_x_ret": p1 * (ret_all - 0.5),        # last year's rating counts more when players return
            "ret": ret_all - 0.5,
            "ret_pass": ret_pass - 0.5,                # QB/passing continuity
            "talent": talent[t], "recruit": rec[t], "portal": pz[t],
            "new_coach": float(t in coach_now and t in coach_prev and coach_now[t] != coach_prev[t]),
        }
    return out


def fit_preseason(rows: list[tuple[dict, float]], features=FEATURES, ridge: float = 1.0) -> np.ndarray:
    """Least squares (lightly ridged) of target on features + intercept."""
    X = np.array([[1.0] + [f[k] for k in features] for f, _ in rows])
    y = np.array([t for _, t in rows])
    pen = ridge * np.eye(X.shape[1]); pen[0, 0] = 0
    return np.linalg.solve(X.T @ X + pen, X.T @ y)


def apply_preseason(coef: np.ndarray, feats: dict, features=FEATURES) -> dict:
    return {t: float(coef[0] + sum(c * f[k] for c, k in zip(coef[1:], features))) for t, f in feats.items()}
