# Contributing to SoT Guard

Thanks for your interest! SoT Guard is a deterministic, read-only data-quality engine for
network Sources of Truth. This guide gets you productive quickly.

## Setup

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/GillianTaylor/sot-guard
cd sot-guard
uv sync --extra dev --extra mcp
uv run sot-guard --help
```

## The quality gates (all must pass)

CI runs these on Python 3.11, 3.12 and 3.13. Run them locally before pushing:

```bash
uv run ruff check .            # lint
uv run ruff format --check .   # formatting
uv run mypy                    # strict type checking
uv run pytest                  # unit tests
uv run pytest -m integration   # integration tests (needs a live NetBox; see below)
```

## Ways of working

- **Test-driven.** Every check and every behaviour gets its test first. Unit tests mock the
  connector (`InMemoryConnector`) and need no NetBox; integration tests sit behind the
  `integration` marker and are deselected by default.
- **Small conventional commits** — `feat:`, `fix:`, `test:`, `docs:`, `chore:`, `ci:`.
- **Deterministic core, read-only always.** No LLM in the evaluation path; the engine never
  writes to the Source of Truth. New connectors implement the `Connector` interface and raise
  `ConnectorError` rather than leaking backend exceptions.
- **Document as you go** — update the README and `rules/TEMPLATE.yaml` when behaviour changes.

## Architecture in one breath

A pure Python core (`src/sot_guard/core`, `rules`, `connectors`, `reporting`) with thin
adapters on top: `cli`, the CI gate, and the `mcp` server. Checks are registered functions
taking `(objects, rule, ctx)`; the engine fetches each scope's objects once and runs every
rule. See [`docs/architecture.md`](docs/architecture.md) for the full picture.

## Adding a check

1. Add a `CheckType` value and, if it produces a new kind of finding, a `FindingCode`
   (`src/sot_guard/core/models.py`), plus any required-params validation.
2. Register the check in `src/sot_guard/rules/checks.py` with `@register(CheckType.X)`.
3. Add an explanation to `src/sot_guard/mcp/explain.py` (a test enforces completeness).
4. Write its tests first, document it in `rules/TEMPLATE.yaml`, and run the gates.

## A local NetBox for integration testing

Use [`netbox-docker`](https://github.com/netbox-community/netbox-docker) with the official
demo data, and a **read-only** API token. NetBox ≥ 4.6 issues v2 tokens shaped
`nbt_<key>.<secret>` — pass the whole string. Then:

```bash
NETBOX_URL=http://localhost:8000 NETBOX_TOKEN=... uv run pytest -m integration
```
