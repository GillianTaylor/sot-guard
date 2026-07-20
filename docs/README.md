# SoT Guard — documentation

Everything needed to understand, deploy, test and operate SoT Guard.

| Document | Read it when you want to… |
| --- | --- |
| [**Concepts**](concepts.md) | Understand what the tool actually does, and why the SoT-data gap exists at all. |
| [**Architecture**](architecture.md) | See the internals end to end: models, connectors, engine, scoring, adapters. |
| [**Checks reference**](checks.md) | Write rules. All nine check types, their parameters and their failure modes. |
| [**Testing guide**](testing.md) | Verify the tool — from zero-risk unit tests up to your production NetBox. |
| [**Demo & presentation**](demo.md) | Show it to network engineers and have it survive their scrutiny. |
| [**Operations**](operations.md) | Run it for real: tokens, TLS, CI, scale, MCP, troubleshooting. |

Short version of the whole thing:

```bash
uv sync --extra dev
uv run pytest                                   # 169 tests, no NetBox required
uv run sot-guard init                           # scaffold rules/starter.yaml
uv run sot-guard audit --rules ./rules --url $NETBOX_URL --token $NETBOX_TOKEN
```

The project's non-negotiables — deterministic core, strictly read-only, one core with thin
adapters, abstract connectors, declarative rules, historisable results — are set out in
[Concepts](concepts.md) and [Architecture](architecture.md), and hold across every document
here.
