"""Unit tests for baseline capture and CI comparison (Phase 2, written test-first)."""

from __future__ import annotations

from datetime import UTC, datetime

from sot_guard.core.baseline import Baseline, baseline_from_result, compare, fingerprint
from sot_guard.core.models import (
    Category,
    Finding,
    RunMetadata,
    RunResult,
    Scores,
    Severity,
)


def _finding(
    rule_id: str = "naming",
    code: str = "FORMAT_MISMATCH",
    severity: Severity = Severity.CRITICAL,
    oid: int = 1,
) -> Finding:
    return Finding(
        suite="s",
        rule_id=rule_id,
        code=code,
        severity=severity,
        category=Category.CONFORMITE,
        object_type="dcim.device",
        object_id=oid,
        message="m",
    )


def _result(overall: float, findings: list[Finding], digest: str = "abc") -> RunResult:
    return RunResult(
        metadata=RunMetadata(
            tool_version="0.1.0.dev0",
            started_at=datetime(2026, 7, 19, tzinfo=UTC),
            duration_seconds=0.1,
            connector="memory",
            rules_digest=digest,
        ),
        scores=Scores(overall=overall, by_category={Category.CONFORMITE: overall}),
        findings=findings,
    )


def test_fingerprint_is_stable_and_ignores_the_message() -> None:
    a = _finding(oid=7)
    b = _finding(oid=7)
    assert fingerprint(a) == fingerprint(b)
    assert fingerprint(_finding(oid=8)) != fingerprint(a)


def test_baseline_from_result_captures_scores_and_fingerprints() -> None:
    base = baseline_from_result(_result(90.0, [_finding(oid=1), _finding(oid=2)]))
    assert base.overall == 90.0
    assert base.rules_digest == "abc"
    assert len(base.fingerprints) == 2


def test_compare_without_a_baseline_passes() -> None:
    report = compare(_result(50.0, [_finding()]), None)
    assert report.passed is True
    assert report.baseline_score is None


def test_compare_equal_score_passes() -> None:
    base = baseline_from_result(_result(90.0, [_finding()]))
    assert compare(_result(90.0, [_finding()]), base).passed is True


def test_compare_score_regression_fails() -> None:
    base = baseline_from_result(_result(90.0, [_finding()]))
    report = compare(_result(85.0, [_finding()]), base)
    assert report.passed is False
    assert report.score_delta == -5.0
    assert any("regress" in r.lower() for r in report.reasons)


def test_compare_score_improvement_passes() -> None:
    base = baseline_from_result(_result(80.0, [_finding()]))
    report = compare(_result(95.0, [_finding()]), base)
    assert report.passed is True
    assert report.score_delta == 15.0


def test_compare_new_critical_finding_fails() -> None:
    base = baseline_from_result(_result(90.0, [_finding(oid=1)]))
    # same score, but a brand-new critical finding on another object
    report = compare(_result(90.0, [_finding(oid=1), _finding(oid=2)]), base)
    assert report.passed is False
    assert report.new_critical == [fingerprint(_finding(oid=2))]


def test_compare_new_advisory_critical_does_not_fail() -> None:
    base = baseline_from_result(_result(90.0, [_finding(oid=1)]))
    advisory = _finding(oid=2)
    advisory.advisory = True  # a brand-new critical, but advisory
    report = compare(_result(90.0, [_finding(oid=1), advisory]), base)
    assert report.passed is True
    assert report.new_critical == []


def test_compare_known_critical_finding_passes() -> None:
    base = baseline_from_result(_result(90.0, [_finding(oid=1)]))
    report = compare(_result(90.0, [_finding(oid=1)]), base)
    assert report.passed is True
    assert report.new_critical == []


def test_compare_new_non_critical_finding_does_not_fail() -> None:
    base = baseline_from_result(_result(90.0, []))
    minor = _finding(severity=Severity.MINOR, oid=3)
    report = compare(_result(90.0, [minor]), base)
    assert report.passed is True
    assert report.new_findings == 1


def test_compare_counts_new_and_resolved() -> None:
    base = baseline_from_result(_result(90.0, [_finding(oid=1), _finding(oid=2)]))
    report = compare(_result(90.0, [_finding(oid=2), _finding(oid=3)]), base)
    assert report.new_findings == 1
    assert report.resolved_findings == 1


def test_compare_fail_under_threshold() -> None:
    report = compare(_result(80.0, []), None, fail_under=90.0)
    assert report.passed is False
    assert any("90" in r for r in report.reasons)

    assert compare(_result(95.0, []), None, fail_under=90.0).passed is True


def test_compare_flags_a_rules_change() -> None:
    base = baseline_from_result(_result(90.0, [], digest="abc"))
    report = compare(_result(90.0, [], digest="different"), base)
    assert report.rules_changed is True
    assert any("rule" in r.lower() for r in report.reasons)


def test_report_is_json_serializable() -> None:
    base = baseline_from_result(_result(90.0, [_finding()]))
    payload = compare(_result(85.0, [_finding()]), base).model_dump(mode="json")
    assert payload["passed"] is False
    assert payload["score"] == 85.0


def test_baseline_round_trips_through_json() -> None:
    base = baseline_from_result(_result(90.0, [_finding()]))
    assert Baseline.model_validate_json(base.model_dump_json()) == base
