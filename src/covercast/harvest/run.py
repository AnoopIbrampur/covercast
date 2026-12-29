"""Runs the three tests in docs/HARVEST_PROTOCOL.md and writes what they found."""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd
from threadpoolctl import threadpool_limits

from . import forecast as F
from . import season as S
from .crew import CrewCosts
from .panel import Panel

DEV = ("2021-01-01", "2023-01-01")  # paper rules and settings are picked here
TEST = ("2023-01-01", "2030-01-01")
LAST_PDF_WEEK = "2025-09-20"
FRESH = ("2025-09-27", "2030-01-01")  # reports nobody had looked at when the model was frozen
FRESH_LAST_WEEK = "2026-12-26"  # scored once with data up to here; newer reports must not change that result
WARMUP = "2020-06-01"  # forecasts made from here on, so padding has a past to learn from
UNDER = (1.5, 2.0, 3.0)


def _table(scored: pd.DataFrame) -> pd.DataFrame:
    return scored.pivot_table(index="method", columns="h", values="cost", aggfunc="mean").assign(
        all=scored.groupby("method")["cost"].mean()).sort_values("all")


def crew_test(f: pd.DataFrame, under: float, span: tuple[str, str], extra: dict[str, list[str]] | None = None,
              params: dict = F.PARAMS, paper: str | None = None) -> dict:
    """Test 1, and test 2 when `extra` names models with weather columns."""
    costs = CrewCosts(under_multiplier=under)
    models = {"model": F.FEATURES, **(extra or {})}
    pred = F.walk_forward(f, WARMUP, span[1], costs, models, params=params)
    methods = [*F.PAPER_RULES, *models]
    scored = F.score(pred, methods, DEV[0], costs)
    # Development ends where its last outcome was settled before the test period began.
    settled = scored["date"] + pd.to_timedelta(7 * (scored["h"] + F.SETTLE), unit="D")
    dev = scored[(scored["date"] >= DEV[0]) & (settled < DEV[1])]
    best_paper = dev[dev["method"].isin(F.PAPER_RULES)].groupby("method")["cost"].mean().idxmin()
    best_paper = paper or best_paper
    part = dev if span == DEV else scored[(scored["date"] >= span[0]) & (scored["date"] < span[1])]
    out = {"under_multiplier": under, "best_paper_rule_in_dev": best_paper, "cost_per_farm_week": _table(part).round(0).to_dict("index"),
           "model_vs_paper": F.compare(part, "model", best_paper),
           # A grower can see their own season ending, so also without the weeks when it was over.
           "model_vs_paper_in_season": F.compare(part[part["need"] > 0], "model", best_paper), "scored": part}
    for name in extra or {}:
        out[f"{name}_vs_model"] = F.compare(part, name, "model")
    return out


def season_test(panel: Panel, costs: S.ContractCosts, span: tuple[str, str]) -> dict:
    """Test 3."""
    d = S.decisions(panel, costs)
    rules = ["last_peak", "last_average", "last_best"]
    over = d["start"] + pd.to_timedelta(7 * (d["weeks"] + F.SETTLE), unit="D")
    dev = d[(d["start"] >= DEV[0]) & (over < DEV[1])]
    best = dev[dev["method"].isin(rules)].groupby("method")["cost"].mean().idxmin()
    part = dev if span == DEV else d[(d["start"] >= span[0]) & (d["start"] < span[1])]
    return {"up_front": costs.up_front, "under_multiplier": costs.under_multiplier, "best_paper_rule_in_dev": best,
            "cost_per_farm_season": part.groupby("method")[["crew", "cost"]].mean().round(0).to_dict("index"),
            "spread_vs_paper": S.compare(part, "spread", best), "decisions": part}


def run(panel: Panel, weather: dict | None, span: tuple[str, str], out_dir: Path, workers: int = 5,
        params: dict = F.PARAMS, paper: str | None = None) -> dict:
    """`paper` names the paper rule to compare with. Left out, it is the one that was best in development."""
    f = F.dataset(panel)
    extra = {}
    if weather is not None:
        from .weather import add

        f = add(f, weather)
        extra = {"past_weather": F.FEATURES + F.WEATHER_PAST,
                 "perfect_weather": F.FEATURES + F.WEATHER_PAST + F.WEATHER_FUTURE}
    contracts = [S.ContractCosts(up_front=u, under_multiplier=m) for u, m in
                 ((3000, 2.0), (2000, 2.0), (5000, 2.0), (3000, 1.5), (3000, 3.0))]
    # Many small fits: one core each, side by side, longest first.
    with ProcessPoolExecutor(workers, initializer=threadpool_limits, initargs=(1,)) as pool:
        jobs = {u: pool.submit(crew_test, f, u, span, extra if u == 2.0 else None, params, paper) for u in (2.0, 1.5, 3.0)}
        season = [pool.submit(season_test, panel, c, span) for c in contracts]
        crew, season = [jobs[u].result() for u in UNDER], [j.result() for j in season]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    main = next(c for c in crew if c["under_multiplier"] == 2.0)
    main["scored"].to_csv(out_dir / "crew_weeks.csv.gz", index=False)
    season[0]["decisions"].to_csv(out_dir / "contracts.csv.gz", index=False)
    summary = {"span": list(span), "series": len(panel.series),
               "crew": [{k: v for k, v in c.items() if k != "scored"} for c in crew],
               "contract": [{k: v for k, v in c.items() if k != "decisions"} for c in season]}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary
