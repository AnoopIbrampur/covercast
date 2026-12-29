"""Weekly weather at each growing district, from the Open-Meteo archive.

Observed weather, not forecasts. "Past" features stop at the report's own
week. "Future" features use the true weather of the weeks being forecast,
which nobody has in advance: they measure the most a perfect forecast could
ever add.

What counts as unusually warm is judged against 2009-2018, which ends before
the shipment data starts.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import RAW_DIR
from ..weather import API, _ssl_context
from .panel import Panel

WEATHER_DIR = RAW_DIR / "harvest_weather"
DAILY = ["precipitation_sum", "temperature_2m_max", "temperature_2m_min"]
START, NORMAL_END, END = "2009-01-01", "2018-12-31", "2025-11-01"


def fetch(places: dict[str, tuple[float, float]], out_dir: Path = WEATHER_DIR, pause: float = 25.0) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for lat, lon in sorted(set(places.values())):
        dest = out_dir / f"{lat:.2f}_{lon:.2f}.csv"
        if dest.exists():
            continue
        q = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "start_date": START, "end_date": END,
                                    "daily": ",".join(DAILY), "timezone": "auto"})
        for attempt in range(5):
            try:
                with urllib.request.urlopen(f"{API}?{q}", timeout=120, context=_ssl_context()) as r:
                    pd.DataFrame(json.loads(r.read())["daily"]).to_csv(dest, index=False)
                break
            except (urllib.error.URLError, TimeoutError):
                if attempt == 4:
                    raise
                time.sleep(65)  # the free service limits calls per minute
        print(f"weather {dest.stem}", flush=True)
        time.sleep(pause)
    return out_dir


def weekly(daily: pd.DataFrame, weeks: pd.DatetimeIndex) -> pd.DataFrame:
    """Per Saturday-ending week: rain (mm), temperature against normal (C), days above 32 C, days below 0 C."""
    d = daily.copy()
    d["time"] = pd.to_datetime(d["time"])
    d["mean"] = (d["temperature_2m_max"] + d["temperature_2m_min"]) / 2
    d["doy"] = d["time"].dt.day_of_year.clip(upper=365)
    past = d[d["time"] <= NORMAL_END].groupby("doy")["mean"].mean().reindex(range(1, 366))
    smooth = pd.concat([past] * 3).rolling(21, center=True, min_periods=1).mean().iloc[365:730]
    d["anom"] = d["mean"] - smooth.reindex(d["doy"]).to_numpy()
    d["heat"] = (d["temperature_2m_max"] > 32).astype(float)
    d["frost"] = (d["temperature_2m_min"] < 0).astype(float)
    d["week"] = d["time"] + pd.to_timedelta((5 - d["time"].dt.day_of_week) % 7, unit="D")
    g = d.groupby("week").agg(rain=("precipitation_sum", "sum"), anom=("anom", "mean"), heat=("heat", "sum"), frost=("frost", "sum"))
    return g.reindex(weeks)


def arrays(panel: Panel, places: dict[str, tuple[float, float]], src: Path = WEATHER_DIR, extra: int = 4) -> dict[str, np.ndarray]:
    """(S, T + extra) arrays aligned to the panel, extended so future weather exists at the end."""
    weeks = pd.date_range(panel.weeks[0], periods=len(panel.weeks) + extra, freq="7D")
    by_place = {p: weekly(pd.read_csv(Path(src) / f"{p[0]:.2f}_{p[1]:.2f}.csv"), weeks) for p in set(places.values())}
    tables = [by_place[places[d]] for d in panel.series["district"]]
    return {c: np.array([t[c].to_numpy() for t in tables]) for c in ("rain", "anom", "heat", "frost")}


def add(f: pd.DataFrame, w: dict[str, np.ndarray]) -> pd.DataFrame:
    s, t, h = f["s"].to_numpy(), f["t"].to_numpy(), f["h"].to_numpy()
    out = f.copy()

    def total(a: np.ndarray, first: np.ndarray, last: np.ndarray) -> np.ndarray:
        c = np.concatenate([np.zeros((a.shape[0], 1)), np.nancumsum(a, axis=1)], axis=1)
        return c[s, last + 1] - c[s, np.maximum(first, 0)]

    out["rain_1"], out["rain_4"] = total(w["rain"], t, t), total(w["rain"], t - 3, t)
    out["tanom_1"], out["tanom_4"] = total(w["anom"], t, t), total(w["anom"], t - 3, t) / 4
    out["heat_1"], out["frost_1"] = total(w["heat"], t, t), total(w["frost"], t, t)
    out["rain_f"] = total(w["rain"], t + h, t + h)
    out["tanom_f"] = total(w["anom"], t + 1, t + h) / h
    out["heat_f"], out["frost_f"] = total(w["heat"], t + 1, t + h), total(w["frost"], t + 1, t + h)
    return out
