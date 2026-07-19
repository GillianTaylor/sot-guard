"""Renderers for a :class:`RunResult`: rich console output, Markdown and JSON.

Pure with respect to the Source of Truth: renderers never re-query it, they only format a
RunResult the engine already produced.
"""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from sot_guard.core.models import Finding, RunResult, Severity
from sot_guard.core.trend import Trend, TrendDirection

_SPARK_LEVELS = "▁▂▃▄▅▆▇█"
_SPARK_ASCII = ".:-=+*#@"  # 8 levels for terminals that cannot encode unicode blocks
_DIRECTION_STYLE = {
    TrendDirection.IMPROVING: "bold green",
    TrendDirection.REGRESSING: "bold red",
    TrendDirection.STABLE: "yellow",
}

_SEVERITY_ORDER = {Severity.CRITICAL: 0, Severity.MAJOR: 1, Severity.MINOR: 2, Severity.INFO: 3}
_SEVERITY_STYLE = {
    Severity.CRITICAL: "bold red",
    Severity.MAJOR: "red",
    Severity.MINOR: "yellow",
    Severity.INFO: "dim",
}


def to_json(result: RunResult, *, indent: int | None = 2) -> str:
    """Serialize a RunResult to stable, historisable JSON."""
    return result.model_dump_json(indent=indent)


def to_markdown(result: RunResult) -> str:
    """Render a RunResult as a shareable Markdown report."""
    meta = result.metadata
    scores = result.scores
    out: list[str] = [
        f"# SoT Guard audit - {meta.connector}",
        "",
        f"**Overall score: {scores.overall:.1f} / 100**",
        "",
    ]
    if scores.by_category:
        out += ["| Category | Score |", "| --- | --- |"]
        out += [
            f"| {category.value} | {value:.1f} |" for category, value in scores.by_category.items()
        ]
        out.append("")
    if scores.by_site:
        out += ["| Site | Score |", "| --- | --- |"]
        out += [f"| {site} | {value:.1f} |" for site, value in scores.by_site.items()]
        out.append("")
    out += [f"## Findings ({len(result.findings)})", ""]
    if result.findings:
        out += [
            "| Severity | Code | Category | Object | Rule | Message | Link |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for finding in _sorted_findings(result):
            obj = finding.object_repr or str(finding.object_id)
            link = f"[link]({finding.url})" if finding.url else ""
            severity = finding.severity.value + (" (advisory)" if finding.advisory else "")
            out.append(
                f"| {severity} | {finding.code} | {finding.category.value} | {obj} "
                f"| {finding.rule_id} | {_md_escape(finding.message)} | {link} |"
            )
    else:
        out.append("No findings - the source of truth is clean.")
    out += [
        "",
        f"_Run: {meta.objects_evaluated} objects, {meta.rules_evaluated} rules, "
        f"{meta.duration_seconds:.2f}s, digest `{(meta.rules_digest or '')[:12]}`._",
    ]
    return "\n".join(out)


def render_console(result: RunResult, console: Console | None = None) -> None:
    """Print a score summary panel and a severity-sorted findings table to the console."""
    console = console or Console()
    console.print(_score_panel(result))
    if result.findings:
        console.print(_findings_table(result))
    else:
        console.print("[bold green]No findings - the source of truth is clean.[/]")


def _score_style(score: float) -> str:
    if score >= 90.0:
        return "bold green"
    if score >= 70.0:
        return "yellow"
    return "bold red"


def _sorted_findings(result: RunResult) -> list[Finding]:
    return sorted(result.findings, key=lambda f: (_SEVERITY_ORDER[f.severity], f.rule_id))


def _score_panel(result: RunResult) -> Panel:
    scores = result.scores
    meta = result.metadata
    lines = [f"[{_score_style(scores.overall)}]{scores.overall:.1f}[/] / 100  overall"]
    if scores.by_category:
        cats = "   ".join(
            f"{c.value}: [{_score_style(v)}]{v:.1f}[/]" for c, v in scores.by_category.items()
        )
        lines.append(f"by category  {cats}")
    if scores.by_site:
        sites = "   ".join(f"{s}: [{_score_style(v)}]{v:.1f}[/]" for s, v in scores.by_site.items())
        lines.append(f"by site      {sites}")
    lines.append(
        f"[dim]{meta.objects_evaluated} objects | {meta.rules_evaluated} rules | "
        f"{len(result.findings)} findings | {meta.duration_seconds:.2f}s | {meta.connector}[/]"
    )
    return Panel("\n".join(lines), title="SoT Guard - quality score", expand=False)


def _findings_table(result: RunResult) -> Table:
    table = Table(title=f"Findings ({len(result.findings)})")
    for column in ("Severity", "Code", "Category", "Object", "Rule", "Message"):
        table.add_column(column)
    for finding in _sorted_findings(result):
        # Wrap data cells in Text so regex/bracket content in messages is never parsed as
        # rich markup; only the severity cell carries an intentional style.
        severity = finding.severity.value + (" (adv)" if finding.advisory else "")
        table.add_row(
            Text(severity, style="dim" if finding.advisory else _SEVERITY_STYLE[finding.severity]),
            Text(finding.code),
            Text(finding.category.value),
            Text(finding.object_repr or str(finding.object_id)),
            Text(finding.rule_id),
            Text(finding.message),
        )
    return table


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|")


def sparkline(
    values: list[float], low: float = 0.0, high: float = 100.0, *, ascii_only: bool = False
) -> str:
    """Render a list of scores as a compact sparkline (ASCII fallback for legacy terminals)."""
    if not values:
        return ""
    levels = _SPARK_ASCII if ascii_only else _SPARK_LEVELS
    span = high - low
    chars = []
    for value in values:
        ratio = 0.0 if span == 0 else (value - low) / span
        index = max(0, min(len(levels) - 1, round(ratio * (len(levels) - 1))))
        chars.append(levels[index])
    return "".join(chars)


def render_trend(trend: Trend, console: Console | None = None) -> None:
    """Print a score-over-time summary: sparkline, verdict, and a per-run table."""
    console = console or Console()
    if trend.runs == 0:
        console.print("[dim]No runs recorded yet.[/]")
        return

    style = _DIRECTION_STYLE[trend.direction]
    ascii_only = "utf" not in (console.encoding or "").lower()
    spark = sparkline([p.overall for p in trend.points], ascii_only=ascii_only)
    change = f"{trend.change:+.1f}" if trend.change is not None else "n/a"
    lines = [
        f"{spark}   [{style}]{trend.direction.value}[/]  ({change} over {trend.runs} runs)",
        f"first [bold]{trend.first_score}[/]  ->  latest [{_score_style(trend.latest_score or 0)}]"
        f"{trend.latest_score}[/]",
    ]
    if trend.category_change:
        cats = "   ".join(f"{c.value}: {v:+.1f}" for c, v in sorted(trend.category_change.items()))
        lines.append(f"[dim]by category  {cats}[/]")
    console.print(Panel("\n".join(lines), title="SoT Guard - quality trend", expand=False))

    table = Table(show_edge=False)
    table.add_column("Run (UTC)")
    table.add_column("Score", justify="right")
    table.add_column("Delta", justify="right")
    table.add_column("Findings", justify="right")
    for point in trend.points:
        delta = "" if point.delta is None else f"{point.delta:+.1f}"
        delta_style = "green" if (point.delta or 0) > 0 else "red" if (point.delta or 0) < 0 else ""
        table.add_row(
            Text(point.started_at.strftime("%Y-%m-%d %H:%M:%S")),
            Text(f"{point.overall:.1f}", style=_score_style(point.overall)),
            Text(delta, style=delta_style),
            Text(str(point.findings)),
        )
    console.print(table)
