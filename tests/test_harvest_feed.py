from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from covercast.harvest import cli, feed
from covercast.harvest import forecast as F
from covercast.harvest.panel import Panel, build
from covercast.harvest.run import FRESH, FRESH_LAST_WEEK, LAST_PDF_WEEK

from .harvest_synth import make

HEADER = {"report_begin_date": "08/25/2025", "published_Date": "08/26/2025 16:11:02",
          "report_narrative": "Unless otherwise stated, shipments are for the weeks ending August 9, 16, and 23, 2025, in that order in thousand hundredweight"}


def entry(**kw) -> dict:
    return {"report_begin_date": "08/25/2025", "commodity": "Strawberries", "district": "SANTA MARIA CALIFORNIA", "shipment_type": "Shipments",
            "shipments_week3": "146", "shipments_week2": "199", "shipments_week1": "105", "movement_tone": "Movement expected about the same.", **kw}


def read(*entries) -> pd.DataFrame:
    return feed.rows_from([HEADER], list(entries))


def test_an_entry_becomes_the_row_the_pdf_reader_makes():
    r = read(entry()).iloc[0]
    assert (r.report, r.week_ending) == (pd.Timestamp("2025-08-26"), pd.Timestamp("2025-08-23"))
    assert (r.commodity, r.district, r.kind, r.outlook) == ("STRAWBERRIES", "SANTA MARIA CALIFORNIA", "Shipments", "same")
    assert (r.w2, r.w1, r.w0) == (146, 199, 105) and not r.ended and not r.closing


def test_trace_amounts_and_unavailable_figures_are_told_apart():
    r = read(entry(shipments_week2=None, shipment_status_week2="# less than 50,000 lbs", shipments_week1=None,
                   shipment_status_week1="u = unavailable", shipment_status_week3="* revised")).iloc[0]
    assert (r.w2, r.w1) == (146, feed.TRACE) and np.isnan(r.w0)


def test_a_stale_typed_week_is_outvoted():
    stale = {**HEADER, "report_narrative": HEADER["report_narrative"].replace("August 9, 16, and 23", "August 2, 9, and 16")}
    assert feed.week_of(stale)[1] == pd.Timestamp("2025-08-23")


@pytest.mark.parametrize("text, series", [
    ("Shipments AZ 48-39-28, CA 7-5-4, Crossings 17-16-11 --- Movement expected to decrease.", [("Shipments", 28), ("Shipments", 4), ("Crossings", 11)]),
    ("CA Shipments 0-2*-2, AZ Shipments 1-1-2; Crossings 5-7*-5--- Movement expected", [("Shipments", 2), ("Shipments", 2), ("Crossings", 5)]),
    ("Shipments 5*6*-7; Crossing 1*,2*,3 --- Movement expected", [("Shipments", 7), ("Crossings", 3)]),
    ("Shipments 1-2-13---- Crossings 4-5-6----Movement expected", [("Shipments", 13), ("Crossings", 6)]),
    ("Harvest expected to begin the week of April 9.", []),
    ("Movement expected about the same. Sizes 12-14-16 light.", []),
])
def test_figures_typed_into_the_text(text, series):
    assert [(k, w[2]) for k, w in feed.in_text(text)] == series


def test_an_entry_without_figures_is_still_listed_and_a_last_report_note_still_counts():
    blank = read(entry(shipment_type=None, shipments_week3=None, shipments_week2=None, shipments_week1=None, movement_tone=None)).iloc[0]
    assert blank.closing and np.isnan(blank.w0)
    assert read(entry(movement_tone="Movement expected to decrease. LAST REPORT.")).iloc[0].ended


def test_splice_takes_each_week_from_one_source():
    pdf, new = read(entry()), read(entry(shipments_week1="999"))
    both = feed.splice(pdf.drop(columns="closing"), pd.concat([new, new.assign(week_ending=pd.Timestamp("2025-08-30"))]), "2025-08-23")
    assert both["w0"].tolist() == [105, 999] and both["closing"].dtype == bool
    assert pd.Timestamp(FRESH[0]) == pd.Timestamp(LAST_PDF_WEEK) + pd.Timedelta(days=7)


def test_newer_reports_cannot_reach_the_scored_period(monkeypatch, tmp_path):
    new = pd.read_csv(cli.FEED, parse_dates=["report", "week_ending"])
    new = new[new["week_ending"] <= FRESH_LAST_WEEK]  # the saved file grows every week
    last = new[new["week_ending"] == FRESH_LAST_WEEK]
    later = last.assign(week_ending=last["week_ending"] + pd.Timedelta(days=7), report=last["report"] + pd.Timedelta(days=7), w0=999.0, w1=999.0, w2=999.0)
    monkeypatch.setattr(cli, "FEED", tmp_path / "feed.csv.gz")
    new.to_csv(cli.FEED, index=False)
    before = cli.load_panel(feed=True, until=FRESH_LAST_WEEK)
    pd.concat([new, later]).to_csv(cli.FEED, index=False)
    after = cli.load_panel(feed=True, until=FRESH_LAST_WEEK)
    assert after.weeks[-1] == pd.Timestamp(FRESH_LAST_WEEK) and cli.load_panel(feed=True).weeks[-1] > after.weeks[-1]
    np.testing.assert_array_equal(before.prints, after.prints)


def test_a_refresh_keeps_the_scored_weeks_as_they_were():
    old = read(entry())
    corrected = read(entry(shipments_week1="999"))
    later = corrected.assign(week_ending=pd.Timestamp("2025-08-30"))
    got = feed.refresh(old, pd.concat([corrected, later]), "2025-08-23")
    assert got["w0"].tolist() == [105, 999]


def test_no_key_is_a_clear_error(monkeypatch, tmp_path):
    monkeypatch.delenv("USDA_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="USDA_API_KEY"):
        feed.api_key(tmp_path / ".env")


# --- when a season is over, without USDA's note ---

def season(closing: bool, missing: int, blank_after: int = 0, back: bool = True) -> Panel:
    """Ten weeks of harvest, `blank_after` entries without figures, `missing` reports without the district, then harvest again."""
    n = 10 + blank_after + missing + (4 if back else 0)
    weeks = [str(d.date()) for d in pd.date_range("2025-10-04", periods=n, freq="7D")]
    rows = [(w, "CELERY", "SANTA MARIA CALIFORNIA", 9.0, False) for w in weeks]
    berry = ("STRAWBERRIES", "OXNARD CALIFORNIA")
    rows += [(w, *berry, 40.0, closing and i == 9) for i, w in enumerate(weeks[:10])]
    rows += [(w, *berry, np.nan, closing) for w in weeks[10 : 10 + blank_after]]
    rows += [(w, *berry, 40.0, False) for w in weeks[10 + blank_after + missing :]]
    d = pd.DataFrame(rows, columns=["week_ending", "commodity", "district", "w0", "closing"])
    d["week_ending"] = pd.to_datetime(d["week_ending"])
    return build(d.assign(report=d["week_ending"] + pd.Timedelta(days=3), crop="", kind="Shipments", w1=np.nan, w2=np.nan, outlook="same", ended=False))


def test_a_season_is_over_only_once_three_reports_have_come_out_without_it():
    p = season(closing=True, missing=5)
    assert np.isnan(p.known(11)[1, 10:12]).all()  # two missing: nobody can tell yet
    assert (p.known(12)[1, 10:13] == 0).all() and (p.known(12)[1, :10] == 40).all()
    assert (p.truth()[1, 10:15] == 0).all() and (p.truth()[1, 15:] == 40).all()


@pytest.mark.parametrize("closing, missing", [(True, 2), (False, 5)])
def test_a_short_gap_or_an_ordinary_last_entry_stays_unknown(closing, missing):
    assert np.isnan(season(closing, missing).truth()[1, 10 : 10 + missing]).all()


def test_two_missing_reports_at_the_end_of_the_data_stay_unknown():
    assert np.isnan(season(True, 2, back=False).truth()[1, 10:]).all()
    assert (season(True, 3, back=False).truth()[1, 10:] == 0).all()


def test_being_listed_without_figures_is_not_being_missing():
    k = season(closing=True, missing=2, blank_after=4).truth()[1]
    assert np.isnan(k[10:16]).all()


def test_an_inferred_end_never_removes_a_forecast_and_later_reports_change_nothing():
    base = make(n_series=12, n_weeks=52 * 4, seed=3)
    feedlike = Panel(base.series, base.weeks, base.prints, base.calls, base.report_dates, np.zeros_like(base.ended), base.ended)
    f, noted = F.dataset(feedlike), F.dataset(base)
    last = {(s, t) for s, t in np.argwhere(base.ended)}
    assert last & set(zip(f["s"], f["t"])) and not last & set(zip(noted["s"], noted["t"]))
    t = 150
    prints, closing = feedlike.prints.copy(), feedlike.closing.copy()
    prints[:, t + 1 :], closing[:, t + 1 :] = np.nan, True
    other = F.dataset(Panel(base.series, base.weeks, prints, base.calls, base.report_dates, feedlike.ended, closing))
    cols = ["s", "t", "h", "v0", "peak", "level", "ly_change", "weeks_on"]
    pd.testing.assert_frame_equal(f.loc[f["t"] <= t, cols].reset_index(drop=True), other.loc[other["t"] <= t, cols].reset_index(drop=True))
