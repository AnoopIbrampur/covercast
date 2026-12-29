from __future__ import annotations

import numpy as np
import pandas as pd

from covercast.harvest.crew import CrewCosts, best_padding, crew_cost
from covercast.harvest.panel import build, covered
from covercast.harvest.parse import COLUMNS


def rows(entries) -> pd.DataFrame:
    out = []
    for week, commodity, district, crop, kind, w2, w1, w0, call, *last in entries:
        w = pd.Timestamp(week)
        out.append((w + pd.Timedelta(days=3), w, commodity, district, crop, kind, w2, w1, w0, call, bool(last)))
    return pd.DataFrame(out, columns=COLUMNS)


STRAW = ("STRAWBERRIES", "SANTA MARIA DISTRICT CALIFORNIA")


def test_known_uses_first_print_until_the_revision_is_published():
    p = build(rows([
        ("2025-05-03", *STRAW, "2025", "Shipments", 10, 20, 30, "up"),
        ("2025-05-10", *STRAW, "2025", "Shipments", 20, 33, 40, "same"),  # May 3 revised 30 -> 33
        ("2025-05-17", *STRAW, "2025", "Shipments", 35, 40, 50, "down"),  # and again to 35
    ]))
    assert p.known(0)[0].tolist() == [30]
    assert p.known(1)[0].tolist() == [33, 40]
    assert p.known(2)[0].tolist() == [35, 40, 50]
    assert p.truth()[0].tolist() == [35, 40, 50]
    assert p.calls[0].tolist() == [1, 0, -1]


def test_a_skipped_report_is_filled_by_the_next_one_but_not_before():
    p = build(rows([
        ("2025-05-03", *STRAW, "2025", "Shipments", 10, 20, 30, "up"),
        ("2025-05-17", *STRAW, "2025", "Shipments", 30, 44, 50, "up"),
    ]))
    assert np.isnan(p.known(1)[0, 1])
    assert p.known(2)[0].tolist() == [30, 44, 50]


def test_overlapping_crop_years_add_up_and_foreign_or_stored_crops_are_dropped():
    p = build(rows([
        ("2025-05-03", *STRAW, "2024", "Shipments", 1, 2, 3, "down"),
        ("2025-05-03", *STRAW, "2025", "Shipments", 10, 20, 30, "up"),
        ("2025-05-03", "STRAWBERRIES", "MEXICO CROSSINGS THROUGH TEXAS", "", "Crossings", 1, 1, 1, "up"),
        ("2025-05-03", "APPLES", "NEW YORK", "2024", "Shipments", 1, 1, 1, "up"),
    ]))
    assert p.shape == (1, 1)
    assert p.truth()[0, 0] == 33 and p.calls[0, 0] == 1  # the larger crop's outlook


def test_coverage_looks_only_before_the_date():
    e = [(f"2025-05-{d:02d}", *STRAW, "", "Shipments", 1, 1, 1, "up") for d in (3, 10, 17, 24, 31)]
    p = build(rows(e))
    assert covered(p, "2025-05-18", 3).shape[0] == 1
    assert covered(p, "2025-05-18", 4).shape[0] == 0


def test_crew_cost_and_padding():
    c = CrewCosts(wage=20, hours=40, under_multiplier=2)
    assert crew_cost(np.array([110, 90]), np.array([100, 100]), c).tolist() == [8000, 16000]
    rng = np.random.default_rng(0)
    need = rng.uniform(30, 100, 20000)
    noise = np.exp(rng.normal(0, 0.2, need.size))
    assert abs(best_padding(need, need * noise, c) - np.quantile(noise, 2 / 3)) < 0.04


def test_us_shipments_are_kept_from_entries_shared_with_mexico():
    place = "ARIZONA, CALIFORNIA, MX CROSSINGS THROUGH SAN LUIS AZ"
    p = build(rows([
        ("2025-05-03", "CABBAGE", place, "", "Shipments", 32, 47, 46, "up"),
        ("2025-05-03", "CABBAGE", place, "", "Shipments", 4, 6, 8, "up"),
        ("2025-05-03", "CABBAGE", place, "", "Crossings", 10, 8, 9, "up"),
        ("2025-05-03", "CABBAGE", "PERU IMPORTS - PORTS OF ENTRY MIAMI", "", "Shipments", 1, 1, 1, "up"),
    ]))
    assert p.shape == (1, 1) and p.truth()[0, 0] == 54


def test_weeks_after_the_last_report_are_zero_but_a_vanished_district_is_unknown():
    other = ("CELERY", "OXNARD DISTRICT CALIFORNIA", "", "Shipments", 9, 9, 9, "same")
    p = build(rows([
        ("2025-05-03", *STRAW, "2025", "Shipments", 10, 20, 30, "down", True),
        ("2025-05-03", "BROCCOLI", "SANTA MARIA CALIFORNIA", "", "Shipments", 7, 7, 7, "same"),
        *[(w, *other) for w in ("2025-05-03", "2025-05-10", "2025-05-17", "2025-05-24")],
        ("2025-05-24", *STRAW, "2026", "Shipments", np.nan, np.nan, 5, "up"),
    ]))
    k = p.truth()
    name = p.series["commodity"].tolist()
    assert k[name.index("STRAWBERRIES")].tolist() == [30, 0, 0, 5]
    assert k[name.index("BROCCOLI")][0] == 7 and np.isnan(k[name.index("BROCCOLI")][1:]).all()
    # At the time of the last report nothing is filled in ahead.
    assert p.known(0)[name.index("STRAWBERRIES")].tolist() == [30]


def _one_season_then(*later):
    """Harvest in weeks 6 to 15, a last report, then whatever `later` prints: (first week, end week, last report?)."""
    weeks = [str(d.date()) for d in pd.date_range("2023-05-06", periods=80, freq="7D")]
    place = ("STRAWBERRIES", "OXNARD DISTRICT CALIFORNIA", "", "Shipments")
    out = [(w, "CELERY", "SANTA MARIA CALIFORNIA", "", "Shipments", 9, 9, 9, "same") for w in weeks]
    for a, b, last in ((6, 16, True), *later):
        out += [(weeks[i], *place, np.nan, np.nan, 40, "same", last and i == b - 1) for i in range(a, b)]
    return build(rows(out))


def test_a_district_silent_past_its_next_season_becomes_unknown():
    k = _one_season_then().truth()[1]
    assert (k[6:16] == 40).all() and (k[16:58] == 0).all() and np.isnan(k[58:]).all()


def test_a_late_start_is_zero_harvest_but_only_once_it_has_come_back():
    p = _one_season_then((62, 70, False))
    assert np.isnan(p.known(61)[1, 58:]).all()
    assert (p.truth()[1, 16:62] == 0).all() and (p.truth()[1, 62:70] == 40).all()
    assert np.isnan(_one_season_then((70, 75, False)).truth()[1, 58:70]).all()


def test_a_season_that_ends_earlier_than_last_year_is_still_over():
    k = _one_season_then((58, 63, True)).truth()[1]
    assert (k[58:63] == 40).all() and (k[63:] == 0).all()


def test_one_crop_year_ending_while_another_ships_is_not_the_end():
    p = build(rows([
        ("2025-05-03", *STRAW, "2024", "Shipments", 5, 5, 5, "down", True),
        ("2025-05-03", *STRAW, "2025", "Shipments", 1, 2, 9, "up"),
        ("2025-05-10", "CELERY", "OXNARD DISTRICT CALIFORNIA", "", "Shipments", 9, 9, 9, "same"),
    ]))
    assert not p.ended.any()
