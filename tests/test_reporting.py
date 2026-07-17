"""Unit tests for the reporters (Phase 1, written test-first)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from rich.console import Console

from sot_guard.core.models import (
    Category,
    Finding,
    RunMetadata,
    RunResult,
    Scores,
    Severity,
)
from sot_guard.reporting.render import render_console, to_json, to_markdown


def _result(*, findings: list[Finding] | None = None) -> RunResult:
    default = [
        Finding(
            suite="naming",
            rule_id="device-naming",
            code="FORMAT_MISMATCH",
            severity=Severity.CRITICAL,
            category=Category.CONFORMITE,
            object_type="dcim.device",
            object_id=2,
            object_repr="WeirdName",
            message="'WeirdName' does not match the convention",
            url="https://nb/dcim/devices/2/",
        )
    ]
    return RunResult(
        metadata=RunMetadata(
            tool_version="0.1.0.dev0",
            started_at=datetime(2026, 7, 18, tzinfo=UTC),
            duration_seconds=0.5,
            connector="netbox",
            object_types=["dcim.device"],
            suites=["naming"],
            objects_evaluated=3,
            rules_evaluated=2,
            rules_digest="a" * 64,
        ),
        scores=Scores(
            overall=33.3,
            by_category={Category.CONFORMITE: 33.3},
            by_site={"par": 33.3},
        ),
        findings=default if findings is None else findings,
    )


def test_to_json_is_valid_and_carries_scores_and_findings() -> None:
    payload = json.loads(to_json(_result()))
    assert payload["scores"]["overall"] == 33.3
    assert payload["findings"][0]["object_repr"] == "WeirdName"


def test_to_markdown_has_headline_scores_and_findings() -> None:
    md = to_markdown(_result())
    assert "# SoT Guard" in md
    assert "33.3" in md
    assert "conformite" in md
    assert "device-naming" in md
    assert "WeirdName" in md
    assert "FORMAT_MISMATCH" in md


def test_to_markdown_handles_a_clean_result() -> None:
    md = to_markdown(_result(findings=[]))
    assert "Findings (0)" in md
    assert "clean" in md.lower()


def test_render_console_shows_score_and_finding() -> None:
    console = Console(record=True, width=200)
    render_console(_result(), console)
    text = console.export_text()
    assert "33.3" in text
    assert "device-naming" in text


def test_render_console_handles_a_clean_result() -> None:
    console = Console(record=True, width=200)
    render_console(_result(findings=[]), console)
    assert "clean" in console.export_text().lower()


def test_render_console_does_not_treat_message_brackets_as_markup() -> None:
    finding = Finding(
        suite="s",
        rule_id="regex-rule",
        severity=Severity.CRITICAL,
        category=Category.CONFORMITE,
        object_type="dcim.device",
        object_id=1,
        object_repr="dev1",
        message="'dev1' does not match '^[a-z]{3}-[a-z]{2,4}$'",
    )
    console = Console(record=True, width=200)
    render_console(_result(findings=[finding]), console)
    assert "[a-z]" in console.export_text()
