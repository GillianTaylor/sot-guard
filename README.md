
# SoT Guard

> **Great Expectations for the network Source of Truth.**

[![CI](https://github.com/GillianTaylor/sot-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/GillianTaylor/sot-guard/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![Status](https://img.shields.io/badge/status-alpha-yellow.svg)](#roadmap)

**SoT Guard** is a deterministic, **read-only** data-quality and compliance engine for
network Sources of Truth. It audits the *data* held in your SoT (NetBox first), scores it,
tracks the trend over time, and produces actionable reports — from the **CLI**, in **CI**,
or over **MCP**.

> [!NOTE]
> **Status: alpha, built in the open.** Phases 0–3 are done: the engine, the NetBox connector,
> **9 checks**, severity-weighted scoring, the **CI gate**, **trend** analysis and a read-only
> **MCP server** all work today and are validated against `netbox-docker` demo data. See the
> [roadmap](#roadmap).

## Documentation

Full documentation lives in [`docs/`](docs/):

| Document | Read it when you want to… |
| --- | --- |
| [Concepts](docs/concepts.md) | Understand what the tool does and why the SoT-data gap exists. |
| [Architecture](docs/architecture.md) | See the internals end to end, with diagrams. |
| [Checks reference](docs/checks.md) | Write rules — all nine check types and their parameters. |
| [Testing guide](docs/testing.md) | Verify it, from zero-risk unit tests to your production NetBox. |
| [Demo & presentation](docs/demo.md) | Show it to network engineers and have it hold up. |
| [Operations](docs/operations.md) | Run it for real: tokens, TLS, CI, scale, MCP, troubleshooting. |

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

> Alpha, installed from source.

```bash
git clone https://github.com/GillianTaylor/sot-guard
cd sot-guard

# With uv (recommended)
uv sync --extra dev
uv run sot-guard --help

# ...or with pip
pip install -e ".[dev]"
sot-guard --help
```

New to it? Scaffold a starter rule file and adapt it to your conventions:

```bash
sot-guard init                 # writes rules/starter.yaml
```

Run an audit against NetBox with the bundled example rules:

```bash
export NETBOX_URL=https://netbox.example.com
export NETBOX_TOKEN=your-read-only-token

# rich console report (default)
uv run sot-guard audit --rules ./rules

# machine-readable JSON, written to a file (historisable for trend)
uv run sot-guard audit --rules ./rules --format json --output run.json

# shareable Markdown report
uv run sot-guard audit --rules ./rules --format markdown --output report.md
```

Credentials come from `--url` / `--token` or the `NETBOX_URL` / `NETBOX_TOKEN` environment
variables. **Use a read-only token** — SoT Guard never writes to NetBox.

### What a run looks like

```text
┌──────────── SoT Guard - quality score ────────────┐
│ 33.3 / 100  overall                               │
│ by category  conformite: 33.3   completude: 33.3  │
│ by site      par: 33.3                            │
│ 3 objects | 2 rules | 4 findings | 0.12s | netbox │
└───────────────────────────────────────────────────┘
                          Findings (4)
┏━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━━━━━━┓
┃ Severity ┃ Code                  ┃ Category   ┃ Object    ┃ Rule          ┃
┡━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━━━━━━┩
│ critical │ FORMAT_MISMATCH       │ conformite │ WeirdName │ device-naming │
│ critical │ ATTRIBUTE_INCOHERENCE │ conformite │ lon-sw-99 │ device-naming │
│ major    │ MISSING_TAGS          │ completude │ WeirdName │ required-tags │
│ major    │ MISSING_TAGS          │ completude │ lon-sw-99 │ required-tags │
└──────────┴───────────────────────┴────────────┴───────────┴───────────────┘
```

Every finding carries a **stable code** (`FORMAT_MISMATCH`, `MISSING_FIELD`, `MISSING_TAGS`,
`DUPLICATE_VALUE`, `OUT_OF_RANGE`, `AGGREGATE_OUT_OF_RANGE`, `ATTRIBUTE_INCOHERENCE`,
`REFERENCE_INCOHERENCE`, `CUSTOM`) so trend dashboards, CI and MCP can key on the *kind* of
issue independently of a rule's id.

### Gate your CI on it

```bash
# capture the current state once, and commit it
uv run sot-guard ci --rules ./rules --update-baseline
git add .sot-guard-baseline.json

# then, on every PR: fails if the score regresses or a new critical finding appears
uv run sot-guard ci --rules ./rules --fail-under 80
```

```json
{
  "passed": false,
  "score": 88.6,
  "baseline_score": 90.3,
  "score_delta": -1.7,
  "new_findings": 2,
  "new_critical": ["dm-device-naming|FORMAT_MISMATCH|dcim.device|8"],
  "reasons": ["score regressed: 90.3 -> 88.6 (-1.7)", "1 new critical finding(s)"]
}
```

Exit codes: **0** pass · **1** quality gate failed · **2** configuration error. A ready-made
workflow lives in [`examples/github-actions-sot-guard.yml`](examples/github-actions-sot-guard.yml).

### Watch the trend

Record each run and see the score move over time:

```bash
uv run sot-guard audit --rules ./rules --history ./.sot-guard-history   # after every audit
uv run sot-guard trend --history ./.sot-guard-history
```

```text
┌──────────── SoT Guard - quality trend ────────────┐
│ ▁▅▄█   improving  (+9.7 over 4 runs)               │
│ first 80.6  ->  latest 90.3                        │
│ by category  coherence: +1.3   dette-doc: +100.0   │
└────────────────────────────────────────────────────┘
```

## Rule suite — schema

Rules are declarative YAML, versioned in Git alongside your infrastructure code. Working
examples live in [`rules/`](rules/); here is the shape:

```yaml
# rules/my-suite.yaml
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

Check types: `regex`, `required_field`, `required_tags`, `unique`, `min_max`, `aggregate`,
`attribute_coherence`, `reference_coherence`, `custom` (a pointer to a Python function for
complex rules). [`rules/TEMPLATE.yaml`](rules/TEMPLATE.yaml) documents all nine.

Two of them are the tool's edge over a write-time validator:

- **`aggregate`** counts *related* objects — "every access switch has at least two enabled
  uplinks" — in a **single** bulk query, never one per object.
- **`reference_coherence`** is a *cross-object* check: follow a reference and assert a field
  agrees with the referenced object — "a device must sit in a rack that belongs to its own
  site". Also bulk-resolved in one query.

Any rule can be marked `advisory: true` — a SodaCL-style **warn**: its findings still appear in
the report but never affect the score or fail CI. Perfect for nice-to-haves you want visible
without penalizing.

`attribute_coherence` is the one that earns its keep: it catches a value that matches the
naming pattern perfectly but contradicts the object's real attributes — a device named
`dmi01-rochster-sw01` sitting at site `dm-rochester`. No format check can see that. Because
conventions never match an attribute byte-for-byte, it supports `strip_prefix`, `strip_suffix`,
`map` and `ignore_case` normalization.

### Ask an assistant (MCP)

SoT Guard ships a read-only [MCP](https://modelcontextprotocol.io) server so an assistant can
run audits and reason about the results — without ever writing to NetBox.

```bash
pip install "sot-guard[mcp]"
```

Register it (Claude Code shown; any MCP client works):

```bash
claude mcp add sot-guard sot-guard-mcp \
  -e NETBOX_URL=https://netbox.example.com/ \
  -e NETBOX_TOKEN=your-read-only-token \
  -e SOT_GUARD_RULES=./rules
```

Tools: `run_audit` · `get_quality_score` (overall or per-site) · `get_last_results` (filter by
code/severity) · `get_trend` (score over time) · `explain_finding` (factual, from static
metadata — **no LLM in the loop**). Runs are persisted to `$SOT_GUARD_HISTORY`, so the
assistant can inspect the latest results and the trend across calls.

## Running against enterprise NetBox

SoT Guard is built to point at a real, self-hosted NetBox:

- **Any object type.** Use NetBox's canonical content-types — `dcim.device`, `ipam.ipaddress`,
  `dcim.devicerole`, `virtualization.virtualmachine`, … — they resolve to the right endpoint.
- **Custom fields.** Audit them with dotted paths, e.g. `field: custom_fields.compliance_owner`.
- **Internal PKI / self-signed certs.** Point at your CA bundle, or (labs only) skip verification:
  ```bash
  sot-guard audit --rules ./rules --ca-bundle /etc/ssl/corp-ca.pem     # internal CA
  sot-guard audit --rules ./rules --insecure                           # trusted networks only
  ```
  Both are also read from `SOT_GUARD_CA_BUNDLE` / `SOT_GUARD_INSECURE` (handy for the MCP server).
- **Read-only, defence in depth.** Use a **read-only** API token; NetBox tokens also carry a
  `write_enabled` flag you can set to false. NetBox ≥ 4.6 issues v2 tokens shaped
  `nbt_<key>.<secret>` — pass the whole string. A per-request **timeout** keeps a stalled NetBox
  from hanging a run.
- **Scale.** Every rule is scoped by native NetBox API filters (site, tenant, role, status, …),
  so you audit exactly the objects you mean to; fetches are paginated and threaded.

## Roadmap

| Phase | Scope | Status |
| ----- | ----- | ------ |
| **0** | Repo skeleton, packaging, ruff, pytest, CI, CLI shell | ✅ done |
| **1** | Pydantic models, YAML parser, NetBox connector, 5 checks, scoring, reports | ✅ done |
| **2** | `sot-guard ci` — score-regression / critical-finding gate, GitHub Actions example | ✅ done |
| **3** | Read-only **MCP server** (`run_audit`, `get_last_results`, `explain_finding`, `get_quality_score`) | ✅ done |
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
uv run mypy                  # strict type checking
uv run pytest                # unit tests (integration tests need '-m integration')
```

Engine work is **test-driven**: every check ships with its tests. Unit tests mock the
connector and require no live NetBox; integration tests sit behind the `integration` marker.

## License

[Apache-2.0](LICENSE).
