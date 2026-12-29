from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from covercast.harvest import cli, feed, site
from covercast.harvest import run as harvest_run
from covercast.harvest.run import FRESH_LAST_WEEK

FIRST = pd.Timestamp("2027-01-02")
TODAY = pd.Timestamp("2027-06-01")


def reports(n_weeks: int, n: int = 60, seed: int = 0) -> pd.DataFrame:
    """Weekly reports where each one repeats the two weeks before it, with a few small corrections."""
    rng = np.random.default_rng(seed)
    v = np.exp(rng.normal(3, 1, n)[:, None] + rng.normal(0, 0.35, (n, n_weeks + 2)).cumsum(1)).round() + 5
    out = []
    for t in range(n_weeks):
        fixed = np.where(rng.random(n) < 0.05, 1.4, 1.0)
        out.append(pd.DataFrame({"report": FIRST + pd.Timedelta(days=7 * t + 3), "week_ending": FIRST + pd.Timedelta(weeks=t),
                                 "commodity": [f"CROP {i}" for i in range(n)], "district": "HERE", "crop": np.nan, "kind": "Shipments",
                                 "w2": v[:, t] * fixed, "w1": v[:, t + 1], "w0": v[:, t + 2]}))
    return pd.concat(out, ignore_index=True)


def upto(rows, k):
    return rows[rows["week_ending"] < FIRST + pd.Timedelta(weeks=k)]


@pytest.fixture
def rows():
    return reports(6)


def test_ordinary_updates_pass(rows):
    assert feed.problems(upto(rows, 5), rows, TODAY) == []  # one new week
    assert feed.problems(upto(rows, 4), rows, TODAY) == []  # two at once
    assert feed.problems(rows, rows, TODAY) == []  # nothing new
    skipped = rows[rows["week_ending"] != FIRST + pd.Timedelta(weeks=4)]
    assert feed.problems(upto(rows, 4), skipped, TODAY) == []  # USDA skipped a week
    renamed = rows.copy()
    renamed.loc[(renamed["week_ending"] == rows["week_ending"].max()) & (renamed["commodity"] == "CROP 3"), "district"] = "RENAMED"
    assert feed.problems(upto(rows, 5), renamed, TODAY) == []


def broken(rows, how):
    last = rows["week_ending"].max()
    before, new = rows[rows["week_ending"] < last], rows[rows["week_ending"] == last].copy()
    if how == "half missing":
        new = new.iloc[::2]
    elif how == "figures missing":
        new.loc[new.index[::2], "w0"] = np.nan
    elif how == "last week's report again":
        new = before[before["week_ending"] == before["week_ending"].max()].assign(week_ending=last)
    elif how == "weeks reversed":
        new = new.rename(columns={"w0": "w2", "w2": "w0"})
    elif how == "different unit":
        new[["w0", "w1", "w2"]] *= 100
    elif how == "not a Saturday":
        new["week_ending"] = last - pd.Timedelta(days=1)
    return pd.concat([before, new], ignore_index=True)


@pytest.mark.parametrize("how, said", [
    ("half missing", "has 30 entries, against 60"), ("figures missing", "has 30 figures, against 60"), ("last week's report again", "repeats only"),
    ("weeks reversed", "repeats only"), ("different unit", "repeats only"), ("not a Saturday", "not a Saturday")])
def test_broken_reports_are_refused(rows, how, said):
    assert any(said in p for p in feed.problems(upto(rows, 5), broken(rows, how), TODAY))


def test_a_vanished_week_and_a_week_from_the_future_are_refused(rows):
    gone = rows[rows["week_ending"] != FIRST + pd.Timedelta(weeks=2)]
    assert "2027-01-16 has disappeared" in feed.problems(upto(rows, 5), gone, TODAY)[0]
    assert "not a Saturday that has passed" in feed.problems(upto(rows, 5), rows, pd.Timestamp("2027-02-03"))[0]


def test_every_real_report_would_have_passed():
    real = pd.read_csv(cli.FEED, parse_dates=["report", "week_ending"])
    real = real[real["week_ending"] <= FRESH_LAST_WEEK]  # a later one may have been accepted by hand
    weeks = sorted(real["week_ending"].unique())
    for w in weeks[1:]:
        assert feed.problems(real[real["week_ending"] < w], real[real["week_ending"] <= w], TODAY + pd.Timedelta(weeks=5200)) == []


def test_scored_weeks_never_move_and_old_weeks_are_kept(rows):
    assert feed.settled_week(rows, FRESH_LAST_WEEK) == pd.Timestamp(FRESH_LAST_WEEK)
    year = reports(40)
    settled = feed.settled_week(year, FRESH_LAST_WEEK)
    assert settled == year["week_ending"].max() - pd.Timedelta(weeks=13)
    # A half-year file that starts after the older saved weeks must not wipe them out.
    fetched = year[year["week_ending"] > settled]
    assert feed.refresh(year, fetched, settled)["week_ending"].nunique() == 40


def test_only_recent_half_years_are_asked_for(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setenv("USDA_API_KEY", " key\n")
    monkeypatch.setattr(feed, "_get", lambda section, span, key: asked.append((span, key)) or [])
    feed.fetch(tmp_path, today=pd.Timestamp("2027-01-05"), since=pd.Timestamp("2026-12-26"))
    assert sorted({s for s, _ in asked}) == ["report_begin_date=01/01/2027:06/30/2027", "report_begin_date=07/01/2026:12/31/2026"]
    assert {k for _, k in asked} == {"key"}


@pytest.fixture
def past(rows):
    year = pd.Timedelta(weeks=52)
    return rows.assign(week_ending=rows["week_ending"] - year, report=rows["report"] - year)


@pytest.fixture
def saved_file(past, tmp_path, monkeypatch):
    path = tmp_path / "data" / "feed.csv.gz"
    path.parent.mkdir()
    past[past["week_ending"] < past["week_ending"].max()].to_csv(path, index=False)
    monkeypatch.setattr(harvest_run, "FRESH_LAST_WEEK", "2025-10-04")
    monkeypatch.setattr(cli, "FEED", path)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(feed, "fetch", lambda since=None: tmp_path)
    return path


def run_feed(accept=False):
    cli.dispatch(SimpleNamespace(harvest_cmd="feed", accept=accept))


def test_a_bad_report_is_not_saved_unless_accepted(past, saved_file, monkeypatch, capsys):
    old = saved_file.read_bytes()
    monkeypatch.setattr(feed, "read_dir", lambda _: broken(past, "half missing"))
    with pytest.raises(SystemExit, match="Nothing saved"):
        run_feed()
    assert "has 30 entries" in capsys.readouterr().out and saved_file.read_bytes() == old
    run_feed(accept=True)
    cli.dispatch(SimpleNamespace(harvest_cmd="latest"))
    assert capsys.readouterr().out.splitlines()[-1] == "2026-02-07"


def test_a_page_with_hardly_any_plans_is_not_built(tmp_path, monkeypatch):
    monkeypatch.setattr(site, "payload", lambda *_: {"pairs": [{"plan": [1]}] * (site.MIN_PLANS - 1) + [{"plan": None}] * 60})
    with pytest.raises(SystemExit, match="Only 7 districts"):
        site.build(None, {}, 14, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_the_published_page_is_as_new_as_the_data():
    page = json.loads((cli.ROOT / "site" / "harvest" / "data.json").read_text())
    assert page["meta"]["data_to"] == pd.read_csv(cli.FEED, usecols=["week_ending"])["week_ending"].max()
