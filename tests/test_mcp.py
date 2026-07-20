"""Tests for the MCP layer: history store, explanations, and the server tools (Phase 3)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytest.importorskip("fastmcp")

from sot_guard.connectors.base import SotObject
from sot_guard.connectors.memory import InMemoryConnector
from sot_guard.core.history import HistoryStore
from sot_guard.core.models import (
    Category,
    Finding,
    RunMetadata,
    RunResult,
    Scores,
    Severity,
)
from sot_guard.mcp import server as mcp_server
from sot_guard.mcp.explain import explain_code


def _result(overall: float = 90.0, started: int = 12) -> RunResult:
    return RunResult(
        metadata=RunMetadata(
            tool_version="0.1.0.dev0",
            started_at=datetime(2026, 7, 19, started, 0, tzinfo=UTC),
            duration_seconds=0.1,
            connector="memory",
            rules_digest="abc",
        ),
        scores=Scores(
            overall=overall,
            by_category={Category.CONFORMITE: overall},
            by_site={"par": overall, "lon": 100.0},
        ),
        findings=[
            Finding(
                suite="s",
                rule_id="naming",
                code="FORMAT_MISMATCH",
                severity=Severity.CRITICAL,
                category=Category.CONFORMITE,
                object_type="dcim.device",
                object_id=2,
                object_repr="BADNAME",
                message="'BADNAME' does not match",
                url="http://nb/dcim/devices/2/",
            )
        ],
    )


# ---------------------------------------------------------------------- HistoryStore


def test_history_save_and_latest_round_trip(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path)
    assert store.latest() is None
    store.save(_result(80.0, started=10))
    store.save(_result(90.0, started=11))
    latest = store.latest()
    assert latest is not None
    assert latest.scores.overall == 90.0  # the most recent run
    assert len(store.list_runs()) == 2


# ------------------------------------------------------------------------- explain


def test_explain_code_is_factual_and_actionable() -> None:
    info = explain_code("ATTRIBUTE_INCOHERENCE")
    assert info["code"] == "ATTRIBUTE_INCOHERENCE"
    assert info["meaning"]
    assert info["how_to_fix"]


def test_explain_unknown_code_does_not_crash() -> None:
    assert explain_code("NOPE")["code"] == "NOPE"


def test_every_finding_code_has_an_explanation() -> None:
    from sot_guard.core.models import FindingCode

    for code in FindingCode:
        info = explain_code(code.value)
        assert info["meaning"] != "Unknown finding code.", f"missing explanation for {code.value}"
        assert info["how_to_fix"]


# ------------------------------------------------------------------- server tools


def test_get_quality_score_reads_latest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = HistoryStore(tmp_path)
    store.save(_result(88.0))
    monkeypatch.setattr(mcp_server, "_history", lambda: store)

    overall = mcp_server._get_quality_score_impl(None)
    assert overall["overall"] == 88.0
    assert overall["by_site"]["par"] == 88.0

    site = mcp_server._get_quality_score_impl("lon")
    assert site["site"] == "lon"
    assert site["score"] == 100.0


def test_get_last_results_filters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = HistoryStore(tmp_path)
    store.save(_result())
    monkeypatch.setattr(mcp_server, "_history", lambda: store)

    everything = mcp_server._get_last_results_impl(None, None, 50)
    assert everything["count"] == 1

    filtered = mcp_server._get_last_results_impl("MISSING_FIELD", None, 50)
    assert filtered["count"] == 0  # no missing-field finding in the fixture


def _many_findings(n: int) -> RunResult:
    result = _result()
    result.findings = [
        Finding(
            suite="s",
            rule_id="naming" if i % 2 else "tags",
            code="FORMAT_MISMATCH" if i % 2 else "MISSING_TAGS",
            severity=Severity.CRITICAL if i % 2 else Severity.MAJOR,
            category=Category.CONFORMITE,
            object_type="dcim.device",
            object_id=i,
            object_repr=f"dev-{i}",
            message="something is wrong with this object",
        )
        for i in range(40)
    ]
    return result


def test_get_last_results_leads_with_the_distribution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = HistoryStore(tmp_path)
    store.save(_many_findings(40))
    monkeypatch.setattr(mcp_server, "_history", lambda: store)

    shape = mcp_server._get_last_results_impl(None, None, 10)
    # the full distribution is always complete, even though the detail is truncated
    assert shape["count"] == 40
    assert shape["by_code"] == {"FORMAT_MISMATCH": 20, "MISSING_TAGS": 20}
    assert shape["by_severity"] == {"critical": 20, "major": 20}
    assert len(shape["findings"]) == 10
    assert "hint" in shape  # tells the caller how to drill down

    drilled = mcp_server._get_last_results_impl("MISSING_TAGS", None, 50)
    assert drilled["count"] == 20
    assert "hint" not in drilled  # nothing was truncated


def test_get_trend_impl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = HistoryStore(tmp_path)
    store.save(_result(80.0, started=10))
    store.save(_result(90.0, started=11))
    monkeypatch.setattr(mcp_server, "_history", lambda: store)

    trend = mcp_server._get_trend_impl(None)
    assert trend["direction"] == "improving"
    assert trend["change"] == 10.0
    assert len(trend["points"]) == 2


def test_explain_finding_enriches_with_occurrences(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = HistoryStore(tmp_path)
    store.save(_result())
    monkeypatch.setattr(mcp_server, "_history", lambda: store)

    info = mcp_server._explain_finding_impl("FORMAT_MISMATCH", None)
    assert info["code"] == "FORMAT_MISMATCH"
    assert info["occurrences_in_last_run"] == 1


def test_run_audit_impl_persists_and_summarizes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rules = tmp_path / "r.yaml"
    rules.write_text(
        "suite: s\n"
        "scope: { connector: netbox, object_type: dcim.device }\n"
        "rules:\n"
        "  - id: naming\n"
        "    severity: critical\n"
        "    category: conformite\n"
        "    check: regex\n"
        "    field: name\n"
        '    params: { pattern: "^[a-z]{3}-[a-z]{2,4}-\\\\d{2}$" }\n',
        encoding="utf-8",
    )
    objects = [
        SotObject(
            object_type="dcim.device",
            id=1,
            display="par-rtr-01",
            data={"name": "par-rtr-01", "site": {"slug": "par"}},
        ),
        SotObject(
            object_type="dcim.device",
            id=2,
            display="BADNAME",
            data={"name": "BADNAME", "site": {"slug": "par"}},
        ),
    ]
    store = HistoryStore(tmp_path / "hist")
    monkeypatch.setattr(mcp_server, "_history", lambda: store)
    monkeypatch.setattr(mcp_server, "build_connector", lambda: InMemoryConnector(objects))

    summary = mcp_server._run_audit_impl(str(rules))
    assert summary["findings"] == 1
    assert summary["scores"]["overall"] < 100.0
    assert store.latest() is not None  # the run was persisted


def test_server_tools_are_reachable_over_mcp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = HistoryStore(tmp_path)
    store.save(_result(77.0))
    monkeypatch.setattr(mcp_server, "_history", lambda: store)

    async def _call() -> object:
        from fastmcp import Client

        async with Client(mcp_server.mcp) as client:
            tools = {t.name for t in await client.list_tools()}
            assert {
                "run_audit",
                "get_quality_score",
                "get_last_results",
                "get_trend",
                "explain_finding",
            } <= tools
            result = await client.call_tool("get_quality_score", {})
            return result.data

    data = asyncio.run(_call())
    assert data["overall"] == 77.0
