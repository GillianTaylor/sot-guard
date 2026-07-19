"""Baseline capture and CI comparison — the "dbt test" of the network.

A baseline is a committed snapshot of a previous run: its scores plus a fingerprint per
finding. Comparing a fresh run against it answers the only two questions CI cares about:

* did the quality **score regress**?
* did a **new critical finding** appear?

Fingerprints deliberately exclude the human-readable message, so rewording a check's wording
never shows up as "new". This module is pure: the CLI (and later the MCP server) are thin
adapters over it.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field

from sot_guard.core.models import Category, Finding, RunResult, Severity


def fingerprint(finding: Finding) -> str:
    """Stable identity of a finding: rule, kind and object — never the message."""
    return f"{finding.rule_id}|{finding.code}|{finding.object_type}|{finding.object_id}"


class Baseline(BaseModel):
    """A committed snapshot of a previous run, used as the CI reference."""

    model_config = ConfigDict(extra="forbid")

    tool_version: str
    created_at: datetime
    rules_digest: str | None = None
    overall: float
    by_category: dict[Category, float] = Field(default_factory=dict)
    by_site: dict[str, float] = Field(default_factory=dict)
    fingerprints: list[str] = Field(default_factory=list)
    critical_fingerprints: list[str] = Field(default_factory=list)


class CiReport(BaseModel):
    """The verdict of a CI run, rendered as stable JSON."""

    model_config = ConfigDict(extra="forbid")

    passed: bool
    score: float
    baseline_score: float | None = None
    score_delta: float | None = None
    new_findings: int = 0
    resolved_findings: int = 0
    new_critical: list[str] = Field(default_factory=list)
    rules_changed: bool = False
    reasons: list[str] = Field(default_factory=list)


def baseline_from_result(result: RunResult) -> Baseline:
    """Capture a run as the new baseline."""
    return Baseline(
        tool_version=result.metadata.tool_version,
        created_at=datetime.now(UTC),
        rules_digest=result.metadata.rules_digest,
        overall=result.scores.overall,
        by_category=dict(result.scores.by_category),
        by_site=dict(result.scores.by_site),
        fingerprints=sorted(fingerprint(f) for f in result.findings),
        critical_fingerprints=sorted(
            fingerprint(f)
            for f in result.findings
            if f.severity is Severity.CRITICAL and not f.advisory
        ),
    )


def compare(
    result: RunResult,
    baseline: Baseline | None,
    *,
    fail_under: float | None = None,
) -> CiReport:
    """Compare a run against a baseline (and/or an absolute floor) and return the verdict."""
    reasons: list[str] = []
    score = result.scores.overall
    current = {fingerprint(f) for f in result.findings}
    current_critical = {
        fingerprint(f)
        for f in result.findings
        if f.severity is Severity.CRITICAL and not f.advisory
    }

    baseline_score: float | None = None
    score_delta: float | None = None
    new_findings = resolved = 0
    new_critical: list[str] = []
    rules_changed = False

    if baseline is not None:
        baseline_score = baseline.overall
        score_delta = round(score - baseline.overall, 1)
        known = set(baseline.fingerprints)
        new_findings = len(current - known)
        resolved = len(known - current)
        new_critical = sorted(current_critical - set(baseline.critical_fingerprints))

        if baseline.rules_digest and result.metadata.rules_digest != baseline.rules_digest:
            rules_changed = True
            reasons.append(
                "the rule set changed since the baseline was captured; scores are not "
                "directly comparable - refresh it with --update-baseline once reviewed"
            )
        if score_delta < 0:
            reasons.append(f"score regressed: {baseline.overall} -> {score} ({score_delta:+.1f})")
        if new_critical:
            reasons.append(f"{len(new_critical)} new critical finding(s)")

    if fail_under is not None and score < fail_under:
        reasons.append(f"score {score} is below the required minimum of {fail_under}")

    blocking = [r for r in reasons if not r.startswith("the rule set changed")]
    return CiReport(
        passed=not blocking,
        score=score,
        baseline_score=baseline_score,
        score_delta=score_delta,
        new_findings=new_findings,
        resolved_findings=resolved,
        new_critical=new_critical,
        rules_changed=rules_changed,
        reasons=reasons,
    )
