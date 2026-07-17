"""Unit tests for severity-weighted scoring (Phase 1, written test-first).

Model: weighted pass rate, score = 100 * (1 - failed_weight / total_weight), with default
severity weights critical/major/minor/info = 10/5/2/1.
"""

from __future__ import annotations

from sot_guard.core.models import Category, Finding, Severity
from sot_guard.core.scoring import EvaluatedObject, RuleEvaluation, compute_scores


def _key(oid: int) -> str:
    return f"dcim.device:{oid}"


def _eo(oid: int, site: str | None = None) -> EvaluatedObject:
    return EvaluatedObject(key=_key(oid), site=site)


def _eval(
    rule_id: str,
    severity: Severity,
    category: Category,
    objects: list[EvaluatedObject],
) -> RuleEvaluation:
    return RuleEvaluation(
        rule_id=rule_id, severity=severity, category=category, objects=tuple(objects)
    )


def _finding(rule_id: str, severity: Severity, category: Category, oid: int) -> Finding:
    return Finding(
        suite="s",
        rule_id=rule_id,
        severity=severity,
        category=category,
        object_type="dcim.device",
        object_id=oid,
        message="x",
    )


def test_overall_score_is_the_weighted_pass_rate() -> None:
    rule = _eval("naming", Severity.CRITICAL, Category.CONFORMITE, [_eo(1), _eo(2)])
    findings = [_finding("naming", Severity.CRITICAL, Category.CONFORMITE, 1)]
    # total = 2*10 = 20, failed = 1*10 = 10 -> 50.0
    assert compute_scores([rule], findings).overall == 50.0


def test_no_findings_scores_100() -> None:
    rule = _eval("naming", Severity.CRITICAL, Category.CONFORMITE, [_eo(1)])
    assert compute_scores([rule], []).overall == 100.0


def test_empty_scope_scores_100() -> None:
    assert compute_scores([], []).overall == 100.0


def test_multiple_findings_on_same_object_and_rule_count_once() -> None:
    rule = _eval("naming", Severity.CRITICAL, Category.CONFORMITE, [_eo(1), _eo(2)])
    findings = [
        _finding("naming", Severity.CRITICAL, Category.CONFORMITE, 1),
        _finding("naming", Severity.CRITICAL, Category.CONFORMITE, 1),  # duplicate pair
    ]
    assert compute_scores([rule], findings).overall == 50.0


def test_only_a_minor_failing_is_a_light_penalty() -> None:
    crit = _eval("c", Severity.CRITICAL, Category.CONFORMITE, [_eo(1)])
    minor = _eval("m", Severity.MINOR, Category.COHERENCE, [_eo(1)])
    findings = [_finding("m", Severity.MINOR, Category.COHERENCE, 1)]
    # total = 10 + 2 = 12, failed = 2 -> 100 * (1 - 2/12) = 83.3
    assert compute_scores([crit, minor], findings).overall == 83.3


def test_everything_failing_scores_0() -> None:
    crit = _eval("c", Severity.CRITICAL, Category.CONFORMITE, [_eo(1)])
    minor = _eval("m", Severity.MINOR, Category.COHERENCE, [_eo(1)])
    findings = [
        _finding("c", Severity.CRITICAL, Category.CONFORMITE, 1),
        _finding("m", Severity.MINOR, Category.COHERENCE, 1),
    ]
    assert compute_scores([crit, minor], findings).overall == 0.0


def test_scores_break_down_by_category() -> None:
    naming = _eval("naming", Severity.CRITICAL, Category.CONFORMITE, [_eo(1), _eo(2)])
    tags = _eval("tags", Severity.MAJOR, Category.COMPLETUDE, [_eo(1), _eo(2)])
    findings = [_finding("naming", Severity.CRITICAL, Category.CONFORMITE, 1)]
    scores = compute_scores([naming, tags], findings)
    assert scores.by_category[Category.CONFORMITE] == 50.0
    assert scores.by_category[Category.COMPLETUDE] == 100.0


def test_scores_break_down_by_site() -> None:
    rule = _eval(
        "naming",
        Severity.CRITICAL,
        Category.CONFORMITE,
        [_eo(1, site="par"), _eo(2, site="par"), _eo(3, site="lon")],
    )
    findings = [_finding("naming", Severity.CRITICAL, Category.CONFORMITE, 1)]
    scores = compute_scores([rule], findings)
    assert scores.by_site["par"] == 50.0
    assert scores.by_site["lon"] == 100.0
