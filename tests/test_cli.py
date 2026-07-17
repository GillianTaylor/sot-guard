"""Smoke tests for the SoT Guard command-line interface (Phase 0).

These assert only that the CLI shell is wired up: ``--help`` and ``--version`` work and the
command surface is discoverable. Engine behaviour is tested in Phase 1.
"""

from __future__ import annotations

from typer.testing import CliRunner

from sot_guard import __version__
from sot_guard.cli.main import app

runner = CliRunner()


def test_help_exits_zero_and_lists_audit() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "audit" in result.output


def test_version_flag_reports_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_no_args_renders_help_and_exits_two() -> None:
    # With ``no_args_is_help=True`` a bare invocation renders the usage/help and exits 2
    # (a subcommand is required). It must render help, not crash.
    result = runner.invoke(app, [])
    assert result.exit_code == 2
    assert "Usage" in result.output
