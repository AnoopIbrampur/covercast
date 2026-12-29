from __future__ import annotations

import argparse
from pathlib import Path

from ..config import RESULTS_DIR, ROOT

DATA = ROOT / "data" / "usda_shipping_trends.csv.gz"
FEED = ROOT / "data" / "usda_shipping_feed.csv.gz"  # reports after the PDF archive ends
OUT = RESULTS_DIR / "harvest"
STALE_DAYS = 14  # past this, half of a four-week plan is already over


def add_parser(sub: argparse._SubParsersAction) -> None:
    h = sub.add_parser("harvest", help="harvest crews on farms, from USDA shipment reports")
    hs = h.add_subparsers(dest="harvest_cmd", required=True)
    hs.add_parser("fetch", help="download the weekly USDA reports (about an hour, resumable)")
    hs.add_parser("build", help="turn the downloaded reports into data/usda_shipping_trends.csv.gz")
    fd = hs.add_parser("feed", help="newer reports from USDA's data feed into data/usda_shipping_feed.csv.gz (needs a free key)")
    fd.add_argument("--accept", action="store_true", help="save the reports even if they look wrong")
    hs.add_parser("latest", help="print the newest week saved")
    hs.add_parser("weather", help="download district weather for the weather test")
    b = hs.add_parser("backtest", help="run the tests in docs/HARVEST_PROTOCOL.md")
    b.add_argument("--split", choices=("dev", "test", "fresh"), default="dev",
                   help="fresh: reports after September 2025, no weather")
    b.add_argument("--no-weather", action="store_true")
    st = hs.add_parser("site", help="build the farm page of the dashboard from the newest reports")
    st.add_argument("--out", type=Path, default=ROOT / "site" / "harvest")
    p = hs.add_parser("plan", help="crew advice for one crop and district")
    p.add_argument("crop")
    p.add_argument("district")
    p.add_argument("--peak-crew", type=float, default=100.0, help="workers you needed in last year's busiest week")
    p.add_argument("--wage", type=float, default=24.42)
    p.add_argument("--under-multiplier", type=float, default=2.0)
    p.add_argument("--up-front", type=float, default=3000.0, help="cost per visa worker before any wages")


def load_panel(feed: bool = False, until: str | None = None):
    """The PDF reports, and with `feed` also the newer ones, up to the week `until`."""
    import pandas as pd

    from .panel import build, covered

    rows = pd.read_csv(DATA, parse_dates=["report", "week_ending"], keep_default_na=True)
    if feed:
        from .feed import splice
        from .run import LAST_PDF_WEEK

        rows = splice(rows, pd.read_csv(FEED, parse_dates=["report", "week_ending"]), LAST_PDF_WEEK)
    if until:
        rows = rows[rows["week_ending"] <= until].copy()
    rows["outlook"] = rows["outlook"].fillna("none")
    return covered(build(rows), before="2023-01-01")


def dispatch(args: argparse.Namespace) -> None:
    cmd = args.harvest_cmd
    if cmd == "fetch":
        from .fetch import fetch

        print(f"reports in {fetch()}")
    elif cmd == "build":
        from .fetch import TRENDS_DIR
        from .parse import parse_dir

        rows, failed = parse_dir(TRENDS_DIR)
        DATA.parent.mkdir(exist_ok=True)
        rows.to_csv(DATA, index=False)
        print(f"{rows['week_ending'].nunique()} weeks, {len(rows):,} rows -> {DATA.relative_to(ROOT)}")
        for line in failed:
            print("could not read", line)
    elif cmd == "feed":
        import pandas as pd

        from .feed import fetch, problems, read_dir, refresh, settled_week
        from .run import FRESH_LAST_WEEK, LAST_PDF_WEEK

        saved = pd.read_csv(FEED, parse_dates=["report", "week_ending"]) if FEED.exists() else None
        settled = None if saved is None else settled_week(saved, FRESH_LAST_WEEK)
        rows = read_dir(fetch(since=settled))
        rows = rows[rows["week_ending"] > LAST_PDF_WEEK]
        if saved is not None:
            rows = refresh(saved, rows, settled)
            wrong = problems(saved, rows, pd.Timestamp.now())
            print(*wrong, sep="\n", end="\n" if wrong else "")
            if wrong and not args.accept:
                raise SystemExit("Nothing saved. If the report is right, run this again with --accept.")
        rows.to_csv(FEED, index=False, compression={"method": "gzip", "mtime": 1})  # same data, same file
        print(f"{rows['week_ending'].nunique()} weeks after {LAST_PDF_WEEK}, {len(rows):,} rows -> {FEED.relative_to(ROOT)}")
    elif cmd == "latest":
        import pandas as pd

        print(pd.read_csv(FEED, usecols=["week_ending"])["week_ending"].max())
    elif cmd == "weather":
        from .places import places_for
        from .weather import fetch as fetch_weather

        fetch_weather(places_for(load_panel()))
    elif cmd == "backtest":
        import json

        from .run import DEV, FRESH, FRESH_LAST_WEEK, TEST, run

        fresh = args.split == "fresh"
        panel, w = load_panel(feed=fresh, until=FRESH_LAST_WEEK if fresh else None), None
        if not (args.no_weather or fresh):
            from .places import places_for
            from .weather import arrays

            w = arrays(panel, places_for(panel))
        out: Path = OUT / (args.split if fresh or w is not None else f"{args.split}_no_weather")
        summary = run(panel, w, {"dev": DEV, "test": TEST, "fresh": FRESH}[args.split], out, paper="blend" if fresh else None)
        print(json.dumps(summary, indent=1, default=str))
    elif cmd == "site":
        import json

        from .site import build as build_site

        fresh = json.loads((OUT / "fresh" / "summary.json").read_text())
        tested = next(c for c in fresh["crew"] if c["under_multiplier"] == 2.0)["model_vs_paper_in_season"]
        print(f"wrote {build_site(load_panel(feed=True), tested, STALE_DAYS, args.out)}")
    elif cmd == "plan":
        import pandas as pd

        from .crew import CrewCosts
        from .plan import contract_plan, crew_plan, find
        from .season import ContractCosts

        panel = load_panel(feed=True)
        s = find(panel, args.crop, args.district)
        name = " | ".join(panel.series.iloc[s])
        print(f"{name}, {args.peak_crew:.0f} workers in last year's busiest week, data to {panel.weeks[-1].date()}\n")
        if pd.Timestamp.now() - panel.weeks[-1] > pd.Timedelta(days=STALE_DAYS):
            print("The data is out of date, so this shows what the plan would have been then. It is not advice for today.\n"
                  "Refresh it with: covercast harvest feed\n")
        try:
            c = contract_plan(panel, s, args.peak_crew, ContractCosts(args.wage, up_front=args.up_front, under_multiplier=args.under_multiplier))
            if c["too_soon"] is not None:
                print(f"The season starting about {c['too_soon'].date()} is too close: visa workers have to be requested about ten weeks ahead.")
            print(f"Next season{' to plan for' if c['too_soon'] is not None else ''}: {c['weeks']} weeks from about {c['start'].date()}. "
                  f"Contract {c['contract']:.0f} visa workers.\n"
                  f"  expected cost ${c['cost']:,.0f}; at last season's peak ({c['last_peak']:.0f}) ${c['last_peak_cost']:,.0f}; "
                  f"at last season's average ({c['last_average']:.0f}) ${c['last_average_cost']:,.0f}\n"
                  f"  Last season here is the one from about {c['last_season'].date()}. "
                  "In tests this did about as well as simply using its average.\n")
        except SystemExit as e:
            print(f"{e}\n")
        try:
            plan = crew_plan(panel, s, args.peak_crew, CrewCosts(wage=args.wage, under_multiplier=args.under_multiplier))
            print(plan.to_string(index=False))
            print("\nlow to high held about 80% of past outcomes. The first week is already under way and was not scored in the tests.")
        except SystemExit as e:
            print(e)
