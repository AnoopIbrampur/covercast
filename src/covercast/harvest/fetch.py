"""Download USDA's weekly "National Shipping Point Trends" reports.

The archive is public and needs no account. Its robots.txt asks for ten
seconds between requests, so a full download takes about an hour. Everything
is cached: stopping and restarting picks up where it left off.
"""

from __future__ import annotations

import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..config import RAW_DIR
from ..weather import _ssl_context

BASE = "https://esmis.nal.usda.gov"
INDEX = f"{BASE}/publication/fresh-fruit-and-vegetable-national-shipping-point-trends?page={{}}"
CRAWL_DELAY = 10.0
TRENDS_DIR = RAW_DIR / "usda_trends"

_ROW = re.compile(
    r'<time datetime="(\d{4}-\d\d-\d\d)T[^>]*>[^<]*</time>\s*</td>\s*<td[^>]*>\s*<a href="([^"]+/FVWTRDS\.(?:PDF|TXT))"',
    re.I,
)


def parse_index(html: str) -> list[tuple[str, str]]:
    """(release date, file path) for every report on one index page."""
    return _ROW.findall(html)


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research script)"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60, context=_ssl_context()) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429 or attempt == 4:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 4:
                raise
        time.sleep(CRAWL_DELAY * 2 ** (attempt + 1))
    raise AssertionError("unreachable")


def fetch(out_dir: Path = TRENDS_DIR, get=_get, sleep=time.sleep) -> Path:
    out_dir = Path(out_dir)
    pages = out_dir / "index"
    pages.mkdir(parents=True, exist_ok=True)
    releases: dict[str, str] = {}
    page = 0
    while True:
        cached = pages / f"p{page}.html"
        if not cached.exists():
            cached.write_bytes(get(INDEX.format(page)))
            sleep(CRAWL_DELAY)
        # Every page also repeats the newest report, so the archive has ended
        # when a page adds nothing new, not when a page is empty.
        new = [(day, path) for day, path in parse_index(cached.read_text(errors="replace")) if day not in releases]
        if not new:
            break
        releases.update(new)
        page += 1
    # Every other week first: each report covers three weeks, so half the files
    # already give a gap-free history if the download is cut short.
    days = sorted(releases)
    order = days[::2] + days[1::2]
    for i, day in enumerate(order, 1):
        path = releases[day]
        dest = out_dir / f"{day}{Path(path).suffix.lower()}"
        if dest.exists():
            continue
        part = dest.with_suffix(".part")
        try:
            part.write_bytes(get(path if path.startswith("http") else BASE + path))
        except urllib.error.HTTPError as e:
            # One missing report leaves no gap: its neighbours cover the same weeks.
            print(f"{day}: HTTP {e.code}, skipped", flush=True)
            sleep(CRAWL_DELAY)
            continue
        part.rename(dest)
        if i % 20 == 0:
            print(f"{i}/{len(order)} reports", flush=True)
        sleep(CRAWL_DELAY)
    return out_dir


if __name__ == "__main__":
    print(f"reports in {fetch()}")
