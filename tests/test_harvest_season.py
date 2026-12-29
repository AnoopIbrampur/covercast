from __future__ import annotations

import numpy as np
import pytest

from covercast.harvest.season import (
    CREWS, LEAD_WEEKS, ContractCosts, _filled, _shift, cheapest, compare, decisions, past_seasons, scenarios, season_change, season_cost, window,
)

from .harvest_synth import make

C = ContractCosts(wage=20, hours=40, up_front=1000, guarantee=0.75, under_multiplier=2)


def test_season_cost_by_hand():
    # 10 workers, two weeks needing 10 then 2. Worked 12 worker-weeks, guaranteed 0.75 * 20 = 15.
    assert season_cost(10, np.array([10, 2]), C)[0] == 10 * 1000 + 800 * 15
    # 5 workers: worked 5 + 2 = 7, guarantee 7.5, short 5 worker-weeks at double pay.
    assert season_cost(5, np.array([10, 2]), C)[0] == 5 * 1000 + 800 * 7.5 + 2 * 800 * 5


def test_no_guarantee_and_no_up_front_cost_means_hire_to_the_peak():
    free = ContractCosts(up_front=0, guarantee=0)
    assert cheapest(np.array([[20, 60, 90, 40]]), free) == 90


def test_dearer_workers_or_a_shorter_peak_means_fewer():
    need = np.concatenate([np.full(10, 40.0), np.full(2, 100.0), np.full(10, 40.0)])[None]
    assert cheapest(need, ContractCosts()) < 100
    assert cheapest(need, ContractCosts(up_front=9000)) <= cheapest(need, ContractCosts(up_front=0))


def test_batched_cost_matches_one_at_a_time():
    sc = np.random.default_rng(0).uniform(0, 120, (5, 12))
    batched = season_cost(CREWS, sc, C)
    assert np.allclose(batched[3], season_cost(CREWS, sc[3], C))


def test_season_change_and_shift():
    x = np.array([0, 0, 10, 20, 10, 0, 0, 0], float)
    r, d = season_change(x, 1.5 * _shift(x, 2))
    assert np.isclose(r, 1.5) and d == 2
    assert season_change(x, x * 0) is None
    assert len(scenarios([x, x], [(1.0, 0), (1.2, 1), (0.8, -1), (1.0, 0)])) == 8


def test_window_found_once_a_year_and_ten_weeks_ahead():
    v = np.zeros(52 * 4)
    for y in range(4):
        v[y * 52 + 20 : y * 52 + 32] = 50
    hits = [(t, w) for t in range(60, 150) if (w := window(v[: t + 1], t))]
    assert 1 <= len(hits) <= 3
    for t, (start, weeks) in hits:
        assert start - t == LEAD_WEEKS and 10 <= weeks <= 14


@pytest.fixture(scope="module")
def panel():
    return make(n_series=12, n_weeks=52 * 6)


def test_decisions_ignore_the_future(panel):
    d = decisions(panel, ContractCosts())
    t = int(d["t"].median())
    fake = make(n_series=12, n_weeks=52 * 6)
    fake.prints[:, t + 1 :] = np.random.default_rng(3).uniform(1, 5000, fake.prints[:, t + 1 :].shape)
    f = decisions(fake, ContractCosts())
    key = ["s", "t", "method"]
    a = d[(d["t"] <= t) & (d["method"] != "hindsight")].set_index(key)["crew"]
    b = f[(f["t"] <= t) & (f["method"] != "hindsight")].set_index(key)["crew"]
    assert len(a) > 20 and a.equals(b)


def test_hindsight_is_never_beaten(panel):
    d = decisions(panel, ContractCosts()).pivot_table(index=["s", "start"], columns="method", values="cost")
    assert (d.drop(columns="hindsight").min(axis=1) >= d["hindsight"] - 1e-6).all()
    out = compare(decisions(panel, ContractCosts()), "hindsight", "last_peak")
    assert out["diff"] <= 0


def test_a_missing_report_is_bridged_but_an_unexplained_gap_stays_unknown():
    v = np.array([4, np.nan, np.nan, 10, 8, np.nan, np.nan, np.nan, np.nan, 6, np.nan])
    f = _filled(v)
    assert f[:5].tolist() == [4, 6, 8, 10, 8] and np.isnan(f[5:9]).all() and np.isnan(f[10])


def test_seasons_with_unknown_weeks_are_not_history():
    v = np.ones(200)
    assert len(past_seasons(v, 190, 10, 185)) == 3
    v[190 - 52 + 3] = np.nan
    assert len(past_seasons(v, 190, 10, 185)) == 2
