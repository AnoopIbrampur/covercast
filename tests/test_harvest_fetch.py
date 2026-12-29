from __future__ import annotations

from covercast.harvest.fetch import CRAWL_DELAY, fetch, parse_index


def row(day: str) -> str:
    return (f'<tr><td class="d"><time datetime="{day}T12:00:00Z">x</time>\n </td>\n <td class="f">'
            f'<a href="/files/{day}/FVWTRDS.PDF" class="t">PDF</a></td></tr>')


def fake_site(pages: list[list[str]], newest: str):
    calls = []

    def get(url: str) -> bytes:
        calls.append(url)
        if "page=" in url:
            n = int(url.split("page=")[1])
            days = pages[n] if n < len(pages) else []
            return "".join(map(row, [*days, newest])).encode()
        return b"%PDF " + url.encode()

    return get, calls


def test_index_rows():
    assert parse_index(row("2025-07-18")) == [("2025-07-18", "/files/2025-07-18/FVWTRDS.PDF")]


def test_fetch_stops_at_the_end_waits_and_resumes(tmp_path):
    pages = [["2025-01-29", "2025-01-22"], ["2025-01-15", "2025-01-08"]]
    get, calls = fake_site(pages, newest="2025-01-29")
    waits = []
    fetch(tmp_path, get=get, sleep=waits.append)
    assert sorted(p.name for p in tmp_path.glob("*.pdf")) == [f"2025-01-{d}.pdf" for d in ("08", "15", "22", "29")]
    assert len(waits) == len(calls) and set(waits) == {CRAWL_DELAY}

    before = len(calls)
    fetch(tmp_path, get=get, sleep=waits.append)
    assert len(calls) == before  # everything cached
