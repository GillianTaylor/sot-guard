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
            out.append(
                f"| {finding.severity.value} | {finding.code} | {finding.category.value} | {obj} "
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
        table.add_row(
            Text(finding.severity.value, style=_SEVERITY_STYLE[finding.severity]),
            Text(finding.code),
            Text(finding.category.value),
            Text(finding.object_repr or str(finding.object_id)),
            Text(finding.rule_id),
            Text(finding.message),
        )
    return table


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|")
