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
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_DATE = re.compile(rf"\b({MONTHS})\s+(\d{{1,2}}),\s+(\d{{4}})")
# "weeks ending May 24, May 31, and June 7, 2025, in that order": the last of
# the three is the newest, and only it is certain to carry its month and year.
_WEEKS = re.compile(r"weeks?\s+ending(.{10,110}?)(?:,?\s+(?:respectively|in that|in thousand))", re.I)
# "#" is a trace amount (under 50,000 lb) and "U" is unavailable, which is not zero.
_NUM = r"(?:<\s*)?\d[\d,]*\s*\*?|#\s*\*?|U\s*\*?"
_TRIPLE = rf"(?:{_NUM})\s*-\s*(?:{_NUM})\s*-\s*(?:{_NUM})"
_KIND = "Shipments|Crossings|Imports"
_CROP = r"(?:(?P<crop>\d{4}(?:-\d{2,4})?)\s+(?:CROP|SEASON)\s+)?"
# One entry can carry several series: "Shipments 1-4-1; Crossings 1-2-1---",
# "Crossings 41-52-37 --- Shipments 12-16-10---", and in the desert
# "Shipments AZ 32-47-46, CA 4-6-8, Crossings 10-8-8---".
_NOTE = r"(?:\([^)]*\)\s*)?"
# From December 2024 the state comes first: "CA Shipments 1-1-1, AZ Shipments 4-7-6".
# "Very Light" in place of the three figures is a trace and adds nothing.
_ST = r"(?:(?:AZ|CA)\s+)?"
_VALUE = rf"(?:{_TRIPLE}|(?:Very\s+)?Light\b)"
_ONE = rf"{_ST}(?:{_KIND})\s*{_NOTE}{_ST}{_VALUE}\s*{_NOTE}"
_MORE = rf"(?:(?:;|,|-{{2,3}})\s*\(?{_ST}(?:(?:{_KIND})\s*)?{_ST}{_VALUE}\s*\)?)*"
_HEAD = re.compile(rf"^(?P<place>[A-Z][A-Z0-9 ,.&'()/\-\u2013\n]*?)\s+{_CROP}(?P<series>{_ONE}{_MORE})-{{2,3}}", re.M)
_SERIES = re.compile(rf"(?:({_KIND})\s*{_NOTE})?{_ST}({_NUM})\s*-\s*({_NUM})\s*-\s*({_NUM})")
_LAST = re.compile(r"\b(?:LAST|FINAL)\s*REPORT", re.I)
_FURNITURE = re.compile(
    r"^(?:NATIONAL SHIPPING POINT TRENDS|Agricultural Marketing Service|Specialty Crops Market News|Page \d+.*FVWTRDS.*|"
    r"FVWTRDS.*|Email us with accessibility.*|USDA Specialty Crops Market News|1400 Independence.*|Washington, DC.*|"
    r"Phone \(202\).*|Source:.*|https://mymarketnews.*)\s*$",
    re.M,
)
# The footnote sits at the foot of a page and the section can carry on after it,
# so it has to end at its own last sentence, not at the next heading.
_FOOTNOTE = re.compile(r"Unless otherwise\s+stated,\s+(?:shipments|crossings|imports).*?after-sale\s+adjustments\s+unless\s+otherwise\s+stated\.", re.S | re.I)

# Reports before this were typed in a looser two-column layout with no marked
# headings. There are about ten of them, too few to be worth a second reader.
FIRST_REPORT = "2019-02-06"

COLUMNS = ["report", "week_ending", "commodity", "district", "crop", "kind", "w2", "w1", "w0", "outlook", "ended"]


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
    months = re.findall(MONTHS, m[1])
    years = re.findall(r"\b20\d\d\b", m[1])
    days = re.findall(r"\b\d{1,2}\b", m[1])
    if not (months and years and len(days) == 3):
        return None
    return pd.Timestamp(f"{months[-1]} {days[-1]}, {years[-1]}")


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


def saturday_before(day: pd.Timestamp) -> pd.Timestamp:
    return day - pd.Timedelta(days=(day.day_of_week - 5) % 7 or 7)


def dates(text: str, released: str | None = None) -> tuple[pd.Timestamp, pd.Timestamp]:
    """The report's date and the Saturday its newest figures run to.

    The week line is retyped by hand and is sometimes last week's, so it only
    gets one vote. The header date and the archive's release date each imply a
    week too (reports come out a few days after it ends). Two must agree.
    """
    typed = week_ending(text)
    stamp = re.search(rf"TRENDS\s+{_DATE.pattern[2:]}", text)
    header = pd.Timestamp(" ".join(stamp.groups())) if stamp else None
    release = pd.Timestamp(released) if released else None
    votes = [typed, *(saturday_before(d) for d in (header, release) if d is not None)]
    votes = [v for v in votes if v is not None and v.day_of_week == 5]
    week = next((v for v in votes if votes.count(v) > 1), None)
    if week is None:
        raise ValueError(f"no two dates agree on the week: {[str(v.date()) for v in votes]}")
    return next(d for d in (header, release) if d is not None and saturday_before(d) == week), week


def parse_text(text: str, released: str | None = None) -> pd.DataFrame:
    """`released` is the archive's own date for the file."""
    report, week = dates(text, released)
    body = _FOOTNOTE.sub("", _FURNITURE.sub("", text))
    rows = []
    # The commodity heading can be repeated when a section runs onto a new page.
    for section in re.split(r"^---(?=[A-Z])", body, flags=re.M)[1:]:
        head, _, rest = section.partition("\n")
        heads = list(_HEAD.finditer(rest))
        for m, nxt in zip(heads, [*heads[1:], None]):
            prose = re.sub(r"\s+", " ", rest[m.end() : nxt.start() if nxt else None])
            # "LAST REPORT." closes an entry, but can be read as the start of the next district's name.
            ended = bool(_LAST.search(f"{prose} {nxt['place'][:16] if nxt else ''}"))
            last = ""
            for kind, *nums in _SERIES.findall(m["series"]):
                kind = last = kind or last  # "CA 4-6-8" carries on from the kind before it
                rows.append((
                    report, week, _clean(head), _clean(m["place"]), m["crop"] or "", kind,
                    *map(_number, nums), outlook(prose), ended,
                ))
    return pd.DataFrame(rows, columns=COLUMNS)


def _read_one(path: Path) -> pd.DataFrame | str:
    try:
        return parse_text(read_text(path), released=path.stem)
    except Exception as e:
        return f"{path.name}: {e}"


def parse_dir(reports: Path, workers: int = 4) -> tuple[pd.DataFrame, list[str]]:
    """Every report in a folder, plus the names of any that could not be read."""
    paths = sorted(p for p in Path(reports).iterdir() if p.suffix.lower() in (".pdf", ".txt") and p.stem >= FIRST_REPORT)
    if len(paths) < 20:
        got = [_read_one(p) for p in paths]
    else:
        with ProcessPoolExecutor(workers) as pool:
            got = list(pool.map(_read_one, paths, chunksize=8))
    return pd.concat([g for g in got if not isinstance(g, str)], ignore_index=True), [g for g in got if isinstance(g, str)]
