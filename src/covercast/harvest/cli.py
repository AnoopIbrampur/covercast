from __future__ import annotations

import argparse
from pathlib import Path

from ..config import RESULTS_DIR, ROOT

DATA = ROOT / "data" / "usda_shipping_trends.csv.gz"
OUT = RESULTS_DIR / "harvest"


def add_parser(sub: argparse._SubParsersAction) -> None:
    h = sub.add_parser("harvest", help="harvest crews on farms, from USDA shipment reports")
    hs = h.add_subparsers(dest="harvest_cmd", required=True)
    hs.add_parser("fetch", help="download the weekly USDA reports (about an hour, resumable)")
    hs.add_parser("build", help="turn the downloaded reports into data/usda_shipping_trends.csv.gz")
    hs.add_parser("weather", help="download district weather for the weather test")
    b = hs.add_parser("backtest", help="run the tests in docs/HARVEST_PROTOCOL.md")
    b.add_argument("--split", choices=("dev", "test"), default="dev")
    b.add_argument("--no-weather", action="store_true")
    p = hs.add_parser("plan", help="crew advice for one crop and district")
    p.add_argument("crop")
    p.add_argument("district")
    p.add_argument("--peak-crew", type=float, default=100.0, help="workers you needed in last year's busiest week")
    p.add_argument("--wage", type=float, default=24.42)
    p.add_argument("--under-multiplier", type=float, default=2.0)
    p.add_argument("--up-front", type=float, default=3000.0, help="cost per visa worker before any wages")


def load_panel():
    import pandas as pd

    from .panel import build, covered

    rows = pd.read_csv(DATA, parse_dates=["report", "week_ending"], keep_default_na=True)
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
    elif cmd == "weather":
        from .places import places_for
        from .weather import fetch as fetch_weather

        fetch_weather(places_for(load_panel()))
    elif cmd == "backtest":
        import json

        from .run import DEV, TEST, run

        panel, w = load_panel(), None
        if not args.no_weather:
            from .places import places_for
            from .weather import arrays

            w = arrays(panel, places_for(panel))
        out: Path = OUT / (args.split if w is not None else f"{args.split}_no_weather")
        summary = run(panel, w, DEV if args.split == "dev" else TEST, out)
        print(json.dumps(summary, indent=1, default=str))
    elif cmd == "plan":
        import pandas as pd

        from .crew import CrewCosts
        from .plan import contract_plan, crew_plan, find
        from .season import ContractCosts

        panel = load_panel()
        s = find(panel, args.crop, args.district)
        name = " | ".join(panel.series.iloc[s])
        print(f"{name}, {args.peak_crew:.0f} workers in last year's busiest week, data to {panel.weeks[-1].date()}\n")
        if pd.Timestamp.now() - panel.weeks[-1] > pd.Timedelta(days=21):
            print("The data is out of date, so this shows what the plan would have been then. It is not advice for today.\n")
        c = contract_plan(panel, s, args.peak_crew, ContractCosts(args.wage, up_front=args.up_front, under_multiplier=args.under_multiplier))
        print(f"Next season: {c['weeks']} weeks from about {c['start'].date()}. Contract {c['contract']:.0f} visa workers.")
        print(f"  expected cost ${c['cost']:,.0f}; at last year's peak ({c['last_peak']:.0f}) ${c['last_peak_cost']:,.0f}; "
              f"at last year's average ({c['last_average']:.0f}) ${c['last_average_cost']:,.0f}\n")
        try:
            plan = crew_plan(panel, s, args.peak_crew, CrewCosts(wage=args.wage, under_multiplier=args.under_multiplier))
            print(plan.to_string(index=False))
        except SystemExit as e:
            print(e)
