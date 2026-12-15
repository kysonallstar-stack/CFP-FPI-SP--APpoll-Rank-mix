import json

from src import history


class Client:
    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)

    def get(self, endpoint, **p):
        self.calls.append((endpoint, p["year"]))
        if endpoint in self.fail:
            raise RuntimeError("500 Server Error")
        return [{"endpoint": endpoint, "year": p["year"]}]


def test_fetches_every_endpoint_and_skips_cached_files(tmp_path):
    c = Client()
    history.fetch_history(c, tmp_path, [2022])
    assert len(c.calls) == len(history.ENDPOINTS)
    assert json.loads((tmp_path / "2022" / "sp.json").read_text()) == [{"endpoint": "ratings/sp", "year": 2022}]

    c2 = Client()
    history.fetch_history(c2, tmp_path, [2022])
    assert c2.calls == []                       # everything cached
    history.fetch_history(c2, tmp_path, [2022], refresh={2022})
    assert len(c2.calls) == len(history.ENDPOINTS)


def test_one_failing_endpoint_is_recorded_not_fatal(tmp_path):
    m = history.fetch_history(Client(fail={"ppa/games"}), tmp_path, [2023])
    assert m["2023"]["ppa_games"].startswith("error")
    assert (tmp_path / "2023" / "games.json").exists()
    # The retry only asks for what's missing.
    c = Client()
    m = history.fetch_history(c, tmp_path, [2023])
    assert c.calls == [("ppa/games", 2023)]
    assert m["2023"]["ppa_games"]["rows"] == 1


def test_endpoints_before_their_first_season_are_not_requested(tmp_path):
    c = Client()
    m = history.fetch_history(c, tmp_path, [2014])
    assert ("player/portal", 2014) not in c.calls and ("talent", 2014) not in c.calls
    assert m["2014"]["portal"] == "not available"
