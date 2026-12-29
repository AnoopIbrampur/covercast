"""Build the farm page of the dashboard (site/harvest/), from USDA's real reports.

Everything is worked out for a farm that needed 100 workers in its busiest
week. Crew and cost grow in step with the farm, so the page only multiplies.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..site import page
from . import plan as P
from .crew import CrewCosts
from .forecast import YEAR
from .panel import Panel
from .season import LEAD_WEEKS, ContractCosts

TEMPLATE = Path(__file__).with_name("site_template.html")
MIN_PLANS = 8  # in the two years to December 2026 a report never gave fewer than 15

CROPS = {"GREENS, KALE": "Kale", "PEPPERS, BELL TYPE": "Bell peppers", "SQUASH, ZUCCHINI": "Zucchini"}
PLACES = {
    "IMPERIAL AND COACHELLA VALLEYS CA WESTERN AZ AND MEXICO CROSSINGS": "Imperial and Coachella Valleys, western Arizona and Mexico crossings",
    "IMPERIAL COACHELLA AND PALO VERDE VALLEYS CALIFORNIA": "Imperial, Coachella and Palo Verde Valleys, California",
}
STATES = ("NORTH CAROLINA", "SOUTH CAROLINA", "NEW YORK", "ARIZONA", "CALIFORNIA", "FLORIDA", "GEORGIA", "MICHIGAN", "TEXAS")
DIRECTIONS = {"NORTH", "SOUTH", "EASTERN", "WESTERN", "CENTRAL", "SOUTHERN", "NORTHERN", "AND"}


def crop_name(raw: str) -> str:
    """LETTUCE, ICEBERG -> Iceberg lettuce"""
    if raw in CROPS:
        return CROPS[raw]
    kind, _, variety = raw.partition(", ")
    return f"{variety.removesuffix(' TYPE')} {kind}".strip().capitalize()


def place_name(raw: str) -> str:
    """SANTA MARIA CALIFORNIA -> Santa Maria, California"""
    if raw in PLACES:
        return PLACES[raw]
    title = lambda x: x.title().replace(" And ", " and ")  # noqa: E731
    state = next((s for s in STATES if raw.endswith(s)), "")
    area = raw.removesuffix(state).strip()
    return title(f"{area} {state}".strip()) if set(area.split()) <= DIRECTIONS else f"{title(area)}, {title(state)}"


def _numbers(v: np.ndarray) -> list[float | None]:
    return [None if np.isnan(x) else round(float(x), 2) for x in v]


def _visa(panel: Panel, s: int, costs: ContractCosts) -> dict:
    try:
        c = P.contract_plan(panel, s, 100.0, costs)
    except SystemExit as e:
        return {"why_not": str(e)}
    day = lambda d: None if d is None else str(d.date())  # noqa: E731
    return {"start": day(c["start"]), "weeks": c["weeks"], "too_soon": day(c["too_soon"]), "last_season": day(c["last_season"]),
            **{k: round(c[k], 2) for k in ("contract", "cost", "last_average", "last_average_cost", "last_peak", "last_peak_cost")}}


def payload(panel: Panel, tested: dict, stale_days: int, crew: CrewCosts = CrewCosts(), visa: ContractCosts = ContractCosts()) -> dict:
    """`tested` is the model against the best paper rule in the fresh test, harvest weeks only."""
    t = panel.shape[1] - 1
    known, plans = panel.known(t), dict(tuple(P.crew_plans(panel, crew, t).groupby("s")))
    rule = tested["diff"] / tested["pct"]
    pairs = []
    for s, (crop, place) in enumerate(panel.series[["commodity", "district"]].itertuples(index=False)):
        year = known[s, t - YEAR + 1 : t + 1]
        peak = np.nanmax(year) if np.isfinite(year).any() else 0.0
        unit = 100.0 / peak if peak > 0 else np.nan
        mine = plans.get(s)
        pairs.append({
            "crop": crop_name(crop), "place": place_name(place), "volume": round(float(np.nan_to_num(known[s, t])), 1),
            # Workers needed, as the reports would put it: the last 52 weeks, then the same weeks and the next four a year before.
            "past": _numbers(year * unit), "year_ago": _numbers(known[s, t - 2 * YEAR + 1 : t - YEAR + 5] * unit),
            "plan": None if mine is None else [{k: round(float(w[k]), 4) for k in ("crew", "low", "high")} for w in mine.to_dict("records")],
            "why_not": P.why_no_crew_plan(panel, s, t) if mine is None else None,
            "visa": _visa(panel, s, visa),
        })
    return {
        "meta": {"data_to": str(panel.weeks[t].date()), "stale_days": stale_days, "wage": crew.wage, "under_multiplier": crew.under_multiplier,
                 "up_front": visa.up_front, "lead_weeks": LEAD_WEEKS,
                 "tested": {"saved": round(-tested["pct"], 4), "range": sorted(round(-x / rule, 4) for x in tested["ci"]),
                            "months_won": tested["months_won"], "months": tested["months"], "n": tested["n"]}},
        "pairs": pairs,
    }


def build(panel: Panel, tested: dict, stale_days: int, out_dir: Path) -> Path:
    data = payload(panel, tested, stale_days)
    if (n := sum(pair["plan"] is not None for pair in data["pairs"])) < MIN_PLANS:
        raise SystemExit(f"Only {n} districts have a weekly plan, so something is wrong with the data. The page was not built.")
    text = json.dumps(data, separators=(",", ":"), allow_nan=False)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "data.json").write_text(text)
    (out_dir / "index.html").write_text(page(TEMPLATE, text))
    return out_dir / "index.html"
