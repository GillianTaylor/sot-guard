"""Unit tests for the audit engine (Phase 1, written test-first).

The engine is exercised through the ``InMemoryConnector`` — a full audit with no NetBox.
"""

from __future__ import annotations

from sot_guard.connectors.base import SotObject
from sot_guard.connectors.memory import InMemoryConnector
from sot_guard.core.engine import run_audit
from sot_guard.core.models import Category, CheckType, Rule, Scope, Severity, Suite


def _suite() -> Suite:
    return Suite(
        suite="naming",
        scope=Scope(connector="memory", object_type="dcim.device", filter={"status": "active"}),
        rules=[
            Rule(
                id="naming",
                severity=Severity.CRITICAL,
                category=Category.CONFORMITE,
                check=CheckType.REGEX,
                field="name",
                params={"pattern": r"^[a-z]{3}-[a-z]{2,4}-\d{2}$"},
            ),
            Rule(
                id="tags",
                severity=Severity.MAJOR,
                category=Category.COMPLETUDE,
                check=CheckType.REQUIRED_TAGS,
                params={"tags": ["owner"]},
            ),
        ],
    )


def _device(id_: int, name: str, *, tags: tuple[str, ...]) -> SotObject:
    return SotObject(
        object_type="dcim.device",
        id=id_,
        display=name,
        data={"name": name, "status": "active", "site": {"slug": "par"}},
        tags=tags,
        url=f"https://nb/dcim/devices/{id_}/",
    )


def test_run_audit_produces_a_scored_result() -> None:
    objects = [
        _device(1, "par-rtr-01", tags=("owner",)),  # clean
        _device(2, "BADNAME", tags=()),  # fails naming (critical) + tags (major)
    ]
    result = run_audit([_suite()], InMemoryConnector(objects))

    assert result.metadata.objects_evaluated == 2
    assert result.metadata.rules_evaluated == 2
    assert result.metadata.connector == "memory"
    assert len(result.findings) == 2
    # total = 2*(10+5) = 30; failed = 10 (naming/obj2) + 5 (tags/obj2) = 15 -> 50.0
    assert result.scores.overall == 50.0
    assert result.scores.by_site["par"] == 50.0


def test_run_audit_on_clean_data_scores_100() -> None:
    objects = [_device(1, "par-rtr-01", tags=("owner",))]
    result = run_audit([_suite()], InMemoryConnector(objects))
    assert result.findings == []
    assert result.scores.overall == 100.0


def test_run_audit_stamps_metadata() -> None:
    result = run_audit([_suite()], InMemoryConnector([_device(1, "par-rtr-01", tags=("owner",))]))
    assert len(result.metadata.rules_digest or "") == 64  # sha256 hexdigest
    assert result.metadata.duration_seconds >= 0.0
    assert result.metadata.object_types == ["dcim.device"]
    assert result.metadata.suites == ["naming"]


def test_advisory_rule_reports_but_does_not_affect_the_score() -> None:
    suite = Suite(
        suite="advisory",
        scope=Scope(connector="memory", object_type="dcim.device"),
        rules=[
            Rule(
                id="nice-to-have",
                severity=Severity.CRITICAL,
                category=Category.CONFORMITE,
                check=CheckType.REGEX,
                field="name",
                params={"pattern": r"^never-matches$"},
                advisory=True,
            )
        ],
    )
    objects = [_device(1, "anything", tags=()), _device(2, "whatever", tags=())]
    result = run_audit([suite], InMemoryConnector(objects))
    assert len(result.findings) == 2  # every device fails -> both reported
    assert all(f.advisory for f in result.findings)
    assert result.scores.overall == 100.0  # ...but the score is untouched


def test_run_audit_result_is_json_serializable() -> None:
    result = run_audit([_suite()], InMemoryConnector([_device(2, "BADNAME", tags=())]))
    payload = result.model_dump(mode="json")
    assert payload["scores"]["overall"] < 100.0
    assert payload["findings"][0]["object_type"] == "dcim.device"
