"""Severity-weighted scoring: turn evaluations + findings into 0-100 :class:`Scores`.

Model (chosen with the maintainer): **weighted pass rate**. Each ``(object, rule)`` pair is a
check instance weighted by the rule's severity. A pair "fails" if the object has at least one
finding for that rule (deduplicated). The score is the share of passing weight::

    score = 100 * (1 - failed_weight / total_weight)      # 100 when nothing was evaluated

reported overall, per category and per site. Default severity weights are 10 / 5 / 2 / 1.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sot_guard.core.models import Category, Finding, Scores, Severity

#: Default severity weights (critical / major / minor / info).
DEFAULT_WEIGHTS: Mapping[Severity, int] = {
    Severity.CRITICAL: 10,
    Severity.MAJOR: 5,
    Severity.MINOR: 2,
    Severity.INFO: 1,
}


@dataclass(frozen=True, slots=True)
class EvaluatedObject:
    """An object a rule was evaluated against, with its site for per-site scoring."""

    key: str
    site: str | None = None


@dataclass(frozen=True, slots=True)
class RuleEvaluation:
    """The record of one rule having been evaluated over a set of objects."""

    rule_id: str
    severity: Severity
    category: Category
    objects: tuple[EvaluatedObject, ...]


def _finding_key(finding: Finding) -> tuple[str, str]:
    return (finding.rule_id, f"{finding.object_type}:{finding.object_id}")


def _ratio_to_score(total_weight: int, failed_weight: int) -> float:
    if total_weight == 0:
        return 100.0
    return round(100.0 * (1.0 - failed_weight / total_weight), 1)


def compute_scores(
    evaluations: Sequence[RuleEvaluation],
    findings: Sequence[Finding],
    weights: Mapping[Severity, int] = DEFAULT_WEIGHTS,
) -> Scores:
    """Compute overall, per-category and per-site scores from evaluations and findings."""
    failed_pairs = {_finding_key(finding) for finding in findings}

    total = failed = 0
    cat_total: dict[Category, int] = {}
    cat_failed: dict[Category, int] = {}
    site_total: dict[str, int] = {}
    site_failed: dict[str, int] = {}

    for evaluation in evaluations:
        weight = weights[evaluation.severity]
        category = evaluation.category
        for obj in evaluation.objects:
            total += weight
            cat_total[category] = cat_total.get(category, 0) + weight
            if obj.site is not None:
                site_total[obj.site] = site_total.get(obj.site, 0) + weight
            if (evaluation.rule_id, obj.key) in failed_pairs:
                failed += weight
                cat_failed[category] = cat_failed.get(category, 0) + weight
                if obj.site is not None:
                    site_failed[obj.site] = site_failed.get(obj.site, 0) + weight

    return Scores(
        overall=_ratio_to_score(total, failed),
        by_category={
            category: _ratio_to_score(cat_total[category], cat_failed.get(category, 0))
            for category in cat_total
        },
        by_site={
            site: _ratio_to_score(site_total[site], site_failed.get(site, 0)) for site in site_total
        },
    )
