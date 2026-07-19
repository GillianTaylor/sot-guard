"""End-to-end tests for `sot-guard ci` (Phase 2).

The connector is swapped for an in-memory one, so the whole gate — load, run, compare against
a baseline on disk, exit code — is exercised without a network.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sot_guard.cli import main as cli_main
from sot_guard.connectors.base import SotObject
from sot_guard.connectors.memory import InMemoryConnector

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


def _device(id_: int, name: str) -> SotObject:
    return SotObject(
        object_type="dcim.device",
        id=id_,
        display=name,
        data={"name": name, "site": {"slug": "par"}},
    )


CLEAN = [_device(1, "par-rtr-01"), _device(2, "par-rtr-02")]
DIRTY = [_device(1, "par-rtr-01"), _device(2, "BADNAME")]


@pytest.fixture
def rules_file(tmp_path: Path) -> Path:
    path = tmp_path / "naming.yaml"
    path.write_text(_RULES, encoding="utf-8")
    return path


def _use(monkeypatch: pytest.MonkeyPatch, objects: list[SotObject]) -> None:
    monkeypatch.setattr(
        cli_main, "build_connector", lambda url, token, **_: InMemoryConnector(objects)
    )


def _ci(rules: Path, baseline: Path, *extra: str) -> object:
    return runner.invoke(
        cli_main.app,
        ["ci", "-r", str(rules), "--url", "http://x", "--token", "t", "-b", str(baseline), *extra],
    )


def test_update_baseline_writes_the_file_and_exits_zero(
    rules_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, CLEAN)
    baseline = tmp_path / "baseline.json"
    result = _ci(rules_file, baseline, "--update-baseline")
    assert result.exit_code == 0  # type: ignore[attr-defined]
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["overall"] == 100.0


def test_ci_passes_when_nothing_regressed(
    rules_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, CLEAN)
    baseline = tmp_path / "baseline.json"
    _ci(rules_file, baseline, "--update-baseline")
    result = _ci(rules_file, baseline)
    assert result.exit_code == 0  # type: ignore[attr-defined]


def test_ci_fails_on_regression_and_new_critical(
    rules_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, CLEAN)
    baseline = tmp_path / "baseline.json"
    _ci(rules_file, baseline, "--update-baseline")

    _use(monkeypatch, DIRTY)  # data degrades
    result = _ci(rules_file, baseline)
    assert result.exit_code == 1  # type: ignore[attr-defined]
    report = json.loads(result.stdout)  # type: ignore[attr-defined]
    assert report["passed"] is False
    assert report["score_delta"] < 0
    assert len(report["new_critical"]) == 1


def test_ci_without_a_baseline_passes_but_warns(
    rules_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, DIRTY)
    result = _ci(rules_file, tmp_path / "missing.json")
    assert result.exit_code == 0  # type: ignore[attr-defined]


def test_ci_fail_under_threshold(
    rules_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, DIRTY)
    result = _ci(rules_file, tmp_path / "missing.json", "--fail-under", "90")
    assert result.exit_code == 1  # type: ignore[attr-defined]


def test_ci_rejects_a_corrupt_baseline(
    rules_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, CLEAN)
    baseline = tmp_path / "bad.json"
    baseline.write_text("{not valid}", encoding="utf-8")
    result = _ci(rules_file, baseline)
    assert result.exit_code == 2  # type: ignore[attr-defined]
