"""The audit engine: orchestrate connector + checks + scoring into a RunResult.

Deterministic and read-only. Given a set of rule suites and a connector, the engine fetches
each scope's objects once, runs every rule, collects findings, computes scores and stamps run
metadata. No LLM, no writes to the Source of Truth.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from time import perf_counter

from sot_guard import __version__
from sot_guard.connectors.base import Connector, SotObject
from sot_guard.core.models import Finding, RunMetadata, RunResult, Severity, Suite
from sot_guard.core.scoring import (
    DEFAULT_WEIGHTS,
    EvaluatedObject,
    RuleEvaluation,
    compute_scores,
)
from sot_guard.rules.checks import CheckContext, run_rule


def run_audit(
    suites: Sequence[Suite],
    connector: Connector,
    *,
    weights: Mapping[Severity, int] = DEFAULT_WEIGHTS,
    site_field: str = "site.slug",
    tool_version: str = __version__,
) -> RunResult:
    """Run every suite against the connector and return a scored, historisable RunResult."""
    started_at = datetime.now(UTC)
    start = perf_counter()

    findings: list[Finding] = []
    evaluations: list[RuleEvaluation] = []
    object_keys: set[str] = set()
    object_types: set[str] = set()

    for suite in suites:
        scope = suite.scope
        object_types.add(scope.object_type)
        objects: list[SotObject] = list(connector.fetch(scope.object_type, scope.filter))
        evaluated = tuple(_evaluated_object(obj, site_field) for obj in objects)
        object_keys.update(_object_key(obj) for obj in objects)
        context = CheckContext(suite=suite.suite, connector=connector)
        for rule in suite.rules:
            rule_findings = run_rule(rule, objects, context)
            if rule.advisory:
                # Advisory rules surface findings but never affect the score: tag them and
                # skip their evaluation so the scorer does not count them.
                for finding in rule_findings:
                    finding.advisory = True
                findings.extend(rule_findings)
                continue
            findings.extend(rule_findings)
            evaluations.append(
                RuleEvaluation(
                    rule_id=rule.id,
                    severity=rule.severity,
                    category=rule.category,
                    objects=evaluated,
                )
            )

    metadata = RunMetadata(
        tool_version=tool_version,
        started_at=started_at,
        duration_seconds=round(perf_counter() - start, 4),
        connector=connector.name,
        object_types=sorted(object_types),
        suites=[suite.suite for suite in suites],
        objects_evaluated=len(object_keys),
        rules_evaluated=len(evaluations),
        rules_digest=_rules_digest(suites),
    )
    return RunResult(
        metadata=metadata,
        scores=compute_scores(evaluations, findings, weights),
        findings=findings,
    )


def _object_key(obj: SotObject) -> str:
    return f"{obj.object_type}:{obj.id}"


def _evaluated_object(obj: SotObject, site_field: str) -> EvaluatedObject:
    site = obj.get(site_field)
    return EvaluatedObject(key=_object_key(obj), site=site if isinstance(site, str) else None)


def _rules_digest(suites: Sequence[Suite]) -> str:
    """Stable sha256 of the rule set, so runs with identical rules are comparable over time."""
    payload = json.dumps([suite.model_dump(mode="json") for suite in suites], sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
