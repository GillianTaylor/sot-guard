"""Unit tests for trend computation and the sparkline (test-first)."""

from __future__ import annotations

from datetime import UTC, datetime

from sot_guard.core.models import Category, RunMetadata, RunResult, Scores
from sot_guard.core.trend import TrendDirection, compute_trend
from sot_guard.reporting.render import sparkline


def _run(
    overall: float, hour: int, *, findings: int = 0, conformite: float | None = None
) -> RunResult:
    return RunResult(
        metadata=RunMetadata(
            tool_version="0.1.0.dev0",
            started_at=datetime(2026, 7, 19, hour, 0, tzinfo=UTC),
            duration_seconds=0.1,
            connector="memory",
            objects_evaluated=findings,
        ),
        scores=Scores(
            overall=overall,
            by_category={Category.CONFORMITE: conformite if conformite is not None else overall},
        ),
        findings=[],
    )


def test_empty_trend() -> None:
    trend = compute_trend([])
    assert trend.runs == 0
    assert trend.direction is TrendDirection.STABLE
    assert trend.points == []


def test_single_run_is_stable_with_no_delta() -> None:
    trend = compute_trend([_run(90.0, 10)])
    assert trend.runs == 1
    assert trend.direction is TrendDirection.STABLE
    assert trend.change == 0.0
    assert trend.points[0].delta is None


def test_improving_series() -> None:
    trend = compute_trend([_run(80.0, 10), _run(90.0, 11), _run(95.0, 12)])
    assert trend.direction is TrendDirection.IMPROVING
    assert trend.first_score == 80.0
    assert trend.latest_score == 95.0
    assert trend.change == 15.0
    assert [p.delta for p in trend.points] == [None, 10.0, 5.0]


def test_regressing_series() -> None:
    trend = compute_trend([_run(90.0, 10), _run(85.0, 11)])
    assert trend.direction is TrendDirection.REGRESSING
    assert trend.change == -5.0


def test_small_movement_is_stable_deadband() -> None:
    trend = compute_trend([_run(90.0, 10), _run(90.3, 11)])
    assert trend.direction is TrendDirection.STABLE  # 0.3 < 0.5 deadband


def test_input_order_does_not_matter() -> None:
    trend = compute_trend([_run(95.0, 12), _run(80.0, 10), _run(90.0, 11)])
    assert [p.overall for p in trend.points] == [80.0, 90.0, 95.0]


def test_category_change_is_reported() -> None:
    trend = compute_trend([_run(80.0, 10, conformite=70.0), _run(90.0, 11, conformite=100.0)])
    assert trend.category_change[Category.CONFORMITE] == 30.0


def test_trend_is_json_serializable() -> None:
    payload = compute_trend([_run(80.0, 10), _run(90.0, 11)]).model_dump(mode="json")
    assert payload["direction"] == "improving"
    assert payload["points"][1]["delta"] == 10.0


def test_sparkline_maps_values_to_blocks() -> None:
    assert sparkline([]) == ""
    line = sparkline([0.0, 50.0, 100.0])
    assert len(line) == 3
    assert line[0] == "▁"  # lowest block for the minimum
    assert line[-1] == "█"  # full block for the maximum


def test_sparkline_ascii_fallback_is_encodable_everywhere() -> None:
    # Legacy terminals (Windows cp1252) cannot encode unicode blocks; the ASCII form must.
    line = sparkline([0.0, 50.0, 100.0], ascii_only=True)
    assert len(line) == 3
    line.encode("cp1252")  # must not raise
