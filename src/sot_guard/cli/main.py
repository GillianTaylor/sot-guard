"""``sot-guard`` command-line entry point.

A thin adapter over the core: ``audit`` loads YAML rule suites, runs them against a connector
and renders the scored result. ``ci`` (Phase 2) and ``mcp`` (Phase 3) are not wired up yet.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import typer
from rich.console import Console

from sot_guard import __version__
from sot_guard.connectors.base import Connector
from sot_guard.connectors.netbox import NetBoxConnector
from sot_guard.core.engine import run_audit
from sot_guard.reporting.render import render_console, to_json, to_markdown
from sot_guard.rules.loader import RuleLoadError, load_suites

app = typer.Typer(
    name="sot-guard",
    help=(
        "Data-quality & compliance engine for network Sources of Truth (NetBox first). "
        "Read-only. Deterministic. Great Expectations for the network SoT."
    ),
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
)

console = Console()
err_console = Console(stderr=True)


class OutputFormat(StrEnum):
    """Report renderers exposed on the CLI."""

    TABLE = "table"
    JSON = "json"
    MARKDOWN = "markdown"


def build_connector(url: str, token: str) -> Connector:
    """Construct the Source-of-Truth connector (NetBox in Phase 1).

    Isolated at module level so tests can substitute an in-memory connector.
    """
    return NetBoxConnector(url, token)


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"sot-guard {__version__}")
        raise typer.Exit()


@app.callback()
def main_callback(
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        callback=_version_callback,
        is_eager=True,
        help="Show the SoT Guard version and exit.",
    ),
) -> None:
    """SoT Guard — audit the quality of your network Source of Truth."""


@app.command()
def audit(
    rules: Path = typer.Option(
        ...,
        "--rules",
        "-r",
        help="Path to a rules file or a directory of rule suites (YAML).",
    ),
    url: str = typer.Option(
        ...,
        "--url",
        envvar="NETBOX_URL",
        help="Base URL of the NetBox instance (or set NETBOX_URL).",
    ),
    token: str = typer.Option(
        ...,
        "--token",
        envvar="NETBOX_TOKEN",
        help="NetBox API token (or set NETBOX_TOKEN).",
    ),
    output_format: OutputFormat = typer.Option(
        OutputFormat.TABLE,
        "--format",
        "-f",
        help="Report format.",
    ),
    output: Path | None = typer.Option(
        None,
        "--output",
        "-o",
        help="Write the report to a file instead of stdout (json/markdown).",
    ),
) -> None:
    """Run a data-quality audit against a Source of Truth."""
    try:
        suites = load_suites(rules)
    except RuleLoadError as exc:
        err_console.print(f"[red]Failed to load rules:[/] {exc}")
        raise typer.Exit(code=2) from exc

    connector = build_connector(url, token)
    result = run_audit(suites, connector)

    if output_format is OutputFormat.JSON:
        _emit(to_json(result), output)
    elif output_format is OutputFormat.MARKDOWN:
        _emit(to_markdown(result), output)
    else:
        render_console(result, console)


def _emit(text: str, output: Path | None) -> None:
    """Write ``text`` to a file if given, otherwise print it plainly to stdout."""
    if output is not None:
        output.write_text(text + "\n", encoding="utf-8")
        err_console.print(f"[green]Report written to {output}[/]")
    else:
        # Plain stdout (no rich markup) so json/markdown output stays machine-readable.
        print(text)


def main() -> None:
    """Console-script entry point declared in ``pyproject.toml``."""
    app()


if __name__ == "__main__":
    main()
