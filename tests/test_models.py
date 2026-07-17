"""Unit tests for the core data models (Phase 1, written test-first).

No connector, no NetBox — pure model construction, validation and (de)serialization.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from sot_guard.core.models import (
    Category,
    CheckType,
    Finding,
    Rule,
    RunMetadata,
    RunResult,
    Scope,
    Scores,
    Severity,
    Suite,
)

# --------------------------------------------------------------------------- enums


def test_enum_values_match_the_yaml_vocabulary() -> None:
    assert [s.value for s in Severity] == ["critical", "major", "minor", "info"]
    assert {c.value for c in Category} == {"conformite", "coherence", "completude", "dette-doc"}
    assert CheckType.REQUIRED_TAGS.value == "required_tags"
    assert CheckType.ATTRIBUTE_COHERENCE.value == "attribute_coherence"


# --------------------------------------------------------------------------- Scope


def test_scope_defaults_filter_to_empty_dict() -> None:
    scope = Scope(connector="netbox", object_type="dcim.device")
    assert scope.filter == {}


def test_scope_rejects_unknown_keys() -> None:
    with pytest.raises(ValidationError):
        Scope(connector="netbox", object_type="dcim.device", scoped="oops")


# --------------------------------------------------------------------------- Rule


def _regex_rule(**overrides: object) -> Rule:
    base: dict[str, object] = {
        "id": "device-naming-convention",
        "severity": Severity.CRITICAL,
        "category": Category.CONFORMITE,
        "check": CheckType.REGEX,
        "field": "name",
        "params": {"pattern": r"^[a-z]{3}-[a-z]{2,4}-\d{2}$"},
    }
    base.update(overrides)
    return Rule(**base)


def test_valid_regex_rule() -> None:
    rule = _regex_rule()
    assert rule.severity is Severity.CRITICAL
    assert rule.check is CheckType.REGEX
    assert rule.description == ""  # optional, defaults empty


def test_regex_rule_requires_a_pattern() -> None:
    with pytest.raises(ValidationError):
        _regex_rule(params={})


def test_field_based_checks_require_a_field() -> None:
    for check in (
        CheckType.REGEX,
        CheckType.REQUIRED_FIELD,
        CheckType.UNIQUE,
        CheckType.ATTRIBUTE_COHERENCE,
    ):
        params = {"pattern": "x"} if check is CheckType.REGEX else {}
        with pytest.raises(ValidationError):
            Rule(
                id="r",
                severity=Severity.MINOR,
                category=Category.COHERENCE,
                check=check,
                field=None,
                params=params,
            )


def test_required_tags_needs_a_non_empty_tags_list() -> None:
    common: dict[str, object] = {
        "id": "device-required-tags",
        "severity": Severity.MAJOR,
        "category": Category.COMPLETUDE,
        "check": CheckType.REQUIRED_TAGS,
    }
    Rule(**common, params={"tags": ["owner", "environment"]})  # must not raise
    with pytest.raises(ValidationError):
        Rule(**common, params={"tags": []})
    with pytest.raises(ValidationError):
        Rule(**common, params={})


def test_custom_check_needs_a_function_pointer() -> None:
    common: dict[str, object] = {
        "id": "weird-one",
        "severity": Severity.INFO,
        "category": Category.DETTE_DOC,
        "check": CheckType.CUSTOM,
    }
    with pytest.raises(ValidationError):
        Rule(**common, params={})
    Rule(**common, params={"function": "my_module:my_check"})  # must not raise


def test_attribute_coherence_requires_a_pattern() -> None:
    with pytest.raises(ValidationError):
        Rule(
            id="site-coherence",
            severity=Severity.MAJOR,
            category=Category.COHERENCE,
            check=CheckType.ATTRIBUTE_COHERENCE,
            field="name",
            params={},
        )


def test_rule_rejects_unknown_keys() -> None:
    with pytest.raises(ValidationError):
        _regex_rule(severty=Severity.MINOR)  # typo in a key name


# --------------------------------------------------------------------------- Suite


def _suite(rules: list[Rule] | None = None) -> Suite:
    return Suite(
        suite="naming-standards",
        scope=Scope(connector="netbox", object_type="dcim.device", filter={"status": "active"}),
        rules=[_regex_rule()] if rules is None else rules,
    )


def test_valid_suite() -> None:
    suite = _suite()
    assert suite.suite == "naming-standards"
    assert suite.scope.filter == {"status": "active"}
    assert len(suite.rules) == 1


def test_suite_requires_at_least_one_rule() -> None:
    with pytest.raises(ValidationError):
        _suite(rules=[])


def test_suite_rejects_duplicate_rule_ids() -> None:
    with pytest.raises(ValidationError):
        _suite(rules=[_regex_rule(), _regex_rule()])  # same id twice


# ------------------------------------------------------------------ Finding / RunResult


def _finding(severity: Severity = Severity.CRITICAL) -> Finding:
    return Finding(
        suite="naming-standards",
        rule_id="device-naming-convention",
        severity=severity,
        category=Category.CONFORMITE,
        object_type="dcim.device",
        object_id=42,
        object_repr="ABC-router-1",
        message="name 'ABC-router-1' does not match the site-role-index convention",
        url="https://netbox.example/dcim/devices/42/",
    )


def _run_result(findings: list[Finding]) -> RunResult:
    return RunResult(
        metadata=RunMetadata(
            tool_version="0.1.0.dev0",
            started_at=datetime(2026, 7, 17, 12, 0, tzinfo=UTC),
            duration_seconds=1.23,
            connector="netbox",
        ),
        scores=Scores(
            overall=87.5,
            by_category={Category.CONFORMITE: 80.0},
            by_site={"paris": 90.0},
        ),
        findings=findings,
    )


def test_finding_round_trips_through_json() -> None:
    finding = _finding()
    restored = Finding.model_validate_json(finding.model_dump_json())
    assert restored == finding


def test_run_result_counts_findings_by_severity() -> None:
    result = _run_result([_finding(Severity.CRITICAL), _finding(Severity.MINOR), _finding()])
    counts = result.findings_by_severity
    assert counts[Severity.CRITICAL] == 2
    assert counts[Severity.MINOR] == 1
    assert counts[Severity.INFO] == 0


def test_run_result_serializes_to_stable_json() -> None:
    payload = _run_result([_finding()]).model_dump(mode="json")
    assert payload["scores"]["overall"] == 87.5
    assert payload["scores"]["by_category"]["conformite"] == 80.0
    assert payload["findings"][0]["severity"] == "critical"
    assert payload["metadata"]["connector"] == "netbox"
