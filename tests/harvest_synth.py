"""A made-up set of districts with seasons, noise and revisions, for tests only."""

from __future__ import annotations

import numpy as np
import pandas as pd

from covercast.harvest.panel import Panel


def make(n_series: int = 24, n_weeks: int = 52 * 6, seed: int = 0, noise: float = 0.15) -> Panel:
    rng = np.random.default_rng(seed)
    weeks = pd.date_range("2018-12-29", periods=n_weeks, freq="7D")
    week = np.arange(n_weeks)
    prints = np.full((n_series, n_weeks, 3), np.nan)
    calls = np.full((n_series, n_weeks), np.nan)
    ended = np.zeros((n_series, n_weeks), bool)
    for s in range(n_series):
        mid, width, peak = rng.uniform(15, 37), rng.uniform(5, 9), rng.uniform(60, 600)
        shift = np.repeat(rng.normal(0, 1.5, n_weeks // 52 + 1), 52)[:n_weeks]
        base = np.exp(-0.5 * (((week % 52) - mid - shift) / width) ** 2)
        v = np.round(peak * base * np.exp(rng.normal(0, noise, n_weeks)))
        v[base < 0.03] = np.nan
        ended[s, :-1] = ~np.isnan(v[:-1]) & np.isnan(v[1:])
        prints[s, :, 2] = v
        prints[s, 1:, 1], prints[s, 2:, 2] = v[:-1], v[:-2]
        prints[s, :, 0] = np.round(v * np.exp(rng.normal(0, 0.03, n_weeks)))
        prints[s, :2, 2] = np.nan
        ahead = np.roll(base, -2) / base
        calls[s] = np.where(ahead > 1.1, 1, np.where(ahead < 0.9, -1, 0))
    series = pd.DataFrame({"commodity": np.where(np.arange(n_series) % 2, "STRAWBERRIES", "CELERY"),
                           "district": [f"DISTRICT {i}" for i in range(n_series)]})
    return Panel(series, weeks, prints, calls, (weeks + pd.Timedelta(days=3)).to_numpy(), ended)
