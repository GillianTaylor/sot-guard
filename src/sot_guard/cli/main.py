"""``sot-guard`` command-line entry point — a thin adapter over the core.

Commands: ``init`` (scaffold starter rules), ``audit`` (run and render a scored audit), ``ci``
(gate a pipeline on regression), ``trend`` (score over time), ``mcp`` (serve the MCP tools).
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import typer
from pydantic import ValidationError
from rich.console import Console

from sot_guard import __version__
from sot_guard.connectors.base import Connector, ConnectorError
from sot_guard.connectors.netbox import NetBoxConnector
from sot_guard.core.baseline import Baseline, baseline_from_result, compare
from sot_guard.core.engine import run_audit
from sot_guard.core.history import HistoryStore
from sot_guard.core.models import RunResult, Suite
from sot_guard.core.trend import compute_trend
from sot_guard.reporting.render import render_console, render_trend, to_json, to_markdown
from sot_guard.rules.loader import RuleLoadError, load_suites
from sot_guard.starter import STARTER_RULES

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


def build_connector(url: str, token: str, *, verify_ssl: bool | str = True) -> Connector:
    """Construct the Source-of-Truth connector (NetBox in Phase 1).

    Isolated at module level so tests can substitute an in-memory connector.
    """
    return NetBoxConnector(url, token, verify_ssl=verify_ssl)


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
    history: Path | None = typer.Option(
        None,
        "--history",
        help="Persist this run to a history directory (feeds `sot-guard trend`).",
    ),
    ca_bundle: Path | None = typer.Option(
        None,
        "--ca-bundle",
        envvar="SOT_GUARD_CA_BUNDLE",
        help="CA bundle for an internal/self-signed NetBox certificate.",
    ),
    insecure: bool = typer.Option(
        False,
        "--insecure",
        envvar="SOT_GUARD_INSECURE",
        help="Disable TLS verification (trusted networks only).",
    ),
) -> None:
    """Run a data-quality audit against a Source of Truth."""
    result = _load_and_run(rules, url, token, verify_ssl=_tls(insecure, ca_bundle))
    if history is not None:
        HistoryStore(history).save(result)

    if output_format is OutputFormat.JSON:
        _emit(to_json(result), output)
    elif output_format is OutputFormat.MARKDOWN:
        _emit(to_markdown(result), output)
    else:
        render_console(result, console)


@app.command()
def ci(
    rules: Path = typer.Option(..., "--rules", "-r", help="Rules file or directory (YAML)."),
    url: str = typer.Option(..., "--url", envvar="NETBOX_URL"),
    token: str = typer.Option(..., "--token", envvar="NETBOX_TOKEN"),
    baseline: Path = typer.Option(
        Path(".sot-guard-baseline.json"),
        "--baseline",
        "-b",
        help="Committed baseline to compare against.",
    ),
    fail_under: float | None = typer.Option(
        None, "--fail-under", help="Also fail if the overall score drops below this value."
    ),
    update_baseline: bool = typer.Option(
        False, "--update-baseline", help="Capture this run as the new baseline and exit 0."
    ),
    history: Path | None = typer.Option(
        None, "--history", help="Also persist this run to a history directory (for trend)."
    ),
    ca_bundle: Path | None = typer.Option(
        None,
        "--ca-bundle",
        envvar="SOT_GUARD_CA_BUNDLE",
        help="CA bundle for an internal/self-signed NetBox certificate.",
    ),
    insecure: bool = typer.Option(
        False,
        "--insecure",
        envvar="SOT_GUARD_INSECURE",
        help="Disable TLS verification (trusted networks only).",
    ),
) -> None:
    """Gate CI: fail on score regression vs the baseline, or on a new critical finding.

    Exit codes: 0 = pass, 1 = quality gate failed, 2 = configuration error.
    """
    result = _load_and_run(rules, url, token, verify_ssl=_tls(insecure, ca_bundle))
    if history is not None:
        HistoryStore(history).save(result)

    if update_baseline:
        snapshot = baseline_from_result(result)
        baseline.write_text(snapshot.model_dump_json(indent=2) + "\n", encoding="utf-8")
        err_console.print(f"[green]Baseline written to {baseline}[/] (score {snapshot.overall})")
        raise typer.Exit(code=0)

    previous: Baseline | None = None
    if baseline.is_file():
        try:
            previous = Baseline.model_validate_json(baseline.read_text(encoding="utf-8"))
        except ValidationError as exc:
            err_console.print(f"[red]Invalid baseline file {baseline}:[/] {exc}")
            raise typer.Exit(code=2) from exc
    else:
        err_console.print(
            f"[yellow]No baseline at {baseline}[/] - comparing against nothing. "
            "Create one with --update-baseline."
        )

    report = compare(result, previous, fail_under=fail_under)
    print(report.model_dump_json(indent=2))
    if not report.passed:
        for reason in report.reasons:
            err_console.print(f"[red]FAIL:[/] {reason}")
        raise typer.Exit(code=1)
    err_console.print(f"[green]PASS[/] - score {report.score}")


@app.command()
def init(
    path: Path = typer.Option(
        Path("rules"), "--path", "-p", help="Directory to scaffold the starter rules in."
    ),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing starter file."),
) -> None:
    """Scaffold a starter rules file to get going."""
    path.mkdir(parents=True, exist_ok=True)
    target = path / "starter.yaml"
    if target.exists() and not force:
        err_console.print(f"[yellow]{target} already exists[/] - pass --force to overwrite.")
        raise typer.Exit(code=1)
    target.write_text(STARTER_RULES, encoding="utf-8")
    console.print(
        f"[green]Wrote {target}[/] - edit it for your conventions, then run: "
        f"sot-guard audit --rules {path} --url ... --token ..."
    )


@app.command()
def trend(
    history: Path = typer.Option(
        Path(".sot-guard-history"),
        "--history",
        "-H",
        help="Directory of runs written by `audit --history`.",
    ),
    last: int | None = typer.Option(None, "--last", "-n", help="Only consider the last N runs."),
    output_format: OutputFormat = typer.Option(
        OutputFormat.TABLE, "--format", "-f", help="Report format (table or json)."
    ),
) -> None:
    """Show how the quality score has moved across recorded runs."""
    results = HistoryStore(history).load_all()
    if not results:
        err_console.print(
            f"[yellow]No runs found in {history}.[/] Run `sot-guard audit --history "
            f"{history}` first."
        )
        raise typer.Exit(code=1)
    if last is not None:
        results = results[-last:]
    the_trend = compute_trend(results)
    if output_format is OutputFormat.JSON:
        print(the_trend.model_dump_json(indent=2))
    else:
        render_trend(the_trend, console)


@app.command()
def mcp() -> None:
    """Start the read-only MCP server over stdio (requires the 'mcp' extra)."""
    try:
        from sot_guard.mcp.server import main as serve
    except ModuleNotFoundError as exc:  # pragma: no cover - exercised via the extra
        err_console.print(
            "[red]The MCP server needs the 'mcp' extra:[/] pip install 'sot-guard[mcp]'"
        )
        raise typer.Exit(code=2) from exc
    serve()


def _tls(insecure: bool, ca_bundle: Path | None) -> bool | str:
    """Resolve the requests-style ``verify`` value from the CLI TLS options."""
    if insecure:
        err_console.print("[yellow]WARNING: TLS certificate verification is disabled.[/]")
        return False
    return str(ca_bundle) if ca_bundle else True


def _load_and_run(rules: Path, url: str, token: str, *, verify_ssl: bool | str = True) -> RunResult:
    """Load the rule suites and run them against the connector (shared by audit and ci)."""
    suites: list[Suite]
    try:
        suites = load_suites(rules)
    except RuleLoadError as exc:
        err_console.print(f"[red]Failed to load rules:[/] {exc}")
        raise typer.Exit(code=2) from exc
    try:
        return run_audit(suites, build_connector(url, token, verify_ssl=verify_ssl))
    except ConnectorError as exc:
        err_console.print(f"[red]Cannot read from the Source of Truth:[/] {exc}")
        raise typer.Exit(code=1) from exc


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
