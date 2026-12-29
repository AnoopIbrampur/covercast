from __future__ import annotations

import pytest

from covercast.harvest.places import crop, district, point


@pytest.mark.parametrize("a,b", [
    ("SANTA MARIA DISTRICT", "SANTA MARIA CALIFORNIA"),
    ("OXNARD DISTRICT CALIFORNIA", "OXNARD, CALIFORNIA DISTRICT"),
    ("LAST REPORT. MICHIGAN", "MICHIGAN"),
    ("REPORT. SAN JOAQUIN VALLEY CALIFORNIA", "SAN JOAQUIN VALLEY CALIFORNIA"),
    ("FLORIDA, SOUTH DISTRICT", "SOUTH FLORIDA"),
    ("LOWER RIO GRANDE VALLEY, TEXAS", "LOWER RIO GRANDE VALLEY TEXAS"),
])
def test_spellings_of_one_district_match(a, b):
    assert district(a) == district(b)


def test_different_areas_stay_apart():
    assert len({district(x) for x in ("CENTRAL FLORIDA", "SOUTH FLORIDA", "CENTRAL AND SOUTH FLORIDA")}) == 3
    assert crop("CANTALOUPS") == "CANTALOUPES" and crop("SQUASH") == "SQUASH"


def test_points_pick_the_specific_place_and_refuse_to_guess():
    assert point("SANTA MARIA CALIFORNIA")[0] == 34.95
    assert point("IMPERIAL AND COACHELLA VALLEYS CALIFORNIA, WESTERN AND CENTRAL ARIZONA")[1] == -114.63
    assert point("CENTRAL AND NORTH FLORIDA")[0] > point("SOUTH FLORIDA")[0]
    with pytest.raises(KeyError):
        point("ATLANTIS")
