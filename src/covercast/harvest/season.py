"""How many visa workers to contract, ten weeks before anyone knows the season.

No forecast helps that far out, so this is a bet, not a prediction. Too many
workers and the farm pays the up-front cost plus at least three-fourths of the
contract hours, picked or not. Too few and it pays extra for every hour it is
short. The number to contract is the one with the lowest average cost across
the ways the season could plausibly go.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .forecast import SETTLE
from .panel import Panel

LEAD_WEEKS = 10  # H-2A job orders are filed 60-75 days before the start date (20 CFR 655.121)
MAX_WEEKS = 40
MIN_WEEKS = 6
WINDOW_SHARE = 0.25  # the contract covers weeks that usually need at least this share of the peak
CREWS = np.arange(0, 201)


@dataclass(frozen=True)
class ContractCosts:
    """up_front is an assumption covering fees, travel and housing. guarantee is the H-2A three-fourths rule."""

    wage: float = 24.42
    hours: float = 40.0
    up_front: float = 3000.0
    guarantee: float = 0.75
    under_multiplier: float = 2.0


def season_cost(crew: np.ndarray | float, need: np.ndarray, c: ContractCosts) -> np.ndarray:
    """Total picking cost of a season for each crew size. `need` is workers needed per week, (..., weeks)."""
    h = np.atleast_1d(np.asarray(crew, float))
    need = np.asarray(need, float)
    n = need[..., None, :]
    worked = np.minimum(h[:, None], n).sum(-1)
    paid = np.maximum(worked, c.guarantee * h * need.shape[-1])
    short = np.maximum(n - h[:, None], 0).sum(-1)
    return c.up_front * h + c.wage * c.hours * (paid + c.under_multiplier * short)


def cheapest(scenarios: np.ndarray, c: ContractCosts) -> float:
    """Crew size with the lowest average cost over scenarios, (n, weeks)."""
    return float(CREWS[int(np.argmin(season_cost(CREWS, np.atleast_2d(scenarios), c).mean(0)))])


def _filled(v: np.ndarray) -> np.ndarray:
    """Interpolates gaps of up to three weeks (a missing report). Longer gaps stay unknown.

    Weeks after a "LAST REPORT" are already zero. What is still missing is a
    district that vanished or appeared without a note, which may be a rename.
    """
    x = pd.Series(v, dtype=float)
    gap = x.isna()
    size = gap.groupby((~gap).cumsum()).transform("sum")
    return x.where(~(gap & (size <= 3)), x.interpolate(limit_area="inside")).to_numpy()


def _year_weeks(k: int) -> int:
    return round(k * 365.25 / 7)


def window(history: np.ndarray, t: int) -> tuple[int, int] | None:
    """(start, weeks) of the next contract that starts LEAD_WEEKS after t, or None if none starts then.

    `history` is one district's known weekly volumes up to t. The window is the
    block of weeks around the usual peak where the average past year needed at
    least WINDOW_SHARE of that peak.
    """
    v = _filled(history)
    years = [v[t + 1 - _year_weeks(k + 1) : t + 1 - _year_weeks(k)][:52] for k in range(6) if t + 1 - _year_weeks(k + 1) >= 0]
    if not years:
        return None
    known = [~np.isnan(y) for y in years]
    # curve[j] is the usual volume in week t+1+j, over the years where it is known
    curve = np.nansum(years, axis=0) / np.maximum(np.sum(known, axis=0), 1)
    if curve.max() <= 0:
        return None
    on = curve >= WINDOW_SHARE * curve.max()
    if on.all():
        on[np.argsort(curve)[: 52 - MAX_WEEKS]] = False
    peak = int(curve.argmax())
    a = b = peak
    while b - a + 1 < MAX_WEEKS and on[(a - 1) % 52] and a - 1 > peak - 52:
        a -= 1
    while b - a + 1 < MAX_WEEKS and on[(b + 1) % 52]:
        b += 1
    start = a % 52
    weeks = b - a + 1
    if start != LEAD_WEEKS - 1 or weeks < MIN_WEEKS:
        return None
    return t + 1 + start, weeks


def past_seasons(v: np.ndarray, start: int, weeks: int, t: int) -> list[np.ndarray]:
    """The same contract weeks in earlier years, newest first, where all of them were over by week t and known."""
    out = []
    for k in range(1, 7):
        a = start - _year_weeks(k)
        if a < 0:
            break
        if a + weeks - 1 <= t and not np.isnan(v[a : a + weeks]).any():
            out.append(v[a : a + weeks])
    return out


def season_change(old: np.ndarray, new: np.ndarray) -> tuple[float, int] | None:
    """How one season differed from the one before: size ratio, and shift in weeks of its midpoint."""
    if old.sum() <= 0 or new.sum() <= 0:
        return None
    mid = lambda x: float((np.arange(len(x)) * x).sum() / x.sum())  # noqa: E731
    return float(new.sum() / old.sum()), int(np.clip(round(mid(new) - mid(old)), -6, 6))


def _shift(curve: np.ndarray, weeks: int) -> np.ndarray:
    # Weeks shifted in from outside the window take the edge value.
    return curve[np.clip(np.arange(len(curve)) - weeks, 0, len(curve) - 1)]


def scenarios(seasons: list[np.ndarray], changes: list[tuple[float, int]]) -> np.ndarray:
    """Ways next season could go: last season resized and shifted the way seasons have changed elsewhere, and
    each earlier season of this district as it was. The two groups carry equal weight."""
    last = seasons[0]
    moved = np.array([r * _shift(last, d) for r, d in changes]) if changes else last[None]
    own = np.array(seasons)
    reps = max(1, round(len(moved) / len(own)))
    return np.vstack([moved, np.repeat(own, reps, axis=0)])


def decisions(panel: Panel, costs: ContractCosts, min_seasons: int = 2) -> pd.DataFrame:
    """Every contract decision the data allows, each made with only what was printed by then."""
    S, T = panel.shape
    truth = np.array([_filled(v) for v in panel.truth()])
    out = []
    for t in range(_year_weeks(1), T):
        k = panel.known(t)
        found = [(s, w) for s in range(S) if (w := window(k[s], t))]
        if not found:
            continue
        filled = {s: _filled(k[s]) for s in range(S)}
        for s, (start, weeks) in found:
            seasons = past_seasons(filled[s], start, weeks, t)
            if len(seasons) < min_seasons or start + weeks + SETTLE > T or seasons[0].max() <= 0:
                continue
            if np.isnan(truth[s, start : start + weeks]).any():
                continue
            # Year-to-year changes everywhere, over these same calendar weeks, that were already over.
            changes = []
            for other in range(S):
                o = past_seasons(filled[other], start, weeks, t)
                changes += [c for new, old in zip(o, o[1:]) if min(new.max(), old.max()) >= 20 and (c := season_change(old, new))]
            scale = 100.0 / seasons[0].max()
            past = [x * scale for x in seasons]
            actual = truth[s, start : start + weeks] * scale
            crews = {
                "last_peak": 100.0,
                "last_average": float(round(past[0].mean())),
                "last_best": cheapest(past[0], costs),
                "spread": cheapest(scenarios(past, changes), costs),
                "hindsight": cheapest(actual, costs),
            }
            for m, h in crews.items():
                out.append((s, panel.series["district"].iloc[s], t, panel.weeks[start], weeks, len(seasons), m, h, float(season_cost(h, actual, costs)[0])))
    return pd.DataFrame(out, columns=["s", "district", "t", "start", "weeks", "n_seasons", "method", "crew", "cost"])


def compare(d: pd.DataFrame, a: str, b: str, n_boot: int = 4000, seed: int = 0) -> dict:
    """Mean cost of a minus b per farm-season, resampling districts."""
    w = d.pivot_table(index=["s", "district", "start"], columns="method", values="cost").reset_index()
    g = pd.DataFrame({"d": w[a] - w[b], "b": w[b], "district": w["district"]}).groupby("district").agg(d=("d", "sum"), b=("b", "sum"), n=("d", "size"))
    pick = np.random.default_rng(seed).integers(0, len(g), (n_boot, len(g)))
    boot = g["d"].to_numpy()[pick].sum(1) / g["n"].to_numpy()[pick].sum(1)
    lo, hi = np.quantile(boot, [0.025, 0.975])
    return {"a": a, "b": b, "diff": float(g["d"].sum() / g["n"].sum()), "ci": [float(lo), float(hi)],
            "pct": float(g["d"].sum() / g["b"].sum()), "seasons": int(g["n"].sum()), "districts": int(len(g)),
            "seasons_won": int((w[a] < w[b]).sum()), "seasons_tied": int((w[a] == w[b]).sum())}
