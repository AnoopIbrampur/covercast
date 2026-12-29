"""Advice for one farm: crew for the coming weeks, and how many visa workers to contract."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import forecast as F
from . import season as S
from .crew import CrewCosts, best_padding
from .panel import Panel


def find(panel: Panel, crop: str, district: str) -> int:
    s = panel.series
    hit = s[s["commodity"].str.contains(crop, case=False, regex=False) & s["district"].str.contains(district, case=False, regex=False)]
    if len(hit) != 1:
        known = "\n".join(f"  {c} | {d}" for c, d in (hit if len(hit) else s).itertuples(index=False))
        raise SystemExit(f"{len(hit)} matches for {crop!r} in {district!r}. Choose from:\n{known}")
    return int(hit.index[0])


def why_no_crew_plan(panel: Panel, s: int, t: int) -> str:
    """The reason forecast.features_at leaves this district out of report t, in words."""
    k = panel.known(t)[s]
    year = k[max(0, t - F.YEAR + 1) :]
    if not np.nan_to_num(k[t]) > 0:
        return f"No harvest reported here for the week ending {panel.weeks[t].date()}, so there is nothing to project from."
    if panel.ended[s, t]:
        return "USDA has marked this as the season's last report."
    if np.nanmax(year) < F.MIN_PEAK:
        return "Too small to plan: USDA rounds to 100,000 lb, which is too coarse for a district this size."
    return "Too little known history in the past year to plan from."


def crew_plans(panel: Panel, costs: CrewCosts, t: int | None = None) -> pd.DataFrame:
    """Crew for each of the next four weeks, everywhere there is something to project from, before rounding.

    low and high are the range that held the outcome 80% of the time so far.
    """
    t = panel.shape[1] - 1 if t is None else t
    f = F.dataset(panel)
    settled = f[(f["t"] + f["h"] + F.SETTLE <= t) & f["y"].notna()]
    now = f[f["t"] == t]
    # Range and padding come from forecasts of the last year made by a model that had not seen it.
    recent = settled["t"] >= t - F.YEAR
    held = settled[recent]
    older = settled[settled["t"] + settled["h"] + F.SETTLE <= t - F.YEAR]
    out = []
    level = {q: (F.fit(older, F.FEATURES, q), F.fit(settled, F.FEATURES, q)) for q in (0.5, costs.critical_ratio)}
    for h in F.HORIZONS:
        hh, nn = held[held["h"] == h], now[now["h"] == h]
        old, new = level[costs.critical_ratio]
        k = best_padding(F.crew_from_growth(hh, old.predict(hh[F.FEATURES]), costs), F.needed(hh, costs), costs)
        old_mid, new_mid = level[0.5]
        err = hh["y"].to_numpy() - old_mid.predict(hh[F.FEATURES])
        lo, hi = (F.crew_from_growth(nn, new_mid.predict(nn[F.FEATURES]) + np.quantile(err, q), costs) for q in (0.1, 0.9))
        crew = k * F.crew_from_growth(nn, new.predict(nn[F.FEATURES]), costs)
        out.append(pd.DataFrame({"s": nn["s"].to_numpy(), "h": h, "week_ending": panel.weeks[t] + pd.Timedelta(weeks=h),
                                 "crew": crew, "low": lo, "high": hi}))
    return pd.concat(out, ignore_index=True)


def crew_plan(panel: Panel, s: int, peak_crew: float, costs: CrewCosts, t: int | None = None) -> pd.DataFrame:
    """The same for one district, in whole workers."""
    t = panel.shape[1] - 1 if t is None else t
    if s not in set(F.features_at(panel, t).get("s", [])):
        raise SystemExit(why_no_crew_plan(panel, s, t))
    plans = crew_plans(panel, CrewCosts(costs.wage, costs.hours, costs.under_multiplier, peak_crew), t)
    mine = plans[plans["s"] == s].reset_index(drop=True)
    return mine[["week_ending"]].join(mine[["crew", "low", "high"]].round().astype(int))


def contract_plan(panel: Panel, s: int, peak_crew: float, costs: S.ContractCosts) -> dict:
    """Visa workers for the next season, with what the answer costs against simple rules."""
    T = panel.shape[1]
    printed = np.flatnonzero(~np.isnan(panel.prints[s]).all(axis=1))
    if printed[-1] < T - F.YEAR:
        raise SystemExit(f"USDA last reported this crop here for the week ending {panel.weeks[printed[-1]].date()}. "
                         "It may be listed under another area now, so there is no recent season to plan from.")
    filled = [S._filled(v) for v in panel.truth()]
    # The next start date can be up to a year out; act as if the decision fell ten weeks before it.
    found = next((w for t in range(T - 1, max(T - 54, 0), -1) if (w := S.window(panel.known(t)[s], t))), None)
    if found is None:
        raise SystemExit("No clear season for this crop and district, so no visa-worker number.")
    start, weeks = found
    soon = None  # a season that is coming up, but too close to file for
    while start < T - 1 + S.LEAD_WEEKS:
        if start > T - 1:
            soon = panel.weeks[0] + pd.Timedelta(weeks=start)
        start += 52
    seasons = S.past_seasons(filled[s], start, weeks, T - 1)
    if not seasons:
        raise SystemExit("No complete past season for this crop and district.")
    ago = next(a for k in range(1, 7) if (a := start - S._year_weeks(k)) + weeks - 1 <= T - 1 and not np.isnan(filled[s][a : a + weeks]).any())
    changes = []
    for other in filled:
        o = S.past_seasons(other, start, weeks, T - 1)
        changes += [c for new, old in zip(o, o[1:]) if min(new.max(), old.max()) >= 20 and (c := S.season_change(old, new))]
    # Worked out for a farm that peaks at 100 and then resized, since every cost grows in step with the farm.
    scale, size = 100.0 / seasons[0].max(), peak_crew / 100.0
    past = [x * scale for x in seasons]
    sc = S.scenarios(past, changes)
    pick = S.cheapest(sc, costs)
    usual = float(round(past[0].mean()))
    average = lambda h: size * float(S.season_cost(h, sc, costs).mean())  # noqa: E731
    return {"too_soon": soon, "start": panel.weeks[0] + pd.Timedelta(weeks=start), "weeks": weeks, "seasons": len(seasons),
            "last_season": panel.weeks[ago], "contract": size * pick,
            "cost": average(pick), "last_peak": float(peak_crew), "last_peak_cost": average(100.0),
            "last_average": size * usual, "last_average_cost": average(usual)}
