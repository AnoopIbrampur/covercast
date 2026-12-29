import json

import numpy as np
import pytest
from .harvest_synth import make

from covercast import site as restaurants
from covercast.config import ROOT
from covercast.harvest import forecast as F
from covercast.harvest import plan as P
from covercast.harvest import site
from covercast.harvest.crew import CrewCosts
from covercast.harvest.panel import Panel
from covercast.harvest.season import ContractCosts

TESTED = {"diff": -5000.0, "pct": -0.2, "ci": [-7000.0, -3000.0], "months_won": 15, "months": 16, "n": 3826}


@pytest.fixture(scope="module")
def panel():
    return make(n_series=6, n_weeks=52 * 5)


@pytest.fixture(scope="module", autouse=True)
def small_models():
    with pytest.MonkeyPatch.context() as m:
        m.setitem(F.PARAMS, "max_iter", 10)
        yield


@pytest.fixture(scope="module")
def picked(panel, small_models):
    t = next(t for t in range(panel.shape[1] - 1, 0, -1) if 0 < len(set(F.features_at(panel, t).get("s", []))) < panel.shape[0])
    T = t + 1
    p = Panel(panel.series, panel.weeks[:T], panel.prints[:, :T], panel.calls[:, :T], panel.report_dates[:T], panel.ended[:, :T])
    return p, site.payload(p, TESTED, 14)


def test_the_page_scales_to_the_same_crew_as_the_planner(picked):
    p, data = picked
    for s, pair in enumerate(data["pairs"]):
        if pair["plan"] is None:
            assert pair["why_not"] == P.why_no_crew_plan(p, s, p.shape[1] - 1)
            continue
        want = P.crew_plan(p, s, 370.0, CrewCosts())[["crew", "low", "high"]].to_numpy()
        got = np.array([[w["crew"], w["low"], w["high"]] for w in pair["plan"]]) * 3.7
        assert np.abs(got - want).max() <= 0.51


def test_every_district_has_a_plan_or_a_reason_and_unknown_weeks_are_empty(picked, tmp_path):
    p, data = picked
    assert len(data["pairs"]) == p.shape[0] and {pair["plan"] is None for pair in data["pairs"]} == {True, False}
    for pair in data["pairs"]:
        assert (pair["plan"] is None) == bool(pair["why_not"])
        assert len(pair["past"]) == 52 and len(pair["year_ago"]) == 56
        assert "contract" in pair["visa"] or pair["visa"]["why_not"]
    json.dumps(data, allow_nan=False)
    assert data["meta"]["tested"]["range"] == [0.12, 0.28]


def test_the_year_earlier_lines_up_with_the_same_weeks(picked):
    p, data = picked
    t = p.shape[1] - 1
    known = p.known(t)
    s = next(s for s, pair in enumerate(data["pairs"]) if pair["plan"])
    unit = 100 / np.nanmax(known[s, t - 51 : t + 1])
    assert data["pairs"][s]["past"][-1] == pytest.approx(known[s, t] * unit, abs=0.01)
    assert data["pairs"][s]["year_ago"][51] == pytest.approx(known[s, t - 52] * unit, abs=0.01)
    assert data["pairs"][s]["year_ago"][55] == pytest.approx(known[s, t - 48] * unit, abs=0.01)


def test_visa_workers_grow_with_the_farm_without_a_ceiling(panel):
    small, big = (P.contract_plan(panel, 1, peak, ContractCosts()) for peak in (100.0, 1000.0))
    assert small["contract"] > 20
    for k in ("contract", "cost", "last_average", "last_average_cost", "last_peak", "last_peak_cost"):
        assert big[k] == pytest.approx(10 * small[k])


@pytest.mark.parametrize("raw, name", [("LETTUCE, ICEBERG", "Iceberg lettuce"), ("TOMATOES, GRAPE TYPE", "Grape tomatoes"), ("GREENS, KALE", "Kale"),
                                       ("PEPPERS, BELL TYPE", "Bell peppers"), ("CELERY", "Celery")])
def test_crop_names(raw, name):
    assert site.crop_name(raw) == name


@pytest.mark.parametrize("raw, name", [("SANTA MARIA CALIFORNIA", "Santa Maria, California"), ("WESTERN ARIZONA", "Western Arizona"),
                                       ("CENTRAL AND SOUTH FLORIDA", "Central and South Florida"), ("LEXINGTON SOUTH CAROLINA", "Lexington, South Carolina"),
                                       ("WESTERN AND CENTRAL NEW YORK", "Western and Central New York"), ("MICHIGAN", "Michigan")])
def test_place_names(raw, name):
    assert site.place_name(raw) == name


def test_published_pages_match_their_templates_and_data():
    for template, folder in ((restaurants.TEMPLATE, ROOT / "site"), (site.TEMPLATE, ROOT / "site" / "harvest")):
        built = restaurants.page(template, (folder / "data.json").read_text())
        assert "__DATA__" not in built and "__STYLE__" not in built
        assert (folder / "index.html").read_text() == built, f"rebuild {folder}"
