from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from covercast.harvest.parse import outlook, parse_text, week_ending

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


def test_week_ending_across_a_year_end():
    assert week_ending("weeks ending December 21, December 28, 2024 and January 4, 2025") == pd.Timestamp("2025-01-04")
    assert week_ending("weeks ending June 7, 14, and 21, 2025") == pd.Timestamp("2025-06-21")
