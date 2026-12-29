"""Weekly volumes by crop and district, as they were known on each report date."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Picked by hand and shipped within days, so shipments follow picking. Crops
# that are stored, held on the tree or mostly machine-picked are left out:
# their shipments say when they were sold, not when anyone harvested them.
HAND_PICKED = (
    "STRAWBERRIES", "RASPBERRIES", "BLACKBERRIES", "BLUEBERRIES",
    "CHERRIES", "PEACHES", "NECTARINES", "PLUMS", "APRICOTS",
    "CANTALOUPES", "HONEYDEWS", "WATERMELONS",
    "ASPARAGUS", "BROCCOLI", "CABBAGE", "CAULIFLOWER", "CELERY", "GREENS, KALE",
    "LETTUCE, ICEBERG", "LETTUCE, ROMAINE", "LETTUCE, GREEN LEAF", "LETTUCE, RED LEAF",
    "CUCUMBERS", "EGGPLANT", "PEPPERS, BELL TYPE",
    "SQUASH, ZUCCHINI", "SQUASH, YELLOW STRAIGHTNECK",
    "TOMATOES", "TOMATOES, CHERRY", "TOMATOES, GRAPE TYPE", "TOMATOES, PLUM TYPE",
)
FOREIGN = r"IMPORT|CROSSING|MEXICO|MX |CANADA|CHILE|PERU|GUATEMALA|HONDURAS|COSTA RICA|PORTS? OF ENTRY|^UNITED STATES$|VARIOUS US"

WEEK = pd.Timedelta(days=7)
YEAR = 52
GONE = 3  # missing reports in a row before an unmarked season end is believed
LATE = 8  # weeks a season may start behind last year before silence stops meaning zero


@dataclass
class Panel:
    """Volumes for S series over T weeks (Saturdays), in units of 100,000 lb.

    `known(t)` rebuilds the table exactly as it stood after report t: later
    reports, including later revisions of earlier weeks, are not in it.
    """

    series: pd.DataFrame  # commodity, district
    weeks: pd.DatetimeIndex
    prints: np.ndarray  # (S, T, 3): report t's figure for weeks t, t-1, t-2
    calls: np.ndarray  # (S, T): USDA outlook as +1 up, -1 down, 0 same, nan none
    report_dates: np.ndarray  # (T,), NaT where a week has no report
    ended: np.ndarray  # (S, T): report t called this its last report of the season
    closing: np.ndarray | None = None  # (S, T): no such note, but report t read like the end (feed only)
    listed: np.ndarray | None = None  # (S, T): report t had an entry, with or without figures

    def __post_init__(self) -> None:
        if self.closing is None:
            self.closing = np.zeros_like(self.ended)
        if self.listed is None:
            self.listed = ~np.isnan(self.prints).all(axis=2)
        self.over_from = self._over_from()

    def _over_from(self) -> np.ndarray:
        """(S, T): the first report that shows week t falls after an unmarked season end, or T + 1 if none does.

        USDA's data feed leaves out the "LAST REPORT" note. A district is taken
        to have finished once it is missing from GONE reports in a row and its
        last entry read like the end. That lasts until figures are printed again.
        """
        S, T = self.shape
        out = np.full((S, T), T + 1)
        printed, came_out = ~np.isnan(self.prints).all(axis=2), ~pd.isna(self.report_dates)
        for s in np.flatnonzero(self.closing.any(axis=1)):
            last, missed, proven = -1, 0, None
            for t in range(T):
                if self.listed[s, t]:
                    missed = 0
                    if proven is None or printed[s, t]:
                        last, proven = t, None
                elif came_out[t] and last >= 0:
                    missed += 1
                    if proven is None and missed == GONE and self.closing[s, last]:
                        proven = t
                        out[s, last + 1 : t] = t
                if proven is not None:
                    out[s, t] = t
        return out

    @property
    def shape(self) -> tuple[int, int]:
        return self.prints.shape[:2]

    def known(self, t: int) -> np.ndarray:
        """(S, t+1) latest figure for each week, using reports up to and including week t."""
        out = np.full((self.shape[0], t + 1), np.nan)
        # Oldest print first, so a later report's revision overwrites it.
        for lag in (0, 1, 2):
            src = self.prints[:, lag : t + 1, lag]
            tgt = out[:, : t + 1 - lag]
            ok = ~np.isnan(src)
            tgt[ok] = src[ok]
        # After "LAST REPORT" the harvest is over: nothing printed means zero.
        # That holds until its next season is due, a year after the last one
        # began. If it then stays silent for more than LATE weeks it may have
        # been renamed or regrouped, and from the due date on it is unknown, like
        # a district that vanishes without a note. A year of silence is always unknown.
        at = np.arange(t + 1)
        printed = ~np.isnan(self.prints[:, : t + 1]).all(axis=2)
        latest = np.maximum.accumulate(np.where(printed, at, -1), axis=1)
        over = (latest >= 0) & np.take_along_axis(self.ended[:, : t + 1], np.maximum(latest, 0), axis=1)
        over |= self.over_from[:, : t + 1] <= t
        silent = over & ~printed & np.isnan(out)
        harvest = np.nan_to_num(out) > 0
        began = harvest.copy()
        for back in range(1, 5):  # a start means no harvest in the four weeks before
            began[:, back:] &= ~harvest[:, :-back]
        due = np.zeros_like(silent)
        due[:, YEAR:] = began[:, :-YEAR]
        due |= at - latest >= YEAR
        since = np.maximum.accumulate(np.where(silent & due, at, -1), axis=1)
        overdue = silent & (since > latest)
        first = np.where(overdue & ~np.pad(overdue, ((0, 0), (1, 0)))[:, :-1], at, -1)
        first = np.maximum.accumulate(first, axis=1)
        returns = np.minimum.accumulate(np.where(printed, at, np.iinfo(int).max)[:, ::-1], axis=1)[:, ::-1]
        out[silent & (~overdue | (returns - first <= LATE))] = 0.0
        return out

    def truth(self) -> np.ndarray:
        return self.known(self.shape[1] - 1)


CALL = {"up": 1.0, "down": -1.0, "same": 0.0, "none": np.nan}


def build(rows: pd.DataFrame, crops: tuple[str, ...] = HAND_PICKED) -> Panel:
    from .places import crop, district

    if "closing" not in rows:
        rows = rows.assign(closing=False)
    rows = rows.assign(commodity=rows["commodity"].map(crop), district=rows["district"].map(district))
    d = entries = rows[rows["commodity"].isin(crops)].copy()
    # "SOUTHERN CALIFORNIA AND MEXICO CROSSINGS..." with separate shipment and
    # crossing figures: the shipments are the US part, so keep those.
    mixed = d.groupby(["report", "commodity", "district"])["kind"].transform("nunique") > 1
    d = d[(d["kind"] == "Shipments") & (mixed | ~d["district"].str.contains(FOREIGN))]
    d["call"] = d["outlook"].map(CALL)
    # Two reports can cover the same week (a correction); keep the later one.
    latest = d.groupby("week_ending")["report"].transform("max")
    d = d[d["report"] == latest]
    # An old and a new crop year can overlap for a few weeks: the crew picks both.
    # If either is unavailable, so is the total.
    d["size"] = d[["w0", "w1", "w2"]].sum(axis=1)
    d = d.sort_values("size", ascending=False)
    keys = ["commodity", "district", "week_ending", "report"]
    g = d.groupby(keys, sort=True)
    agg = g[["w0", "w1", "w2"]].agg(lambda s: s.sum(skipna=False))
    agg["call"] = g["call"].first()  # the larger crop year's outlook
    agg["ended"] = g["ended"].all()  # one crop year ending while another ships is not the end
    agg["closing"] = g["closing"].all()
    agg = agg.reset_index()

    weeks = pd.date_range(rows["week_ending"].min(), rows["week_ending"].max(), freq=WEEK)
    if not agg["week_ending"].isin(weeks).all():
        raise ValueError("a week-ending date is not on the Saturday grid")
    series = agg[["commodity", "district"]].drop_duplicates().reset_index(drop=True)
    s = pd.MultiIndex.from_frame(series).get_indexer(pd.MultiIndex.from_frame(agg[["commodity", "district"]]))
    t = weeks.get_indexer(agg["week_ending"])
    prints = np.full((len(series), len(weeks), 3), np.nan)
    calls = np.full((len(series), len(weeks)), np.nan)
    ended = np.zeros((len(series), len(weeks)), bool)
    ended[s, t] = agg["ended"].to_numpy(bool)
    closing = np.zeros_like(ended)
    closing[s, t] = agg["closing"].to_numpy(bool)
    # Any entry counts as listed, also one with no figures or with border crossings only.
    listed = np.zeros_like(ended)
    who = pd.MultiIndex.from_frame(series).get_indexer(pd.MultiIndex.from_frame(entries[["commodity", "district"]]))
    listed[who[who >= 0], weeks.get_indexer(entries["week_ending"])[who >= 0]] = True
    prints[s, t] = agg[["w0", "w1", "w2"]].to_numpy()
    calls[s, t] = agg["call"].to_numpy()
    reports = rows.groupby("week_ending")["report"].max().reindex(weeks).to_numpy()
    return Panel(series, weeks, prints, calls, reports, ended, closing, listed)


def covered(panel: Panel, before: str, min_weeks: int = 60) -> Panel:
    """Series with enough reported nonzero weeks before a date. Coverage only, never accuracy."""
    t = int(panel.weeks.searchsorted(pd.Timestamp(before))) - 1
    keep = (np.nan_to_num(panel.known(t)) > 0).sum(axis=1) >= min_weeks
    return Panel(panel.series[keep].reset_index(drop=True), panel.weeks, panel.prints[keep], panel.calls[keep], panel.report_dates,
                 panel.ended[keep], panel.closing[keep], panel.listed[keep])
