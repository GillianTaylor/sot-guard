"""End-to-end tests for `sot-guard trend` and `audit --history` (test-first)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sot_guard.cli import main as cli_main
from sot_guard.connectors.base import SotObject
from sot_guard.connectors.memory import InMemoryConnector
from sot_guard.core.history import HistoryStore
from sot_guard.core.models import Category, RunMetadata, RunResult, Scores

runner = CliRunner()

_RULES = """\
suite: naming
scope:
  connector: netbox
  object_type: dcim.device
rules:
  - id: device-naming
    severity: critical
    category: conformite
    check: regex
    field: name
    params: { pattern: "^[a-z]{3}-[a-z]{2,4}-\\\\d{2}$" }
"""


def _seed_history(directory: Path, scores: list[float]) -> None:
    store = HistoryStore(directory)
    for i, score in enumerate(scores):
        store.save(
            RunResult(
                metadata=RunMetadata(
                    tool_version="0.1.0.dev0",
                    started_at=datetime(2026, 7, 19, 10 + i, 0, tzinfo=UTC),
                    duration_seconds=0.1,
                    connector="memory",
                ),
                scores=Scores(overall=score, by_category={Category.CONFORMITE: score}),
                findings=[],
            )
        )


def test_trend_table_reports_direction(tmp_path: Path) -> None:
    _seed_history(tmp_path, [80.0, 90.0, 95.0])
    result = runner.invoke(cli_main.app, ["trend", "-H", str(tmp_path)])
    assert result.exit_code == 0
    assert "improving" in result.output
    assert "95.0" in result.output


def test_trend_json_format(tmp_path: Path) -> None:
    _seed_history(tmp_path, [90.0, 85.0])
    result = runner.invoke(cli_main.app, ["trend", "-H", str(tmp_path), "-f", "json"])
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["direction"] == "regressing"
    assert payload["change"] == -5.0


def test_trend_last_n(tmp_path: Path) -> None:
    _seed_history(tmp_path, [10.0, 20.0, 100.0])
    result = runner.invoke(cli_main.app, ["trend", "-H", str(tmp_path), "-n", "2", "-f", "json"])
    payload = json.loads(result.output)
    assert payload["runs"] == 2
    assert payload["first_score"] == 20.0  # the first of the last two


def test_trend_without_history_exits_1(tmp_path: Path) -> None:
    result = runner.invoke(cli_main.app, ["trend", "-H", str(tmp_path / "empty")])
    assert result.exit_code == 1


def test_audit_history_persists_a_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rules = tmp_path / "r.yaml"
    rules.write_text(_RULES, encoding="utf-8")
    objects = [
        SotObject(
            object_type="dcim.device",
            id=1,
            display="par-rtr-01",
            data={"name": "par-rtr-01", "site": {"slug": "par"}},
        )
    ]
    monkeypatch.setattr(
        cli_main, "build_connector", lambda url, token, **_: InMemoryConnector(objects)
    )
    hist = tmp_path / "hist"
    result = runner.invoke(
        cli_main.app,
        [
            "audit",
            "-r",
            str(rules),
            "--url",
            "x",
            "--token",
            "y",
            "-f",
            "json",
            "--history",
            str(hist),
        ],
    )
    assert result.exit_code == 0
    assert len(HistoryStore(hist).load_all()) == 1
