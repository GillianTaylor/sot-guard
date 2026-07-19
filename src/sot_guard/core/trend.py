"""Trend analysis over a series of runs — the brief's "tendances" core value.

Pure functions over a list of :class:`RunResult` (as produced by the history store): they turn
a sequence of runs into a compact, serializable trend — the score over time, per-run deltas,
an overall direction, and which categories moved. No I/O.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from sot_guard.core.models import Category, RunResult

#: Movement smaller than this (in score points) is treated as noise, not a real trend.
_DEADBAND = 0.5


class TrendDirection(StrEnum):
    """Where quality is heading across the observed runs."""

    IMPROVING = "improving"
    REGRESSING = "regressing"
    STABLE = "stable"


class TrendPoint(BaseModel):
    """One run on the timeline."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    started_at: datetime
    overall: float
    findings: int
    delta: float | None = None  # overall score vs the previous point


class Trend(BaseModel):
    """The score trajectory across a series of runs."""

    model_config = ConfigDict(extra="forbid")

    runs: int
    direction: TrendDirection = TrendDirection.STABLE
    first_score: float | None = None
    latest_score: float | None = None
    change: float | None = None  # latest - first
    category_change: dict[Category, float] = Field(default_factory=dict)
    points: list[TrendPoint] = Field(default_factory=list)


def compute_trend(results: Sequence[RunResult]) -> Trend:
    """Turn a sequence of runs (any order) into a Trend, oldest to newest."""
    ordered = sorted(results, key=lambda r: r.metadata.started_at)
    if not ordered:
        return Trend(runs=0)

    points: list[TrendPoint] = []
    previous: float | None = None
    for result in ordered:
        overall = result.scores.overall
        points.append(
            TrendPoint(
                run_id=result.metadata.started_at.isoformat(),
                started_at=result.metadata.started_at,
                overall=overall,
                findings=len(result.findings),
                delta=None if previous is None else round(overall - previous, 1),
            )
        )
        previous = overall

    first = points[0].overall
    latest = points[-1].overall
    change = round(latest - first, 1)
    direction = (
        TrendDirection.IMPROVING
        if change > _DEADBAND
        else TrendDirection.REGRESSING
        if change < -_DEADBAND
        else TrendDirection.STABLE
    )

    first_cat = ordered[0].scores.by_category
    latest_cat = ordered[-1].scores.by_category
    category_change = {
        category: round(latest_cat.get(category, 0.0) - first_cat.get(category, 0.0), 1)
        for category in set(first_cat) | set(latest_cat)
    }

    return Trend(
        runs=len(points),
        direction=direction,
        first_score=first,
        latest_score=latest,
        change=change,
        category_change=category_change,
        points=points,
    )
