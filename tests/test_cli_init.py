"""Tests for `sot-guard init` (test-first)."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from sot_guard.cli import main as cli_main
from sot_guard.rules.loader import load_suite

runner = CliRunner()


def test_init_writes_a_loadable_starter(tmp_path: Path) -> None:
    target = tmp_path / "rules"
    result = runner.invoke(cli_main.app, ["init", "--path", str(target)])
    assert result.exit_code == 0
    starter = target / "starter.yaml"
    assert starter.is_file()
    # the scaffolded file must be a valid, loadable suite
    suite = load_suite(starter)
    assert suite.suite == "starter"
    assert len(suite.rules) >= 1


def test_init_refuses_to_overwrite_without_force(tmp_path: Path) -> None:
    target = tmp_path / "rules"
    runner.invoke(cli_main.app, ["init", "--path", str(target)])
    result = runner.invoke(cli_main.app, ["init", "--path", str(target)])
    assert result.exit_code == 1


def test_init_force_overwrites(tmp_path: Path) -> None:
    target = tmp_path / "rules"
    runner.invoke(cli_main.app, ["init", "--path", str(target)])
    (target / "starter.yaml").write_text("clobbered", encoding="utf-8")
    result = runner.invoke(cli_main.app, ["init", "--path", str(target), "--force"])
    assert result.exit_code == 0
    assert load_suite(target / "starter.yaml").suite == "starter"
