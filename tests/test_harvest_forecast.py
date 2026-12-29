from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from covercast.harvest import forecast as F
from covercast.harvest.crew import CrewCosts
from covercast.harvest.panel import Panel

from .harvest_synth import make

COSTS = CrewCosts()
SMALL = dict(n_series=14, n_weeks=52 * 5)
FAST = {**F.PARAMS, "max_iter": 15}


@pytest.fixture(scope="module")
def panel():
    return make(**SMALL)


@pytest.fixture(scope="module")
def data(panel):
    return F.dataset(panel)


def scramble_after(panel, t, rng):
    p = make(**SMALL)
    p.prints[:, t + 1 :] = rng.uniform(1, 5000, p.prints[:, t + 1 :].shape)
    p.calls[:, t + 1 :] = 1
    return p


def test_features_ignore_everything_after_the_report(panel):
    t = 200
    fake = scramble_after(panel, t, np.random.default_rng(1))
    pd.testing.assert_frame_equal(F.features_at(panel, t), F.features_at(fake, t))


def test_forecasts_ignore_everything_after_the_report(panel, data):
    # End to end, training included: rewriting the future may not move today's forecast.
    t = 200
    day = panel.weeks[t]
    span = (str(day.date()), str((day + pd.Timedelta(days=7)).date()))
    fake = F.dataset(scramble_after(panel, t, np.random.default_rng(2)))
    a = F.walk_forward(data, *span, COSTS, params=FAST)
    b = F.walk_forward(fake, *span, COSTS, params=FAST)
    assert len(a) and np.array_equal(a["model"], b["model"]) and np.array_equal(a["usda_call"], b["usda_call"])


def test_growth_round_trip(data):
    d = data.dropna(subset=["y"])
    assert np.allclose(F.crew_from_growth(d, d["y"], COSTS), F.needed(d, COSTS))


def test_last_year_change_reads_the_right_weeks(panel):
    t, k = 200, panel.known(200)
    f = F.features_at(panel, t)
    r = f[f["h"] == 3].iloc[0]
    s = int(r["s"])
    assert np.isclose(r["ly_change"], np.log(k[s, t + 3 - 52] + F.EPS) - np.log(k[s, t - 52] + F.EPS), equal_nan=True)


def test_scoring_is_paired_and_month_bootstrap_runs(data):
    pred = F.walk_forward(data, "2021-06-01", "2023-06-01", COSTS, params=FAST, refit_weeks=26)
    sc = F.score(pred, ["last_week", "model"], "2022-06-01", COSTS)
    n = sc.groupby("method").size()
    assert n["last_week"] == n["model"] > 0
    assert set(sc["h"]) == set(F.SCORED)
    out = F.compare(sc, "model", "last_week")
    assert out["ci"][0] <= out["diff"] <= out["ci"][1]
    # Seasons in the made-up data repeat, so a model that knows last year must beat "same as last week".
    assert out["diff"] < 0


def _paper(**over):
    f = pd.DataFrame({"h": [2], "call": [0.0], "ly_change": [0.0], "y": [0.0], "v0": [100.0], "peak": [1000.0]}).assign(**over)
    return np.exp(F.paper_rules(f, f).iloc[0])


def test_paper_rules_survive_the_edges_of_a_season():
    assert np.isclose(_paper(ly_change=np.log(3.0))["blend"], 2.0)
    # Last year had already ended two weeks on: the average rule still keeps half the crew.
    ended = _paper(ly_change=np.log(0.5 / 100.5))
    assert ended["last_year_change"] < 0.01 and np.isclose(ended["blend"], 0.5, atol=0.01)
    # Last year grew 400-fold from a tiny start: never plan past last year's busiest week.
    boom = _paper(ly_change=6.0)
    assert np.isclose(100.5 * boom["last_year_change"], 1000.5) and boom["blend"] < boom["last_year_change"]
    assert _paper(ly_change=np.nan)["last_year_change"] == 1


def test_no_growth_rate_is_taken_from_a_week_without_harvest():
    v = np.full(130, 50.0)
    v[60:70] = 0.0
    prints = np.full((1, 130, 3), np.nan)
    prints[0, :, 0] = v
    weeks = pd.date_range("2019-01-05", periods=130, freq="7D")
    p = Panel(pd.DataFrame({"commodity": ["CELERY"], "district": ["X"]}), weeks, prints, np.zeros((1, 130)),
              weeks.to_numpy(), np.zeros((1, 130), bool))
    f = F.features_at(p, 67 + 52).set_index("h")
    assert np.isnan(f.loc[3, "ly_change"]) and f.loc[3, "level_ly"] < -4
    p.ended[0, 125] = True
    assert F.features_at(p, 125).empty and not F.features_at(p, 124).empty
