"""FastMCP server exposing SoT Guard's read-only audit tools over stdio.

The tools are thin wrappers over testable ``_*_impl`` functions; the wrappers carry the rich
docstrings an assistant reads to decide how to call them. Configuration comes from the
environment (``NETBOX_URL``, ``NETBOX_TOKEN``, ``SOT_GUARD_RULES``, ``SOT_GUARD_HISTORY``).

Read-only by construction: it runs the same deterministic engine as the CLI and never writes
to the Source of Truth. ``explain_finding`` is factual — static metadata, no LLM.
"""

from __future__ import annotations

import os
from typing import Any

from fastmcp import FastMCP

from sot_guard.connectors.base import Connector
from sot_guard.connectors.netbox import NetBoxConnector
from sot_guard.core.engine import run_audit as _engine_run_audit
from sot_guard.core.history import HistoryStore
from sot_guard.core.models import Finding, RunResult
from sot_guard.core.trend import compute_trend
from sot_guard.mcp.explain import explain_code
from sot_guard.rules.loader import load_suites

mcp = FastMCP("SoT Guard")


# --------------------------------------------------------------------------- config


def build_connector() -> Connector:
    """Build the NetBox connector from the environment. Overridable in tests."""
    url = os.environ.get("NETBOX_URL")
    token = os.environ.get("NETBOX_TOKEN")
    if not url or not token:
        raise RuntimeError("NETBOX_URL and NETBOX_TOKEN must be set to run an audit")
    verify_ssl: bool | str
    if os.environ.get("SOT_GUARD_CA_BUNDLE"):
        verify_ssl = os.environ["SOT_GUARD_CA_BUNDLE"]
    elif os.environ.get("SOT_GUARD_INSECURE", "").lower() in ("1", "true", "yes"):
        verify_ssl = False
    else:
        verify_ssl = True
    return NetBoxConnector(url, token, verify_ssl=verify_ssl)


def _history() -> HistoryStore:
    return HistoryStore(os.environ.get("SOT_GUARD_HISTORY", ".sot-guard-history"))


def _rules_path(override: str | None) -> str:
    return override or os.environ.get("SOT_GUARD_RULES", "rules")


# --------------------------------------------------------------------------- impls


def _finding_dict(finding: Finding) -> dict[str, Any]:
    return {
        "rule_id": finding.rule_id,
        "code": finding.code,
        "severity": finding.severity.value,
        "category": finding.category.value,
        "object": finding.object_repr,
        "object_id": finding.object_id,
        "message": finding.message,
        "url": finding.url,
        "advisory": finding.advisory,
    }


def _summarize(result: RunResult) -> dict[str, Any]:
    by_code: dict[str, int] = {}
    for finding in result.findings:
        by_code[finding.code] = by_code.get(finding.code, 0) + 1
    return {
        "run_id": result.metadata.started_at.isoformat(),
        "scores": {
            "overall": result.scores.overall,
            "by_category": {c.value: v for c, v in result.scores.by_category.items()},
            "by_site": dict(result.scores.by_site),
        },
        "objects_evaluated": result.metadata.objects_evaluated,
        "rules_evaluated": result.metadata.rules_evaluated,
        "findings": len(result.findings),
        "findings_by_code": by_code,
    }


def _latest_or_error() -> RunResult:
    latest = _history().latest()
    if latest is None:
        raise RuntimeError("no audit has been run yet; call run_audit first")
    return latest


def _run_audit_impl(rules: str | None = None) -> dict[str, Any]:
    suites = load_suites(_rules_path(rules))
    result = _engine_run_audit(suites, build_connector())
    _history().save(result)
    return _summarize(result)


def _get_quality_score_impl(site: str | None = None) -> dict[str, Any]:
    scores = _latest_or_error().scores
    if site is not None:
        return {"site": site, "score": scores.by_site.get(site)}
    return {
        "overall": scores.overall,
        "by_category": {c.value: v for c, v in scores.by_category.items()},
        "by_site": dict(scores.by_site),
    }


def _get_last_results_impl(
    code: str | None = None, severity: str | None = None, limit: int = 10
) -> dict[str, Any]:
    """Return the shape of the findings first, then a bounded slice of the detail.

    A raw truncated slice of a large run is both expensive and uninformative: it costs a lot
    of context to show a few percent of the problem. Leading with the breakdown lets the caller
    see the whole distribution cheaply, then drill down with ``code=``/``severity=``.
    """
    findings = _latest_or_error().findings
    if code:
        findings = [f for f in findings if f.code == code]
    if severity:
        findings = [f for f in findings if f.severity.value == severity]

    by_code: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for finding in findings:
        by_code[finding.code] = by_code.get(finding.code, 0) + 1
        by_severity[finding.severity.value] = by_severity.get(finding.severity.value, 0) + 1

    shown = [_finding_dict(f) for f in findings[:limit]]
    result: dict[str, Any] = {
        "count": len(findings),
        "by_code": dict(sorted(by_code.items(), key=lambda kv: -kv[1])),
        "by_severity": dict(sorted(by_severity.items(), key=lambda kv: -kv[1])),
        "findings": shown,
    }
    if len(findings) > len(shown):
        result["hint"] = (
            f"Showing {len(shown)} of {len(findings)} findings. Narrow with code=... or "
            "severity=... (see by_code above), or raise limit."
        )
    return result


def _get_trend_impl(last: int | None = None) -> dict[str, Any]:
    results = _history().load_all()
    if last is not None:
        results = results[-last:]
    return compute_trend(results).model_dump(mode="json")


def _explain_finding_impl(code: str | None = None, rule_id: str | None = None) -> dict[str, Any]:
    latest = _history().latest()
    matches: list[Finding] = []
    if latest is not None:
        matches = [
            f
            for f in latest.findings
            if (code is None or f.code == code) and (rule_id is None or f.rule_id == rule_id)
        ]
    resolved = code or (matches[0].code if matches else "")
    info: dict[str, Any] = (
        explain_code(resolved)
        if resolved
        else {"code": None, "meaning": "provide a finding code or rule_id to explain"}
    )
    info["occurrences_in_last_run"] = len(matches)
    if matches:
        info["example"] = _finding_dict(matches[0])
    return info


# --------------------------------------------------------------------------- tools


@mcp.tool
def run_audit(rules: str | None = None) -> dict[str, Any]:
    """Run a data-quality audit of the NetBox Source of Truth and store the result.

    Args:
        rules: Path to a rules file or directory of YAML suites. Defaults to $SOT_GUARD_RULES
               (or ``rules``). Read-only: this never writes to NetBox.

    Returns:
        A compact summary: overall/per-category/per-site scores, counts, and findings-by-code.
        Call ``get_last_results`` for the individual findings.
    """
    return _run_audit_impl(rules)


@mcp.tool
def get_quality_score(site: str | None = None) -> dict[str, Any]:
    """Return the quality score(s) from the most recent audit.

    Args:
        site: Optional site slug. If given, returns that site's score; otherwise the overall
              score plus the per-category and per-site breakdowns.
    """
    return _get_quality_score_impl(site)


@mcp.tool
def get_last_results(
    code: str | None = None, severity: str | None = None, limit: int = 10
) -> dict[str, Any]:
    """Inspect the findings of the most recent audit: their distribution, then the detail.

    Call it with no arguments first to see how the problems break down, then call it again
    filtered on the code or severity you care about. That is far cheaper, and far more
    informative, than pulling a large unfiltered slice.

    Args:
        code: Filter by finding code — ``FORMAT_MISMATCH``, ``MISSING_FIELD``, ``MISSING_TAGS``,
            ``DUPLICATE_VALUE``, ``OUT_OF_RANGE``, ``AGGREGATE_OUT_OF_RANGE``,
            ``ATTRIBUTE_INCOHERENCE``, ``REFERENCE_INCOHERENCE``, ``CUSTOM``.
        severity: Filter by severity — ``critical``, ``major``, ``minor`` or ``info``.
        limit: How many individual findings to return (the true total is always in ``count``).

    Returns:
        ``count`` (total matching), ``by_code`` and ``by_severity`` (the full distribution,
        always complete), ``findings`` (up to ``limit``, each with the object, the message and a
        direct NetBox URL), and ``hint`` when the list was truncated.

    Examples:
        ``get_last_results()`` -> the whole distribution plus a sample.
        ``get_last_results(code="ATTRIBUTE_INCOHERENCE")`` -> only the coherence problems.
        ``get_last_results(severity="critical", limit=50)`` -> every critical finding.
    """
    return _get_last_results_impl(code, severity, limit)


@mcp.tool
def get_trend(last: int | None = None) -> dict[str, Any]:
    """Return how the quality score has moved across all recorded runs.

    Args:
        last: Only consider the last N runs (default: all).

    Returns:
        The direction (improving/regressing/stable), first/latest score, overall and
        per-category change, and one point per run (score, delta, findings count).
    """
    return _get_trend_impl(last)


@mcp.tool
def explain_finding(code: str | None = None, rule_id: str | None = None) -> dict[str, Any]:
    """Explain a finding factually, from static metadata (no LLM).

    Args:
        code: The finding code to explain (e.g. ``DUPLICATE_VALUE``).
        rule_id: Optionally narrow occurrence-counting to a specific rule.

    Returns:
        The code's meaning, typical cause and remediation, plus how many times it occurred in
        the last run and one example finding.
    """
    return _explain_finding_impl(code, rule_id)


def main() -> None:
    """Console-script entry point: serve over stdio."""
    mcp.run()


if __name__ == "__main__":
    main()
