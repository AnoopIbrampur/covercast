from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from covercast.harvest import forecast as F
from covercast.harvest.crew import CrewCosts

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


def test_blend_is_the_average_of_the_two_crews_even_when_last_year_had_ended():
    f = pd.DataFrame({"h": [2, 2], "call": [0.0, 0.0], "ly_change": [np.log(3.0), -6.0], "y": [0.0, 0.0]})
    blend = np.exp(F.paper_rules(f, f)["blend"])
    assert np.allclose(blend, [2.0, 0.5], atol=0.01)
