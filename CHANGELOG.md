# Changelog

All notable changes to SoT Guard are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims to follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

The initial alpha. Phases 0–3 of the mission are complete.

### Added

- **Deterministic core engine** — pydantic models (Rule, Suite, Finding, RunResult), a YAML
  rule loader, a scoped audit engine, and severity-weighted scoring (weighted pass-rate,
  weights 10/5/2/1) reported overall, per category and per site.
- **Nine checks** — `regex` (with `derive_from_attributes`), `required_field`,
  `required_tags`, `unique`, `min_max`, `aggregate` (counts related objects in one bulk
  query), `attribute_coherence` (with `strip_prefix`/`strip_suffix`/`map`/`ignore_case`
  normalization), `reference_coherence` (cross-object), and `custom` (a Python escape hatch).
- **Advisory rules** — `advisory: true` reports a finding without affecting the score or
  failing CI (a SodaCL-style *warn*).
- **Stable finding codes** — a fixed taxonomy so trend, CI and MCP can key on the *kind* of
  issue independently of a rule id.
- **Connectors** — an abstract, read-only `Connector` interface, a NetBox connector (pynetbox;
  pagination, filters, nested data, web URLs) that wraps API/network failures in a
  backend-agnostic `ConnectorError`, and an `InMemoryConnector` for tests and demos.
- **Reporters** — a markup-safe `rich` console table, and Markdown and JSON exports.
- **CLI** — `sot-guard audit`, `ci`, `trend`, and `mcp`.
- **CI gate** — `sot-guard ci` fails on score regression versus a committed baseline or on a
  new critical finding, with a stable JSON verdict and a ready-made GitHub Actions workflow.
- **Trend analysis** — run history persistence and `sot-guard trend` (with an ASCII-safe
  sparkline) to see the score move over time.
- **MCP server** — a read-only FastMCP server over stdio exposing `run_audit`,
  `get_quality_score`, `get_last_results`, `get_trend` and `explain_finding` (factual, no LLM).
  `get_last_results` leads with the complete distribution (`by_code`, `by_severity`) and a
  bounded sample, so a caller sees the whole shape cheaply and then drills down with a filter —
  measured 3.3x cheaper than pulling a raw unfiltered slice, and more informative.
- **Tooling** — `scripts/inject_drift.py` to inject reversible, replayable drift into a lab
  NetBox for integration testing and demos, and `scripts/demo.py`, a narrated read-only
  three-act demo that finds a real defect in the official NetBox demo dataset.
- **Documentation** — a versioned [`docs/`](docs/) set: concepts, architecture (with diagrams),
  a full checks reference, a four-level testing guide, a presentation guide and an operations
  runbook.

[Unreleased]: https://github.com/GillianTaylor/sot-guard/commits/main
