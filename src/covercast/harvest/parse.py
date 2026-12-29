"""Turn the reports' prose into rows.

An entry reads like this, under a "---STRAWBERRIES" heading:

    SALINAS-WATSONVILLE CALIFORNIA 2025 CROP Shipments 342-295*-179 ---
    Movement expected about the same. Trading Moderate. ...

The three numbers are the last three weeks in units of 100,000 lb, oldest
first, and an asterisk marks a figure revised since the previous report. The
sentence after the dashes is USDA's own outlook for the next two weeks, which
is the forecast a grower can already get for free.

Rows keep the report they came from. A backtest that asks "what was known on
this date?" must see the first-printed figure, not the revised one.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_DATE = re.compile(rf"\b({MONTHS})\s+(\d{{1,2}}),\s+(\d{{4}})")
_WEEKS = re.compile(
    rf"weeks?\s+ending\s+({MONTHS})\s+(\d{{1,2}})(?:,\s*(\d{{4}}))?,\s*({MONTHS})?\s*(\d{{1,2}})(?:,\s*(\d{{4}}))?,?\s*"
    rf"and\s+({MONTHS})?\s*(\d{{1,2}}),?\s+(\d{{4}})",
    re.I,
)
# "#" is a trace amount (under 50,000 lb) and "U" is unavailable, which is not zero.
_NUM = r"(?:<\s*)?\d[\d,]*\s*\*?|#\s*\*?|U\s*\*?"
_TRIPLE = rf"(?:{_NUM})\s*-\s*(?:{_NUM})\s*-\s*(?:{_NUM})"
_KIND = "Shipments|Crossings|Imports"
_CROP = r"(?:(?P<crop>\d{4}(?:-\d{2,4})?)\s+(?:CROP|SEASON)\s+)?"
# One entry can carry two series: "Shipments 1-4-1; Crossings 1-2-1---".
_HEAD = re.compile(
    rf"^(?P<place>[A-Z][A-Z0-9 ,.&'()/\-\n]*?)\s+{_CROP}"
    rf"(?P<series>(?:{_KIND})\s*(?:\([^)]*\)\s*)?{_TRIPLE}\s*(?:\([^)]*\)\s*)?"
    rf"(?:;\s*(?:{_KIND})\s*{_TRIPLE}\s*)*)-{{2,3}}",
    re.M,
)
_SERIES = re.compile(rf"({_KIND})\s*(?:\([^)]*\)\s*)?({_NUM})\s*-\s*({_NUM})\s*-\s*({_NUM})")
_FURNITURE = re.compile(
    r"^(?:NATIONAL SHIPPING POINT TRENDS|Agricultural Marketing Service|Specialty Crops Market News|Page \d+.*FVWTRDS.*|"
    r"FVWTRDS.*|Email us with accessibility.*|USDA Specialty Crops Market News|1400 Independence.*|Washington, DC.*|"
    r"Phone \(202\).*|Source:.*|https://mymarketnews.*)\s*$",
    re.M,
)
# The footnote sits at the foot of a page and the section can carry on after it,
# so it has to end at its own last sentence, not at the next heading.
_FOOTNOTE = re.compile(r"Unless otherwise\s+stated,\s+(?:shipments|crossings|imports).*?after-sale\s+adjustments\s+unless\s+otherwise\s+stated\.", re.S | re.I)

COLUMNS = ["report", "week_ending", "commodity", "district", "crop", "kind", "w2", "w1", "w0", "outlook"]


def read_text(path: Path) -> str:
    path = Path(path)
    if path.suffix.lower() == ".txt":
        return path.read_text(errors="replace")
    from pypdf import PdfReader

    return "\n".join(page.extract_text() for page in PdfReader(path).pages)


def outlook(text: str) -> str:
    """USDA's call on the next two weeks: up, down, same, or none if it doesn't say."""
    m = re.search(r"(?:movement|shipments|crossings|imports|supplies)[^.]*?expected([^.]*)\.", text, re.I)
    if not m:
        return "none"
    s = m.group(1).lower()
    # "increase as Oxnard decreases" is an increase: the first verb is the call.
    hits = [(s.find(w), call) for w, call in
            (("increas", "up"), ("decreas", "down"), ("same", "same"), ("steady", "same"), ("end", "down"), ("declin", "down"))
            if w in s]
    return min(hits)[1] if hits else "none"


def week_ending(text: str) -> pd.Timestamp | None:
    m = _WEEKS.search(re.sub(r"\s+", " ", text))
    if not m:
        return None
    first, _, _, second, _, _, third, day, year = m.groups()
    return pd.Timestamp(f"{third or second or first} {day}, {year}")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _number(s: str) -> float:
    s = s.replace("*", "").replace(",", "").strip()
    if s == "U":
        return float("nan")
    if s == "#":
        return 0.25
    if s.startswith("<"):
        return 0.5
    return float(s)


def parse_text(text: str) -> pd.DataFrame:
    stamp = _DATE.search(text)
    week = week_ending(text)
    if stamp is None or week is None:
        raise ValueError("no report date or week-ending line found")
    report = pd.Timestamp(" ".join(stamp.groups()))
    body = _FOOTNOTE.sub("", _FURNITURE.sub("", text))
    rows = []
    # The commodity heading can be repeated when a section runs onto a new page.
    for section in re.split(r"^---(?=[A-Z])", body, flags=re.M)[1:]:
        head, _, rest = section.partition("\n")
        heads = list(_HEAD.finditer(rest))
        for m, nxt in zip(heads, [*heads[1:], None]):
            prose = re.sub(r"\s+", " ", rest[m.end() : nxt.start() if nxt else None])
            for kind, *nums in _SERIES.findall(m["series"]):
                rows.append((
                    report, week, _clean(head), _clean(m["place"]), m["crop"] or "", kind,
                    *map(_number, nums), outlook(prose),
                ))
    return pd.DataFrame(rows, columns=COLUMNS)


def parse_dir(reports: Path) -> tuple[pd.DataFrame, list[str]]:
    """Every report in a folder, plus the names of any that could not be read."""
    frames, failed = [], []
    for path in sorted(p for p in Path(reports).iterdir() if p.suffix.lower() in (".pdf", ".txt")):
        try:
            frames.append(parse_text(read_text(path)))
        except Exception as e:
            failed.append(f"{path.name}: {e}")
    return pd.concat(frames, ignore_index=True), failed
