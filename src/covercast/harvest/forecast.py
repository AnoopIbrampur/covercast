"""Weekly crew forecasts, one to four weeks ahead: paper rules and a model.

Everything is a growth forecast. With V0 the latest week in the report, a
method predicts log(V_h / V0), so a small district and a large one share a
scale, and "same as last week" is simply zero.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .crew import PAD_GRID, CrewCosts, crew_cost
from .panel import Panel

HORIZONS = (1, 2, 3, 4)
SCORED = (2, 3, 4)  # week 1 has already started when the report comes out
YEAR = 52
# Volumes are printed as whole units of 100,000 lb. Below a 20-unit peak the
# rounding alone is over 5% of the crew, so those districts are not scored.
MIN_KNOWN = 39  # of the past 52 weeks
MIN_PEAK = 20.0
EPS = 0.5
# A week's figure is printed three times. The outcome counts as known, for
# training or for tuning, only once the last revision is out.
SETTLE = 2
PAPER_RULES = ("last_week", "last_year_change", "usda_call", "blend")
FEATURES = [
    "h", "level", "level_ly", "g1", "g2", "g4", "ly_change", "ly_change_wide", "ly_gap", "n_ly",
    "call", "weeks_on", "sin", "cos", "commodity",
]
WEATHER_PAST = ["rain_1", "rain_4", "tanom_1", "tanom_4", "heat_1", "frost_1"]
WEATHER_FUTURE = ["rain_f", "tanom_f", "heat_f", "frost_f"]


def _log(v: np.ndarray) -> np.ndarray:
    return np.log(v + EPS)


def _at(k: np.ndarray, j: int) -> np.ndarray:
    return k[:, j] if 0 <= j < k.shape[1] else np.full(k.shape[0], np.nan)


def features_at(panel: Panel, t: int) -> pd.DataFrame:
    """One row per forecastable series and lead time, from what report t and earlier ones said."""
    k = panel.known(t)
    v0 = k[:, t]
    window = k[:, max(0, t - YEAR + 1) : t + 1]
    with np.errstate(all="ignore"):
        peak = np.nanmax(np.where(np.isnan(window), -np.inf, window), axis=1)
    peak = np.where(np.isfinite(peak), peak, np.nan)  # nothing known in the past year
    first_seen = np.where((~np.isnan(k)).any(1), (~np.isnan(k)).argmax(1), t + 1)
    # Once a report says it is the season's last, the next weeks are known to be zero: nothing to forecast.
    ok = (np.nan_to_num(v0) > 0) & (peak >= MIN_PEAK) & (t - first_seen >= YEAR) & ~panel.ended[:, t]
    # The crew is scaled to the busiest week of the past year, so that year has to be mostly known.
    ok &= (~np.isnan(window)).sum(axis=1) >= MIN_KNOWN
    if not ok.any():
        return pd.DataFrame()

    lk = _log(k)
    g = lambda a, b: _at(lk, a) - _at(lk, b)  # noqa: E731

    def from_harvest(a: int, b: int) -> np.ndarray:
        # A change from a week with no harvest is not a rate of growth: 0 to 40 would read as 80-fold.
        return np.where(np.nan_to_num(_at(k, b)) > 0, g(a, b), np.nan)

    on = np.zeros(len(v0))
    alive = np.ones(len(v0), bool)
    for j in range(t, max(-1, t - 40), -1):
        alive &= np.nan_to_num(k[:, j]) > 0
        on += alive

    # The same weeks in earlier years, each also nudged a week either way to
    # allow for early and late seasons.
    out = []
    for h in HORIZONS:
        exact, wide = [], []
        for back in range(YEAR, t + 1, YEAR):
            exact.append(from_harvest(t + h - back, t - back))
            wide += [from_harvest(t + h - back + s, t - back + s) for s in (-1, 0, 1)]
        exact, wide = np.array(exact), np.array(wide)
        seen = (~np.isnan(exact)).sum(0)
        ly = exact[0]
        n_wide = (~np.isnan(wide)).sum(0)
        ly_wide = np.where(n_wide > 0, np.nansum(wide, axis=0) / np.maximum(n_wide, 1), np.nan)
        doy = (panel.weeks[t] + pd.Timedelta(weeks=h)).day_of_year * 2 * np.pi / 365.25
        out.append(pd.DataFrame({
            "s": np.arange(len(v0)), "t": t, "h": h, "v0": v0, "peak": peak,
            "level": lk[:, t] - np.log(peak + EPS), "level_ly": _at(lk, t - YEAR) - np.log(peak + EPS),
            "g1": g(t, t - 1), "g2": g(t, t - 2), "g4": g(t, t - 4),
            "ly_change": ly, "ly_change_wide": ly_wide, "ly_gap": g(t, t - YEAR), "n_ly": seen,
            "call": panel.calls[:, t], "weeks_on": on, "sin": np.sin(doy), "cos": np.cos(doy),
        })[ok])
    return pd.concat(out, ignore_index=True)


def dataset(panel: Panel) -> pd.DataFrame:
    """All forecast rows with their outcomes. `y` is only usable once week t+h has been printed."""
    f = pd.concat([features_at(panel, t) for t in range(panel.shape[1]) if not pd.isna(panel.report_dates[t])], ignore_index=True)
    truth = panel.truth()
    tt = f["t"].to_numpy() + f["h"].to_numpy()
    inside = tt < panel.shape[1]
    actual = np.full(len(f), np.nan)
    actual[inside] = truth[f["s"].to_numpy()[inside], tt[inside]]
    f["actual"] = actual
    f["y"] = _log(f["actual"]) - _log(f["v0"])
    f["commodity"] = pd.Categorical(panel.series["commodity"].to_numpy()[f["s"]]).codes
    f["date"] = panel.weeks[f["t"]]
    return f


def paper_rules(f: pd.DataFrame, past: pd.DataFrame) -> pd.DataFrame:
    """Growth predictions a grower could work out by hand. `past` only sets the size of a USDA up or down."""
    # Where last year says nothing (not yet harvesting), assume no change. Never plan past the
    # busiest week of the past year, which stops a tiny base from blowing up.
    room = _log(f["peak"]) - _log(f["v0"])
    ly = np.minimum(f["ly_change"].fillna(0.0), room)
    known = past.dropna(subset=["y"])
    # "Expected to increase" says a direction, not a size: use how far volumes
    # have typically moved after the same call at the same lead time.
    size = known.assign(call=known["call"].fillna(9)).groupby(["h", "call"])["y"].median()
    idx = pd.MultiIndex.from_arrays([f["h"], f["call"].fillna(9)])
    usda = size.reindex(idx).fillna(0.0).to_numpy()
    return pd.DataFrame({"last_week": 0.0, "last_year_change": ly, "usda_call": usda, "blend": np.log((1 + np.exp(ly)) / 2)}, index=f.index)


PARAMS = dict(learning_rate=0.05, max_iter=200, max_leaf_nodes=8, min_samples_leaf=60, l2_regularization=5.0,
              early_stopping=False, random_state=0)


def fit(train: pd.DataFrame, columns: list[str], quantile: float, params: dict = PARAMS) -> HistGradientBoostingRegressor:
    m = HistGradientBoostingRegressor(loss="quantile", quantile=quantile, categorical_features=[columns.index("commodity")], **params)
    # An error in a district's peak week moves more workers than the same
    # percentage error in a quiet one.
    return m.fit(train[columns], train["y"], sample_weight=(train["v0"] / train["peak"]).clip(0.02, None))


def crew_from_growth(f: pd.DataFrame, growth: np.ndarray, costs: CrewCosts) -> np.ndarray:
    v = np.exp(np.log(f["v0"].to_numpy() + EPS) + np.asarray(growth, float)) - EPS
    return costs.peak_crew * np.clip(v, 0, None) / f["peak"].to_numpy()


def needed(f: pd.DataFrame, costs: CrewCosts) -> np.ndarray:
    return costs.peak_crew * f["actual"].to_numpy() / f["peak"].to_numpy()


def walk_forward(f: pd.DataFrame, start: str, end: str, costs: CrewCosts, models: dict[str, list[str]] | None = None,
                 refit_weeks: int = 8, params: dict = PARAMS) -> pd.DataFrame:
    """Growth predictions for every report week in [start, end), each from strictly earlier outcomes.

    A row from report r is used at report t only if r + h + SETTLE <= t.
    `models` maps a name to its input columns.
    """
    models = {"model": FEATURES} if models is None else models
    due = f["t"] + f["h"] + SETTLE
    target = f[(f["date"] >= pd.Timestamp(start)) & (f["date"] < pd.Timestamp(end))]
    ts = np.sort(target["t"].unique())
    paper = [paper_rules(target[target["t"] == t], f[(due <= t) & f["y"].notna()]) for t in ts]
    out = pd.concat([target, pd.concat(paper)], axis=1)
    first = ts[0]
    for block, rows in target.groupby((target["t"] - first) // refit_weeks):
        # One fit serves the reports of the next few weeks, so it may only use what the first of them knew.
        past = f[(due <= rows["t"].min()) & f["y"].notna()]
        for name, columns in models.items():
            out.loc[rows.index, name] = fit(past, columns, costs.critical_ratio, params).predict(rows[columns])
    return out.reset_index(drop=True)


def score(pred: pd.DataFrame, methods: list[str], start: str, costs: CrewCosts, lookback: int = 104) -> pd.DataFrame:
    """Dollars wasted per farm-week for each padded method, long form.

    Padding is one multiplier per method and lead time, re-tuned at each report
    on outcomes already known by then.
    """
    d = pred[pred["h"].isin(SCORED) & pred["actual"].notna()].copy()
    d = d.sort_values(["h", "t"], kind="stable").reset_index(drop=True)
    need = needed(d, costs)
    first_test = d.loc[d["date"] >= pd.Timestamp(start), "t"].min()
    parts = []
    for m in methods:
        crew = crew_from_growth(d, d[m], costs)
        # Cost of every row at every padding, summed over a sliding window of settled past reports.
        table = crew_cost(crew[:, None] * PAD_GRID[None], need[:, None], costs)
        k = np.ones(len(d))
        for hh in SCORED:
            i = np.flatnonzero(d["h"].to_numpy() == hh)
            t = d["t"].to_numpy()[i]
            total = np.vstack([np.zeros(len(PAD_GRID)), np.cumsum(table[i], axis=0)])
            lo = np.searchsorted(t, t - lookback, side="left")
            hi = np.searchsorted(t, t - hh - SETTLE, side="right")
            best = PAD_GRID[np.argmin(total[hi] - total[np.minimum(lo, hi)], axis=1)]
            k[i] = np.where(hi - lo >= 50, best, 1.0)
        parts.append(pd.DataFrame({"s": d["s"], "t": d["t"], "h": d["h"], "date": d["date"], "method": m, "crew": k * crew,
                                   "need": need, "cost": crew_cost(k * crew, need, costs)})[d["t"] >= first_test])
    return pd.concat(parts, ignore_index=True)


def compare(scored: pd.DataFrame, a: str, b: str, n_boot: int = 4000, seed: int = 0) -> dict:
    """Mean cost of a minus b per farm-week, resampling whole calendar months."""
    w = scored[scored["method"].isin([a, b])].pivot_table(index=["s", "t", "h", "date"], columns="method", values="cost").reset_index()
    month = w["date"].dt.to_period("M").astype(str)
    g = pd.DataFrame({"d": w[a] - w[b], "b": w[b], "m": month}).groupby("m").agg(d=("d", "sum"), b=("b", "sum"), n=("d", "size"))
    pick = np.random.default_rng(seed).integers(0, len(g), (n_boot, len(g)))
    boot = g["d"].to_numpy()[pick].sum(1) / g["n"].to_numpy()[pick].sum(1)
    lo, hi = np.quantile(boot, [0.025, 0.975])
    diff = g["d"].sum() / g["n"].sum()
    return {"a": a, "b": b, "diff": float(diff), "ci": [float(lo), float(hi)], "pct": float(g["d"].sum() / g["b"].sum()),
            "months_won": int((g["d"] < 0).sum()), "months": int(len(g)), "n": int(g["n"].sum())}
