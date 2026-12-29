"""The same weekly report from USDA's data feed, for reports the PDF archive does not have.

My Market News report 1662 carries the figures as columns instead of prose. The
rows made here match the ones parse.py makes, with one more column. The feed
leaves out the "LAST REPORT" note, so `closing` marks an entry whose text reads
like the end of a season. panel.py decides whether it was, once the district
has gone quiet.

Needs a free key from https://mymarketnews.ams.usda.gov, in the environment or
in a .env file, as USDA_API_KEY. The key is only ever sent to USDA.
"""

from __future__ import annotations

import base64
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import ROOT
from .parse import _LAST, COLUMNS, _number, outlook, saturday_before, week_ending

URL = "https://marsapi.ams.usda.gov/services/v1.2/reports/1662"
FEED_DIR = ROOT / "artifacts" / "raw" / "usda_feed"
FIRST_YEAR = 2021
TRACE = 0.25  # "less than 50,000 lbs", as in the PDF reader
KINDS = ("Shipments", "Crossings", "Imports")
# The desert regions have their figures in the text: "Shipments AZ 48-39-28, CA 7-5-4, Crossings 17-16-11 --- Movement ...".
# It is typed by hand, so commas for dashes, "Crossing", and a dash lost after an asterisk all occur.
_N = r"(\d+\s*\*?|#\s*\*?|U\s*\*?)"
_IN_TEXT = re.compile(rf"(?:(Shipments|Crossing|Import)s?\s*)?(?:(?:AZ|CA|TX)\s+)?{_N}(?:\s*[-,]\s*|(?<=\*)){_N}(?:\s*[-,]\s*|(?<=\*)){_N}(?!\d)")
_PROSE = re.compile(r"movement|harvest|suppl|trading|expected|wide range|less than", re.I)
_CLOSING = re.compile(r"finish|decreas|complet|season (?:is )?(?:over|end)", re.I)


def api_key(env_file: Path = ROOT / ".env") -> str:
    key = os.environ.get("USDA_API_KEY", "").strip()
    if not key and Path(env_file).exists():
        for line in Path(env_file).read_text().splitlines():
            if line.startswith("USDA_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("\"'")
    if not key:
        raise SystemExit("No USDA_API_KEY in the environment or in .env.")
    return key


def _get(section: str, query: str, key: str, tries: int = 3) -> list[dict]:
    import certifi

    url = f"{URL}/{urllib.parse.quote(section)}?{urllib.parse.urlencode({'q': query})}"
    token = base64.b64encode(f"{key}:".encode()).decode()
    request = urllib.request.Request(url, headers={"Authorization": f"Basic {token}", "User-Agent": "covercast-research"})
    for left in reversed(range(tries)):
        try:
            with urllib.request.urlopen(request, timeout=120, context=ssl.create_default_context(cafile=certifi.where())) as r:
                got = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            if e.code in (401, 403) or not left:
                raise SystemExit(f"USDA's feed answered {e.code}.") from None
        except (urllib.error.URLError, TimeoutError):
            if not left:
                raise SystemExit("USDA's feed did not answer.") from None
        time.sleep(5)
    if got["stats"]["returnedRows"] != got["stats"]["totalRows"]:
        raise SystemExit("USDA's feed cut the answer short.")
    return got["results"]


def fetch(out_dir: Path = FEED_DIR, today: pd.Timestamp | None = None, since: pd.Timestamp | None = None) -> Path:
    """Half a year per file. Finished half-years are not asked for again, nor those that ended before `since`."""
    out_dir, key = Path(out_dir), api_key()
    out_dir.mkdir(parents=True, exist_ok=True)
    today = pd.Timestamp.now().normalize() if today is None else today
    for year in range(FIRST_YEAR, today.year + 1):
        for half, (a, b) in enumerate((("01/01", "06/30"), ("07/01", "12/31")), 1):
            start, end = pd.Timestamp(f"{a}/{year}"), pd.Timestamp(f"{b}/{year}")
            path = out_dir / f"{year}h{half}.json"
            # Late corrections arrive within a few weeks, so a half-year is final a month after it ends.
            if start > today or (since is not None and end < since) or (path.exists() and today > end + pd.Timedelta(days=31)):
                continue
            span = f"report_begin_date={a}/{year}:{b}/{year}"
            got = {"header": _get("Report Header", span, key), "details": _get("Report Details", span, key)}
            part = path.with_suffix(".part")
            part.write_text(json.dumps(got))
            part.replace(path)
    return out_dir


def week_of(header: dict) -> tuple[pd.Timestamp, pd.Timestamp]:
    """(report date, Saturday the newest figures run to), by the same vote as the PDF reader."""
    begin, out = pd.Timestamp(header["report_begin_date"]), pd.Timestamp(header["published_Date"]).normalize()
    votes = [week_ending(header.get("report_narrative") or ""), saturday_before(begin), saturday_before(out)]
    votes = [v for v in votes if v is not None and v.day_of_week == 5]
    week = next((v for v in votes if votes.count(v) > 1), None)
    if week is None:
        raise ValueError(f"no two dates agree on the week of the {begin.date()} report")
    return out, week


def _figure(value, status) -> float:
    status = status or ""
    if status.startswith("#"):
        return TRACE
    if status.startswith("u ") or value in (None, ""):
        return float("nan")
    return float(str(value).replace(",", ""))


def _kind(name) -> str | None:
    return next((k for k in KINDS if str(name or "").startswith(k)), None)


def in_text(said: str) -> list[tuple[str, list[float]]]:
    """(kind, three figures) for each series typed at the front of an entry's text."""
    prose = _PROSE.search(said)
    out, last = [], ""
    for kind, *nums in _IN_TEXT.findall(said[: prose.start()] if prose else said):
        last = _kind(f"{kind.rstrip('s')}s") if kind else last  # "CA 4-6-8" carries on from the kind before it
        if last:
            out.append((last, [_number(n) for n in nums]))
    return out


def rows_from(header: list[dict], details: list[dict]) -> pd.DataFrame:
    """Feed entries as parse.py rows plus `closing`."""
    when = {h["report_begin_date"]: week_of(h) for h in header}
    out = []
    for d in details:
        report, week = when[d["report_begin_date"]]
        said = d.get("movement_tone") or ""
        ended = any(_LAST.search(d.get(c) or "") for c in ("movement_tone", "trading_tone_detail", "price_tone_detail"))
        closing = not said.strip() or bool(_CLOSING.search(said))
        entry = lambda kind, w: (report, week, d["commodity"].upper(), (d["district"] or "").upper(), d.get("season") or "",  # noqa: E731
                                 kind, *w, outlook(said), ended, closing)
        columns = {_kind(d.get("shipment_type")), _kind(d.get("shipment_comment_type"))} - {None}
        typed = [(kind, w) for kind, w in in_text(said) if kind not in columns]
        out += [entry(kind, w) for kind, w in typed]
        if not columns and not typed:  # listed, without figures
            out.append(entry("Shipments", [np.nan] * 3))
        # An entry can carry a second series, such as the crossings beside a desert region's shipments.
        for kind, figure, status in ((d.get("shipment_type"), "shipments_week{}", "shipment_status_week{}"),
                                     (d.get("shipment_comment_type"), "shipments_comment_week{}", "shipment_comment_status_week{}")):
            if _kind(kind):
                w = [_figure(d.get(figure.format(i)), d.get(status.format(i))) for i in (3, 2, 1)]  # week 3 is the oldest
                out.append(entry(_kind(kind), w))
    return pd.DataFrame(out, columns=[*COLUMNS, "closing"])


def read_dir(feed_dir: Path = FEED_DIR) -> pd.DataFrame:
    got = [json.loads(p.read_text()) for p in sorted(Path(feed_dir).glob("*.json"))]
    return rows_from([h for g in got for h in g["header"]], [d for g in got for d in g["details"]])


def splice(pdf: pd.DataFrame, feed: pd.DataFrame, last_pdf_week: pd.Timestamp | str) -> pd.DataFrame:
    """PDF rows up to a week, feed rows after it."""
    last = pd.Timestamp(last_pdf_week)
    rows = pd.concat([pdf[pdf["week_ending"] <= last], feed[feed["week_ending"] > last]], ignore_index=True)
    return rows.assign(closing=rows["closing"].eq(True))


def settled_week(saved: pd.DataFrame, locked: pd.Timestamp | str) -> pd.Timestamp:
    """The newest saved week that no longer changes. Corrections come within a few weeks, and the scored weeks must never move."""
    return max(pd.Timestamp(locked), saved["week_ending"].max() - pd.Timedelta(weeks=13))


def refresh(saved: pd.DataFrame, new: pd.DataFrame, locked: pd.Timestamp | str) -> pd.DataFrame:
    """Saved rows up to the `locked` week, new rows after it."""
    return pd.concat([saved[saved["week_ending"] <= locked], new[new["week_ending"] > locked]], ignore_index=True)


def _share_restated(before: pd.DataFrame, after: pd.DataFrame) -> float:
    """Every report repeats the two weeks before it. The share of last report's middle week that came back about the same."""
    who = ["commodity", "district", "crop", "kind"]
    a, b = (x.fillna({"crop": ""}).drop_duplicates(who).set_index(who) for x in (before, after))
    both = pd.concat([a["w1"], b["w2"]], axis=1, keys=["then", "now"], join="inner").dropna()
    return float(((both["then"] - both["now"]).abs() <= 0.1 * both["then"].clip(lower=5)).mean()) if len(both) else 0.0


def problems(saved: pd.DataFrame, new: pd.DataFrame, today: pd.Timestamp) -> list[str]:
    """Reasons not to trust an update, in words. Empty when it looks like every other week.

    Over the 65 week-to-week steps to December 2026, rows and figures stayed within
    0.92 to 1.09 of the week before, and at least 89% of figures came back the same.
    Volume is not checked, because real weeks have swung from 0.58 to 1.53.
    """
    had, has = set(saved["week_ending"]), set(new["week_ending"])
    found = [f"The week ending {w.date()} has disappeared." for w in sorted(had - has)]
    weeks = sorted(has)
    for week in sorted(has - had):
        name = f"The week ending {week.date()}"
        if week.day_of_week != 5 or week > today:
            found.append(f"{name} is not a Saturday that has passed.")
            continue
        if week < max(had):
            continue  # a report that turned up late, between weeks already saved
        last = weeks[weeks.index(week) - 1]
        a, b = new[new["week_ending"] == last], new[new["week_ending"] == week]
        for what, x, y in (("entries", len(a), len(b)), ("figures", a["w0"].notna().sum(), b["w0"].notna().sum())):
            if not 0.8 * x <= y <= 1.25 * x:
                found.append(f"{name} has {y} {what}, against {x} the week before.")
        if week - last == pd.Timedelta(days=7) and (same := _share_restated(a, b)) < 0.7:
            found.append(f"{name} repeats only {same:.0%} of the figures in the report before it.")
    return found
