"""Round-by-round odds from site/sim.js bracket(): exact, every path counted."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="needs node")


def bracket(ratings: list[float], hfa: float = 0.0) -> dict:
    script = f"""
      const sim = require({json.dumps(str(ROOT / 'site/sim.js'))});
      const r = {json.dumps(ratings)};
      const b = sim.bracket(r.map((_, i) => i), (id) => r[id], {{k: 1, sigma: 16, hfa: {hfa}}});
      console.log(JSON.stringify({{advance: [...b.advance], title: b.titleOdds}}));
    """
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_each_round_has_the_right_number_of_teams():
    b = bracket([30, 28, 26, 25, 24, 22, 21, 20, 19, 18, 15, 10], hfa=2.7)
    cols = list(zip(*[a for _, a in b["advance"]]))
    assert [round(sum(c), 9) for c in cols] == [8, 4, 2, 1]
    for _, a in b["advance"]:
        assert a == sorted(a, reverse=True)          # can't reach a later round more often than an earlier one
    assert dict(b["title"]) == {i: a[3] for i, a in b["advance"]}


def test_equal_teams_without_home_field_are_coin_flips():
    adv = dict(bracket([20] * 12)["advance"])
    assert adv[0][:2] == pytest.approx([1, 0.5])                  # bye, then a 50/50 quarterfinal
    assert adv[11][0] == pytest.approx(0.5)
    assert adv[0][3] == pytest.approx(1 / 8)         # three wins at 50% each
    assert adv[11][3] == pytest.approx(1 / 16)       # four wins at 50% each
