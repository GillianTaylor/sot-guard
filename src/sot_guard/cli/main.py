"""``sot-guard`` command-line entry point.

Phase 0 ships the command skeleton only: ``--version`` and a ``--help`` that work end to end.
The ``audit`` command advertises its intended interface but is implemented in Phase 1;
``ci`` (Phase 2) and ``mcp`` (Phase 3) are not wired up yet.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

from sot_guard import __version__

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
    output_format: str = typer.Option(
        "table",
        "--format",
        "-f",
        help="Report format: table | json | markdown.",
    ),
) -> None:
    """Run a data-quality audit against a Source of Truth. [dim](Phase 1)[/]"""
    err_console.print(
        "[yellow]`sot-guard audit` is not implemented yet — it lands in Phase 1 "
        "(engine + NetBox connector + checks).[/]"
    )
    raise typer.Exit(code=1)


def main() -> None:
    """Console-script entry point declared in ``pyproject.toml``."""
    app()


if __name__ == "__main__":
    main()
