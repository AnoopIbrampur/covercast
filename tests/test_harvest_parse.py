from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from covercast.harvest.parse import dates, outlook, parse_text, week_ending

FOOT = """Unless otherwise stated, shipments, crossings, or imports are for the weeks ending {weeks}, in that order, in thousand
hundredweight (cwt) or 100,000-pound units. The expected movement is for the period of June 8 through June 21. No consideration
is given to after-sale adjustments unless otherwise
stated.
"""
REPORT = """NATIONAL SHIPPING POINT TRENDS
June 10, 2025
Agricultural Marketing Service
Page 1 FVWTRDS
BERRIES
---STRAWBERRIES
SALINAS-WATSONVILLE CALIFORNIA 2025 CROP Shipments 1,342-295*-179 --- Movement expected about the same. Trading Moderate.
Prices much higher. Flats 8 1-pound containers 8.00-14.00. (* revised)
SANTA MARIA DISTRICT CALIFORNIA 2025 CROP Shipments 50-59-U --- Movement expected to decrease seasonally as Salinas increases.
""" + FOOT.format(weeks="May 24, May 31, and June 7, 2025") + """NATIONAL SHIPPING POINT TRENDS
June 10, 2025
Page 2 FVWTRDS
OXNARD DISTRICT CALIFORNIA 2025 CROP Shipments 4-#-0 --- Movement expected to
increase. Quality good.
VEGETABLES
---RADISHES
SOUTHERN CALIFORNIA AND MEXICO CROSSINGS THROUGH SOUTHERN CALIFORNIA Shipments 2-4-1;
Crossings 5-6-8--- Movement expected about the same.
---CELERY
OXNARD CALIFORNIA AND MEXICO CROSSINGS THROUGH SAN LUIS, ARIZONA Crossings 41-52*-37
--- Shipments 12-16-10---Movement expected about the same.
---CABBAGE
ARIZONA, CALIFORNIA, MX CROSSINGS THROUGH SAN LUIS AZ Shipments AZ 32-
47-46, CA 4-6-8, Crossings 10-8-8---Movement expected to increase.
---TOMATOES, GRAPE TYPE
FLORIDA Shipments 3-3-3 --- Supplies light.
"""


@pytest.fixture(scope="module")
def rows() -> pd.DataFrame:
    return parse_text(REPORT)


def test_dates(rows):
    assert set(rows.report) == {pd.Timestamp("2025-06-10")}
    assert set(rows.week_ending) == {pd.Timestamp("2025-06-07")}


def test_values_revisions_and_section_across_a_page_break(rows):
    s = rows[rows.commodity == "STRAWBERRIES"].set_index("district")
    assert s.loc["SALINAS-WATSONVILLE CALIFORNIA", ["w2", "w1", "w0"]].tolist() == [1342, 295, 179]
    assert np.isnan(s.loc["SANTA MARIA DISTRICT CALIFORNIA", "w0"])  # unavailable is not zero
    # Oxnard follows the page-1 footnote with no repeated heading.
    assert s.loc["OXNARD DISTRICT CALIFORNIA", ["w2", "w1", "w0"]].tolist() == [4, 0.25, 0]
    assert s.outlook.tolist() == ["same", "down", "up"]


def test_two_series_in_one_entry(rows):
    r = rows[rows.commodity == "RADISHES"].set_index("kind")
    assert r.loc["Shipments", ["w2", "w1", "w0"]].tolist() == [2, 4, 1]
    assert r.loc["Crossings", ["w2", "w1", "w0"]].tolist() == [5, 6, 8]


def test_no_outlook_is_reported_as_none(rows):
    assert rows[rows.commodity == "TOMATOES, GRAPE TYPE"].outlook.tolist() == ["none"]


@pytest.mark.parametrize("text,call", [
    ("Movement expected to increase as Oxnard decreases.", "up"),
    ("Movement expected to remain about the same.", "same"),
    ("Shipments expected to decrease seasonally.", "down"),
    ("Movement expected to decrease as the season comes to an end.", "down"),
    ("Quality good.", "none"),
])
def test_outlook(text, call):
    assert outlook(text) == call


@pytest.mark.parametrize("text,day", [
    ("weeks ending December 21, December 28, 2024, and January 4, 2025, in that order", "2025-01-04"),
    ("weeks ending June 7, 14, and 21, 2025, in that order", "2025-06-21"),
    ("weeks ending November 18 and 25, and December 02, 2018 in that order", "2018-12-02"),
])
def test_week_ending(text, day):
    assert week_ending(text) == pd.Timestamp(day)


def test_desert_entries_with_several_series(rows):
    celery = rows[rows.commodity == "CELERY"].set_index("kind")
    assert celery.loc["Crossings", "w1"] == 52 and celery.loc["Shipments", ["w2", "w1", "w0"]].tolist() == [12, 16, 10]
    cab = rows[rows.commodity == "CABBAGE"]
    assert cab["kind"].tolist() == ["Shipments", "Shipments", "Crossings"]
    assert cab["w1"].tolist() == [47, 6, 8] and set(cab["outlook"]) == {"up"}


def test_report_date_falls_back_to_the_archive_when_the_header_is_missing():
    text = REPORT.replace("TRENDS\nJune 10, 2025", "TRENDS")
    assert parse_text(text, released="2025-06-11").report.iloc[0] == pd.Timestamp("2025-06-11")
    with pytest.raises(ValueError):
        parse_text(text)


def test_a_stale_week_line_is_outvoted():
    # USDA's 31 March 2020 report still says "March 07, 14 and 21"; its figures run to the 28th.
    text = "TRENDS\nMarch 31, 2020\nweeks ending March 07, 14 and 21, 2020 in that order"
    assert dates(text, "2020-04-03") == (pd.Timestamp("2020-03-31"), pd.Timestamp("2020-03-28"))


def test_a_wrong_header_date_is_outvoted_and_three_way_disagreement_is_refused():
    text = "TRENDS\nMarch 9, 2019\nweeks ending February 9, 16, and 23, 2019 in that order"
    assert dates(text, "2019-02-26") == (pd.Timestamp("2019-02-26"), pd.Timestamp("2019-02-23"))
    with pytest.raises(ValueError, match="no two dates agree"):
        dates(text, "2019-03-26")


def test_last_report_belongs_to_the_entry_it_closes(rows):
    text = REPORT.replace("---CABBAGE\n", "---LEEKS\nMICHIGAN Shipments 9-5-2---Movement expected to decrease. Prices 9.00.\nLAST REPORT.\n"
                          "NEW YORK Shipments 4-5-6---Movement expected about the same.\n---CABBAGE\n")
    r = parse_text(text)
    leeks = r[r.commodity == "LEEKS"].set_index("w0")["ended"]
    assert leeks.to_dict() == {2: True, 6: False}
    assert not rows["ended"].any()


def test_state_first_layout_and_very_light():
    text = REPORT.replace("---CABBAGE\n", "---CILANTRO\nIMPERIAL VALLEY CALIFORNIA, WESTERN ARIZONA, MEXICO CROSSINGS THRU CALEXICO AND SAN LU CA Shipments 2-2-\n1, "
                          "AZ Shipments 13-12*-11; Crossings 10-15*-9--- Movement expected about the same.\n"
                          "OXNARD DISTRICT CALIFORNIA Shipments AZ 2-5-\n7, CA Very Light, Crossings 2-4-8---Movement expected to increase.\n"
                          "GUATEMALA IMPORTS \u2013 PORTS OF ENTRY SOUTH FLORIDA Imports 12*-2*-1 --- Movement expected about the same.\n---CABBAGE\n")
    r = parse_text(text)
    c = r[r.commodity == "CILANTRO"]
    assert c["kind"].tolist() == ["Shipments", "Shipments", "Crossings", "Shipments", "Crossings", "Imports"]
    assert c["w0"].tolist() == [1, 11, 9, 7, 8, 1]
    assert c["district"].iloc[0].endswith("SAN LU") and c["district"].iloc[3] == "OXNARD DISTRICT CALIFORNIA"
