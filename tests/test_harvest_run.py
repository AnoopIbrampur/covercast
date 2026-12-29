from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from covercast.cli import main
from covercast.harvest import cli
from covercast.harvest import forecast as F
from covercast.harvest import plan as P
from covercast.harvest import run as R
from covercast.harvest.crew import CrewCosts
from covercast.harvest.panel import Panel
from covercast.harvest.season import ContractCosts, window

from .harvest_synth import make


@pytest.fixture(scope="module")
def panel():
    return make(n_series=6, n_weeks=52 * 5)


@pytest.fixture(autouse=True)
def small_models(monkeypatch):
    monkeypatch.setitem(F.PARAMS, "max_iter", 10)


def test_all_three_tests_run_and_are_written(panel, tmp_path):
    rng = np.random.default_rng(0)
    w = {k: rng.normal(0, 1, (6, panel.shape[1] + 4)) for k in ("rain", "anom", "heat", "frost")}
    out = R.run(panel, w, R.TEST, tmp_path, workers=2, params={**F.PARAMS, "max_iter": 10})
    assert json.loads((tmp_path / "summary.json").read_text())["series"] == 6
    main = out["crew"][1]
    assert main["under_multiplier"] == 2.0 and main["best_paper_rule_in_dev"] in F.PAPER_RULES
    assert {"past_weather_vs_model", "perfect_weather_vs_model"} <= set(main)
    assert len(out["contract"]) == 5
    weeks = pd.read_csv(tmp_path / "crew_weeks.csv.gz", parse_dates=["date"])
    starts = pd.read_csv(tmp_path / "contracts.csv.gz", parse_dates=["start"])["start"]
    assert len(weeks) and weeks["date"].min() >= pd.Timestamp(R.TEST[0]) and starts.min() >= pd.Timestamp(R.TEST[0])


def test_plan_scales_with_the_farm(panel):
    truth = panel.truth()
    t = max(t for t in range(200, panel.shape[1]) if np.nan_to_num(truth[:, t]).max() > 100)
    s = int(np.nanargmax(np.nan_to_num(truth[:, t])))
    a = P.crew_plan(panel, s, 100, CrewCosts(), t=t)
    b = P.crew_plan(panel, s, 50, CrewCosts(), t=t)
    assert len(a) == 4 and (a["low"] <= a["high"]).all()
    assert np.allclose(a["crew"], 2 * b["crew"], atol=3)


def test_contract_plan_beats_both_simple_rules_on_its_own_scenarios(panel):
    c = P.contract_plan(panel, 0, 100, ContractCosts())
    assert c["cost"] <= min(c["last_peak_cost"], c["last_average_cost"])
    assert c["start"] > panel.weeks[-1]


def test_find_lists_choices_when_the_name_is_ambiguous(panel):
    with pytest.raises(SystemExit, match="Choose from"):
        P.find(panel, "CELERY", "DISTRICT")


def test_plan_command_prints_a_plan_and_warns_when_the_data_is_old(panel, monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_panel", lambda feed: panel if feed else pytest.fail("the planner must use the newest reports"))
    monkeypatch.setattr(P, "find", lambda *_: 1)
    main(["harvest", "plan", "STRAWBERRIES", "DISTRICT 1"])
    out = capsys.readouterr().out
    assert "not advice for today" in out and "Contract" in out and "visa workers" in out


def cut(p: Panel, t: int) -> Panel:
    return Panel(p.series, p.weeks[:t], p.prints[:, :t], p.calls[:, :t], p.report_dates[:t], p.ended[:, :t])


def test_the_week_the_backtest_decides_is_not_too_late(panel):
    s, t = next((s, t) for t in range(200, panel.shape[1]) for s in range(panel.shape[0]) if window(panel.known(t)[s], t))
    start, weeks = window(panel.known(t)[s], t)
    c = P.contract_plan(cut(panel, t + 1), s, 100, ContractCosts())
    assert (c["start"], c["weeks"], c["too_soon"]) == (panel.weeks[t] + pd.Timedelta(weeks=start - t), weeks, None)


def test_a_district_no_longer_reported_gets_no_visa_number(panel):
    prints = panel.prints.copy()
    prints[1, -60:] = np.nan
    gone = Panel(panel.series, panel.weeks, prints, panel.calls, panel.report_dates, panel.ended)
    with pytest.raises(SystemExit, match="last reported"):
        P.contract_plan(gone, 1, 100, ContractCosts())


def test_no_visa_number_still_leaves_the_weekly_plan(panel, monkeypatch, capsys):
    t = next(t for t in range(panel.shape[1] - 1, 0, -1) if len(F.features_at(panel, t)))
    s = int(F.features_at(panel, t)["s"].iloc[0])
    monkeypatch.setattr(cli, "load_panel", lambda feed: cut(panel, t + 1))
    monkeypatch.setattr(P, "find", lambda *_: s)
    monkeypatch.setattr(P, "contract_plan", lambda *_: (_ for _ in ()).throw(SystemExit("No clear season")))
    main(["harvest", "plan", "STRAWBERRIES", "DISTRICT"])
    out = capsys.readouterr().out
    assert "No clear season" in out and "week_ending" in out


def test_the_reason_for_no_weekly_plan_matches_the_filter(panel):
    t = panel.shape[1] - 1
    planned = set(F.features_at(panel, t).get("s", []))
    for s in set(range(panel.shape[0])) - planned:
        assert P.why_no_crew_plan(panel, s, t)
    small = Panel(panel.series, panel.weeks, np.full_like(panel.prints, 5.0), panel.calls, panel.report_dates, panel.ended & False)
    assert "Too small" in P.why_no_crew_plan(small, 0, t)


def test_a_season_too_close_to_file_for_is_pointed_out(panel):
    T = panel.shape[1]
    seen = {True: 0, False: 0}
    for t in range(T - 52, T, 7):
        try:
            c = P.contract_plan(cut(panel, t), 1, 100, ContractCosts())
        except SystemExit:
            continue
        last = panel.weeks[t - 1]
        assert c["start"] >= last + pd.Timedelta(weeks=10)
        if c["too_soon"] is not None:
            assert last < c["too_soon"] < last + pd.Timedelta(weeks=10)
        seen[c["too_soon"] is not None] += 1
    assert seen[True] and seen[False]
