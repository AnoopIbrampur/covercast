from __future__ import annotations

import numpy as np
import pandas as pd

from covercast.harvest.weather import add, weekly


def daily(start="2009-01-01", end="2019-12-31"):
    days = pd.date_range(start, end)
    return pd.DataFrame({"time": days, "precipitation_sum": 1.0, "temperature_2m_max": 20.0, "temperature_2m_min": 10.0})


def test_weekly_sums_sunday_to_saturday_and_measures_against_normal():
    d = daily()
    wk = d["time"].between("2019-06-02", "2019-06-08")  # Sunday to Saturday
    d.loc[wk, ["temperature_2m_max", "temperature_2m_min"]] = [35.0, 15.0]
    d.loc[d["time"] == "2019-06-02", "precipitation_sum"] = 11.0
    d.loc[d["time"] == "2019-06-01", "precipitation_sum"] = 99.0  # the Saturday before
    w = weekly(d, pd.date_range("2019-06-01", periods=3, freq="7D"))
    assert w["rain"].tolist() == [105.0, 17.0, 7.0]
    assert np.allclose(w["anom"], [0, 10, 0]) and w["heat"].tolist() == [0, 7, 0]


def test_past_features_stop_at_the_report_and_future_ones_start_after():
    rain = np.arange(12, dtype=float)[None]
    w = {"rain": rain, "anom": rain, "heat": rain, "frost": rain}
    out = add(pd.DataFrame({"s": [0, 0], "t": [6, 6], "h": [1, 3]}), w)
    assert out["rain_1"].tolist() == [6, 6] and out["rain_4"].tolist() == [18, 18]
    assert out["rain_f"].tolist() == [7, 9]
    assert out["tanom_f"].tolist() == [7, 8] and out["heat_f"].tolist() == [7, 24]
