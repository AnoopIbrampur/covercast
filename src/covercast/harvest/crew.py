"""What a wrong crew size costs, week by week."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class CrewCosts:
    """Assumptions, not measurements, except where noted.

    wage: loaded hourly cost of field labor. $24.42 is what UC Davis's 2024
    Central Coast organic strawberry study used, payroll taxes included.
    under_multiplier: an hour of picking the crew can't cover costs this many
    times the wage, through overtime, a contractor's crew or fruit left behind.
    """

    wage: float = 24.42
    hours: float = 40.0
    under_multiplier: float = 2.0
    peak_crew: float = 100.0

    @property
    def critical_ratio(self) -> float:
        return self.under_multiplier / (self.under_multiplier + 1.0)

    @property
    def worker_week(self) -> float:
        return self.wage * self.hours


def crew_cost(crew: np.ndarray, needed: np.ndarray, costs: CrewCosts) -> np.ndarray:
    """Dollars wasted per farm-week: idle workers at the wage, missing ones at under_multiplier x the wage."""
    gap = np.asarray(crew, float) - np.asarray(needed, float)
    return costs.worker_week * (np.maximum(gap, 0) + costs.under_multiplier * np.maximum(-gap, 0))


PAD_GRID = np.round(np.arange(0.60, 2.01, 0.02), 2)


def best_padding(crew: np.ndarray, needed: np.ndarray, costs: CrewCosts) -> float:
    crew, needed = np.asarray(crew, float), np.asarray(needed, float)
    totals = [crew_cost(k * crew, needed, costs).sum() for k in PAD_GRID]
    return float(PAD_GRID[int(np.argmin(totals))])
