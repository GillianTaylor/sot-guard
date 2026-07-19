"""End-to-end tests for the wired-up ``sot-guard audit`` command (Phase 1).

The NetBox connector is swapped for an ``InMemoryConnector`` via the module-level factory, so
the full load -> run -> render pipeline is exercised with no network.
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
suite: naming-standards
scope:
  connector: netbox
  object_type: dcim.device
  filter: { status: active }
rules:
  - id: device-naming
    severity: critical
    category: conformite
    check: regex
    field: name
    params: { pattern: "^[a-z]{3}-[a-z]{2,4}-\\\\d{2}$" }
  - id: device-required-tags
    severity: major
    category: completude
    check: required_tags
    params: { tags: [owner] }
"""


def _objects() -> list[SotObject]:
    return [
        SotObject(
            object_type="dcim.device",
            id=1,
            display="par-rtr-01",
            data={"name": "par-rtr-01", "status": "active", "site": {"slug": "par"}},
            tags=("owner",),
            url="https://nb/dcim/devices/1/",
        ),
        SotObject(
            object_type="dcim.device",
            id=2,
            display="BADNAME",
            data={"name": "BADNAME", "status": "active", "site": {"slug": "par"}},
            tags=(),
            url="https://nb/dcim/devices/2/",
        ),
    ]


@pytest.fixture
def rules_file(tmp_path: Path) -> Path:
    path = tmp_path / "naming.yaml"
    path.write_text(_RULES, encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def _fake_connector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cli_main, "build_connector", lambda url, token, **_: InMemoryConnector(_objects())
    )


def test_audit_table_format_prints_score(rules_file: Path) -> None:
    result = runner.invoke(
        cli_main.app,
        ["audit", "--rules", str(rules_file), "--url", "http://x", "--token", "t"],
    )
    assert result.exit_code == 0
    assert "50.0" in result.output
    assert "quality score" in result.output


def test_audit_json_format_is_parseable(rules_file: Path) -> None:
    result = runner.invoke(
        cli_main.app,
        ["audit", "-r", str(rules_file), "--url", "http://x", "--token", "t", "-f", "json"],
    )
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["metadata"]["connector"] == "memory"
    assert payload["scores"]["overall"] < 100.0
    assert len(payload["findings"]) == 2


def test_audit_markdown_format(rules_file: Path) -> None:
    result = runner.invoke(
        cli_main.app,
        ["audit", "-r", str(rules_file), "--url", "http://x", "--token", "t", "-f", "markdown"],
    )
    assert result.exit_code == 0
    assert "# SoT Guard audit" in result.output


def test_audit_writes_output_file(rules_file: Path, tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    result = runner.invoke(
        cli_main.app,
        [
            "audit",
            "-r",
            str(rules_file),
            "--url",
            "http://x",
            "--token",
            "t",
            "-f",
            "json",
            "-o",
            str(out),
        ],
    )
    assert result.exit_code == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["scores"]["overall"] < 100.0


def test_audit_bad_rules_path_exits_2() -> None:
    result = runner.invoke(
        cli_main.app,
        ["audit", "-r", "does-not-exist", "--url", "http://x", "--token", "t"],
    )
    assert result.exit_code == 2


def test_audit_connector_error_exits_1_cleanly(
    rules_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sot_guard.connectors.base import Connector, ConnectorError

    class _FailingConnector(Connector):
        name = "failing"

        def fetch(self, object_type, filters=None):  # type: ignore[no-untyped-def]
            raise ConnectorError("Invalid token")
            yield  # pragma: no cover - makes this a generator

    monkeypatch.setattr(cli_main, "build_connector", lambda url, token, **_: _FailingConnector())
    result = runner.invoke(
        cli_main.app,
        ["audit", "-r", str(rules_file), "--url", "http://x", "--token", "bad"],
    )
    assert result.exit_code == 1
    assert "Cannot read from the Source of Truth" in result.output


def test_tls_options_resolve_to_a_requests_verify_value() -> None:
    from pathlib import Path as P

    assert cli_main._tls(insecure=False, ca_bundle=None) is True
    assert cli_main._tls(insecure=True, ca_bundle=None) is False
    assert cli_main._tls(insecure=False, ca_bundle=P("/ca.pem")) == str(P("/ca.pem"))


def test_audit_invalid_format_exits_2(rules_file: Path) -> None:
    result = runner.invoke(
        cli_main.app,
        ["audit", "-r", str(rules_file), "--url", "http://x", "--token", "t", "-f", "xml"],
    )
    assert result.exit_code == 2
