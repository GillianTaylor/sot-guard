<!-- TODO(owner): replace OWNER with the real GitHub org/user once the repo is pushed. -->

# SoT Guard

> **Great Expectations for the network Source of Truth.**

[![CI](https://github.com/OWNER/sot-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/sot-guard/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![Status](https://img.shields.io/badge/status-pre--alpha-orange.svg)](#roadmap)

**SoT Guard** is a deterministic, **read-only** data-quality and compliance engine for
network Sources of Truth. It audits the *data* held in your SoT (NetBox first), scores it,
tracks the trend over time, and produces actionable reports — from the **CLI**, in **CI**,
or over **MCP**.

> [!WARNING]
> **Status: pre-alpha (Phase 0 — skeleton).** SoT Guard is being built in the open, phase
> by phase. Today only the project skeleton and the CLI shell are wired up. See the
> [roadmap](#roadmap) for what works and what is coming.

## The problem

Every real NetBox instance accumulates dirty data: inconsistent naming, missing tags,
role/site/status incoherence, duplicate IPs, documentation debt. Automation — and tomorrow's
AI agents — fail *silently* on that data.

Write-time validators (NetBox custom validators) and *configuration* compliance engines
(validity, golden config) already exist. But no OSS tool does **batch auditing of the SoT
data itself** — with scoring, trend, an actionable report, and CLI / CI / MCP interfaces on
a single core. That is the gap SoT Guard fills.

## What it does — and deliberately does not

**It does**

- Read-only **batch audit** of the SoT data against declarative, versionable **YAML rules**.
- **Scoring** (0–100), weighted by severity and broken down by category and by site.
- Four quality categories: **conformité** (conformity), **cohérence** (consistency),
  **complétude** (completeness), **dette documentaire** (documentation debt).
- **Reports**: `rich` console table, Markdown export, structured JSON (historisable for trend).
- A **CI gate** (the "dbt test of the network") and a read-only **MCP server** for AI agents.

**It does not** (by design)

- **Never writes to the SoT.** Write-time enforcement stays with NetBox custom validators.
- No runtime device-state collection. No web UI. **No LLM in the evaluation path** — rules
  are deterministic code; results are reproducible.

## Quickstart

> Pre-alpha, installed from source. The `audit` command lands in Phase 1.

```bash
git clone https://github.com/OWNER/sot-guard
cd sot-guard

# With uv (recommended)
uv sync --extra dev
uv run sot-guard --help

# ...or with pip
pip install -e ".[dev]"
sot-guard --help
```

NetBox credentials are read from `--url` / `--token` or from the `NETBOX_URL` /
`NETBOX_TOKEN` environment variables.

## Rule suite — target schema (Phase 1)

Rules are declarative YAML, versioned in Git alongside your infrastructure code:

```yaml
# rules/naming.yaml
suite: naming-standards
scope:
  connector: netbox
  object_type: dcim.device
  filter: { status: active }        # NetBox API filters
rules:
  - id: device-naming-convention
    description: "Hostnames follow <site>-<role>-<index>"
    severity: critical              # critical | major | minor | info
    category: conformite            # conformite | coherence | completude | dette-doc
    check: regex
    field: name
    params:
      pattern: "^(?P<site>[a-z]{3})-(?P<role>[a-z]{2,4})-(?P<index>\\d{2})$"
      derive_from_attributes: true  # name-encoded site/role must match SoT attributes
  - id: device-required-tags
    severity: major
    category: completude
    check: required_tags
    params: { tags: [owner, environment] }
```

Check types (v1): `regex`, `required_field`, `required_tags`, `unique`,
`attribute_coherence`, `custom` (a pointer to a Python function for complex rules).

## Roadmap

| Phase | Scope | Status |
| ----- | ----- | ------ |
| **0** | Repo skeleton, packaging, ruff, pytest, CI, CLI shell | ✅ done |
| **1** | Pydantic models, YAML parser, NetBox connector, 5 checks, scoring, reports | 🚧 next |
| **2** | `sot-guard ci` — score-regression / critical-finding gate, GitHub Actions example | ⬜ planned |
| **3** | Read-only **MCP server** (`run_audit`, `get_last_results`, `explain_finding`, `get_quality_score`) | ⬜ planned |
| **4** | Multi-source reconciliation (DiffSync: NetBox vs DNS vs legacy CSV) | ⬜ later |

## Design principles

1. **Deterministic core** — rules are deterministic code; no LLM in the evaluation path.
2. **Strictly read-only** — SoT Guard never mutates the Source of Truth.
3. **One core, many interfaces** — a pure Python library; CLI, CI and MCP are thin adapters.
4. **Abstract connectors** — NetBox first, but the connector interface is built to admit
   Nautobot and Infrahub without touching the engine.
5. **Declarative first** — versionable YAML rules, with a Python escape hatch for complex checks.
6. **Historisable results** — every run yields structured JSON for scoring, trend and diffs.

## Development

```bash
uv sync --extra dev
uv run ruff check .          # lint
uv run ruff format --check . # formatting
uv run pytest                # unit tests (integration tests need '-m integration')
```

Engine work is **test-driven**: every check ships with its tests. Unit tests mock the
connector and require no live NetBox; integration tests sit behind the `integration` marker.

## License

[Apache-2.0](LICENSE).
