<!-- Thanks for contributing to SoT Guard! -->

## What & why

<!-- What does this change do, and why? Link any related issue. -->

## Checklist

- [ ] Tests added/updated (TDD — the test came first)
- [ ] `uv run ruff check .` and `uv run ruff format --check .` pass
- [ ] `uv run mypy` passes
- [ ] `uv run pytest` passes
- [ ] Docs updated if behaviour changed (README, `rules/TEMPLATE.yaml`, `CHANGELOG.md`)
- [ ] Still deterministic and read-only (no LLM in the eval path, no writes to the SoT)
