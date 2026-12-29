"""District names as one spelling each, and roughly where each district is.

The same district is typed several ways over the years ("SANTA MARIA
DISTRICT", "SANTA MARIA CALIFORNIA"), and a few regions have been reworded. Those are
merged here. Names that describe different areas stay separate, even when they
overlap.
"""

from __future__ import annotations

import re

from .panel import Panel

ALIASES = {
    "SANTA MARIA": "SANTA MARIA CALIFORNIA",
    "OXNARD": "OXNARD CALIFORNIA",
    "SALINAS-WATSONVILLE": "SALINAS-WATSONVILLE CALIFORNIA",
    "SOUTH AND CENTRAL": "SOUTH AND CENTRAL CALIFORNIA",
    "FLORIDA CENTRAL": "CENTRAL FLORIDA",
    "FLORIDA SOUTH": "SOUTH FLORIDA",
    "SOUTHERN NEW JERSEY": "SOUTH NEW JERSEY",
    "SAN ANTONIO-WINTERGARDEN TEXAS": "SAN ANTONIO-WINTER GARDEN-LAREDO TEXAS",
    # One region, reworded. Its seasons fall under one name or the other, never both.
    "NEW YORK": "WESTERN AND CENTRAL NEW YORK",
    "CENTRAL AND WESTERN ARIZONA": "WESTERN ARIZONA",
}
CROPS = {"CANTALOUPS": "CANTALOUPES", "GREENS": "GREENS, KALE"}


# The end of the entry above ("... LAST REPORT.") can run into a district's name.
_STRAY = re.compile(r"^(?:(?:FIRST |LAST |FINAL )?REPORT|DATE CORRECTED) (?=[A-Z])")


# The winter desert entry has been reworded three times since 2019, and its long
# name is cut off at different places. Same region, never two at once.
_DESERT = re.compile(r"^IMPERIAL.*(?:ARIZONA|\bAZ\b).*(?:MX|MEXICO) CROSSINGS")
DESERT = "IMPERIAL AND COACHELLA VALLEYS CA WESTERN AZ AND MEXICO CROSSINGS"


def district(name: str) -> str:
    s = re.sub(r"[.,]", " ", name.upper())
    s = re.sub(r"\bDISTRICTS?\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = _STRAY.sub("", s)
    if _DESERT.search(s):
        return DESERT
    return ALIASES.get(s, s)


def crop(name: str) -> str:
    s = re.sub(r"\s+", " ", name.upper()).strip()
    return CROPS.get(s, s)


# First match wins, so the more specific names come first. Coordinates are a
# farming town near the middle of the area; a wide area gets one point, which
# is a real weakness of the weather test and is said so in the write-up.
POINTS: tuple[tuple[str, tuple[float, float]], ...] = (
    (r"SANTA MARIA", (34.95, -120.44)),
    (r"OXNARD", (34.20, -119.18)),
    (r"SALINAS|WATSONVILLE|CENTRAL COAST", (36.67, -121.65)),
    (r"SOUTH AND CENTRAL CALIFORNIA", (34.95, -120.44)),
    (r"IMPERIAL.*(?:ARIZONA|AZ)|WESTERN ARIZONA|YUMA", (32.69, -114.63)),
    (r"IMPERIAL", (32.85, -115.57)),
    (r"COACHELLA", (33.68, -116.17)),
    (r"KERN", (35.37, -119.02)),
    (r"SAN JOAQUIN|CENTRAL CALIFORNIA", (36.74, -119.79)),
    (r"SOUTH CALIFORNIA|SOUTHERN CALIFORNIA", (33.95, -117.40)),
    (r"NORTH FLORIDA AND SOUTH GEORGIA", (30.59, -84.58)),
    (r"SOUTH GEORGIA|^GEORGIA$", (31.45, -83.51)),
    (r"CENTRAL GEORGIA|WESTERN AND CENTRAL SOUTH CAROLINA", (32.55, -83.89)),
    (r"SOUTH CAROLINA", (33.98, -81.24)),
    (r"WESTERN NORTH CAROLINA", (35.32, -82.46)),
    (r"NORTH CAROLINA", (35.00, -78.32)),
    (r"CENTRAL AND NORTH FLORIDA", (29.65, -82.32)),
    (r"NORTH.*FLORIDA", (28.80, -81.88)),
    (r"CENTRAL FLORIDA|WEST.*FLORIDA|FLORIDA WEST", (28.02, -82.12)),
    (r"SOUTH FLORIDA|FLORIDA", (26.42, -81.42)),
    (r"RIO GRANDE", (26.20, -98.23)),
    (r"SAN ANTONIO|WINTER ?GARDEN|TEXAS", (28.68, -99.83)),
    (r"DELAWARE|MARYLAND|EASTERN SHORE|DELMARVA", (38.36, -75.60)),
    (r"INDIANA|ILLINOIS", (38.68, -87.53)),
    (r"MICHIGAN", (42.40, -86.27)),
    (r"NEW JERSEY", (39.49, -75.03)),
    (r"NEW YORK", (42.88, -77.28)),
    (r"OREGON AND WASHINGTON", (45.14, -122.86)),
    (r"APPALACHIAN", (39.64, -77.72)),
    (r"WALLA WALLA|YAKIMA|WASHINGTON", (46.60, -120.51)),
    (r"OREGON", (45.14, -122.86)),
    (r"TENNESSEE", (36.16, -83.29)),
    (r"ALABAMA", (34.17, -86.84)),
    (r"MISSOURI", (36.24, -90.05)),
    (r"COLORADO", (40.42, -104.71)),
    (r"WISCONSIN", (42.73, -87.78)),
    (r"OHIO", (41.05, -82.73)),
    (r"MINNESOTA", (44.96, -93.09)),
    (r"MISSISSIPPI", (33.45, -88.82)),
    (r"ARIZONA", (33.45, -112.07)),
    (r"CALIFORNIA", (36.74, -119.79)),
)


def point(name: str) -> tuple[float, float]:
    for pattern, where in POINTS:
        if re.search(pattern, name):
            return where
    raise KeyError(f"no location for district {name!r}")


def places_for(panel: Panel) -> dict[str, tuple[float, float]]:
    return {d: point(d) for d in panel.series["district"].unique()}
