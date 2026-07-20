# Architecture

SoT Guard is a **pure Python library** with thin adapters. The CLI, the CI gate and the MCP
server all call the same `run_audit()`; none of them contains logic of its own. That is the
principle that keeps the three interfaces honest — anything they can do, the library can do.

## Module map

```
src/sot_guard/
├── core/
│   ├── models.py      pydantic contract: Rule, Suite, Finding, RunResult…
│   ├── engine.py      run_audit() — the orchestrator
│   ├── scoring.py     severity-weighted pass-rate
│   ├── baseline.py    CI comparison (regression + new criticals)
│   ├── history.py     run persistence
│   └── trend.py       score movement across runs
├── connectors/
│   ├── base.py        Connector protocol, SotObject, ConnectorError
│   ├── netbox.py      pynetbox implementation
│   └── memory.py      InMemoryConnector (tests, demos)
├── rules/
│   ├── checks.py      the nine checks + registry + CheckContext
│   └── loader.py      YAML → validated Suite objects
├── reporting/render.py  rich table, Markdown, JSON
├── cli/main.py          typer commands
└── mcp/                 FastMCP server + factual explanations
```

## Layering

```mermaid
flowchart TD
    subgraph adapters["Adapters — thin, no logic"]
        CLI["cli/main.py<br/>audit · ci · trend · init · mcp"]
        MCPS["mcp/server.py<br/>5 read-only tools"]
    end
    subgraph core["Core — pure library"]
        ENG["core/engine.py<br/>run_audit()"]
        CHK["rules/checks.py<br/>9 checks + registry"]
        SCO["core/scoring.py"]
        MOD["core/models.py<br/>the contract"]
        HIS["core/history.py · trend.py · baseline.py"]
        REP["reporting/render.py"]
    end
    subgraph conn["Connectors — pluggable"]
        BASE["connectors/base.py<br/>Connector protocol"]
        NB["netbox.py"]
        MEM["memory.py"]
    end
    CLI --> ENG
    MCPS --> ENG
    ENG --> CHK --> MOD
    ENG --> SCO --> MOD
    ENG --> BASE
    BASE -.implemented by.-> NB
    BASE -.implemented by.-> MEM
    ENG --> HIS
    CLI --> REP
```

## An audit, end to end

```mermaid
sequenceDiagram
    participant U as CLI / MCP
    participant L as rules/loader.py
    participant E as core/engine.py
    participant C as connectors/netbox.py
    participant K as rules/checks.py
    participant S as core/scoring.py

    U->>L: load_suites("./rules")
    L-->>U: [Suite] (pydantic-validated, extra="forbid")
    U->>E: run_audit(suites, connector)
    loop for each suite
        E->>C: fetch(object_type, filter)
        C-->>E: [SotObject]  (one paginated call per scope)
        loop for each rule
            E->>K: run_rule(rule, objects, CheckContext)
            Note over K,C: aggregate / reference_coherence<br/>issue ONE bulk query, never N+1
            K-->>E: [Finding]
        end
    end
    E->>S: compute_scores(evaluations, findings, weights)
    S-->>E: Scores(overall, by_category, by_site)
    E-->>U: RunResult(metadata, scores, findings)
```

Two properties are enforced here and must not regress:

- **One fetch per scope.** Objects are fetched once and reused by every rule in the suite.
- **No per-object queries.** `aggregate` and `reference_coherence` bulk-fetch related objects
  keyed on the in-scope ids. A per-object query would mean 1000 HTTP requests on a
  1000-device audit — that is the single easiest way to make this tool unusable.

## The contract — `core/models.py`

Everything crossing a boundary is a pydantic v2 model with `extra="forbid"`, so a typo in a
YAML rule is a load-time error with a line of context, never a silently ignored key.

```mermaid
classDiagram
    class Suite {
        +str suite
        +Scope scope
        +list~Rule~ rules
    }
    class Scope {
        +str connector
        +str object_type
        +dict filter
    }
    class Rule {
        +str id
        +Severity severity
        +Category category
        +CheckType check
        +str field
        +dict params
        +bool advisory
    }
    class Finding {
        +str rule_id
        +str code
        +Severity severity
        +Category category
        +str object_repr
        +str message
        +str url
        +bool advisory
    }
    class RunResult {
        +RunMetadata metadata
        +Scores scores
        +list~Finding~ findings
    }
    Suite "1" --> "1" Scope
    Suite "1" --> "*" Rule
    RunResult "1" --> "*" Finding
```

`Rule` validates its own `params` per check type, so `check: min_max` without a `min` or a
`max` fails at load time rather than producing zero findings at run time.

### Finding codes

Every finding carries a **stable machine code**, independent of the rule id you chose:

`FORMAT_MISMATCH` · `MISSING_FIELD` · `MISSING_TAGS` · `DUPLICATE_VALUE` · `OUT_OF_RANGE` ·
`AGGREGATE_OUT_OF_RANGE` · `ATTRIBUTE_INCOHERENCE` · `REFERENCE_INCOHERENCE` · `CUSTOM`

This is what lets a dashboard, a CI gate or an assistant key on the *kind* of problem while
teams rename their rules freely. It is output metadata — it does not appear in the rule schema.

## Connectors

The engine only knows the protocol, never NetBox:

```python
class Connector(Protocol):
    name: str
    def fetch(self, object_type: str, filter: Mapping[str, Any] | None = None) -> Iterable[SotObject]: ...
    def url_for(self, obj: SotObject) -> str | None: ...
```

`SotObject` is a thin wrapper over the raw record dict with dotted-path access
(`obj.get("site.slug")`, `obj.get("custom_fields.owner")`).

The NetBox implementation carries the hard-won details:

- **`dict(record)`, never `record.serialize()`.** `serialize()` flattens nested objects to
  ids; `dict()` preserves them, which is what makes `site.slug` and `custom_fields.*` audit-able.
- **A curated `_ENDPOINT_MAP`.** Naive pluralisation gets canonical content-types wrong —
  `ipam.ipaddress`, `dcim.devicerole`, `dcim.devicetype`, `ipam.vlangroup`,
  `virtualization.virtualmachine` all fail without it. 22 content-types are verified against a
  live NetBox.
- **A backend-agnostic `ConnectorError`.** pynetbox `RequestError` and `requests` network
  failures are wrapped, so a bad token gives the user one clean line and exit 1 — not a
  fifteen-line traceback, and not a NetBox-shaped exception leaking into the engine.
- **TLS and timeouts.** `verify_ssl` accepts `True | False | "/path/to/ca.pem"`; a per-request
  timeout stops a stalled NetBox from hanging a pipeline.

Adding Nautobot or Infrahub means writing one more class here. The engine does not change.

## Checks

A check is a function; the registry maps a `CheckType` to it:

```python
CheckFn = Callable[[Sequence[SotObject], Rule, CheckContext], list[Finding]]
```

`CheckContext` carries the suite name and an optional connector. It exists so that checks
needing related data (`aggregate`, `reference_coherence`) can query without every other check
growing a parameter — and so the next such need does not break the signature again.

See the [checks reference](checks.md) for all nine.

## Scoring, baseline, history, trend

```mermaid
flowchart LR
    R["RunResult"] --> J["JSON"]
    J --> H["history/<br/><i>one file per run</i>"]
    J --> B[".sot-guard-baseline.json<br/><i>committed to Git</i>"]
    H --> T["compute_trend()<br/>direction · delta · sparkline"]
    B --> CMP["compare()<br/>regression? new critical?"]
    CMP --> X["exit 0 · 1 · 2"]
```

- **`baseline.py`** stores the score plus a set of finding keys
  (`rule|code|object_type|object_id`). CI fails on a score regression *or* on a **new**
  critical finding — a critical that was already there does not block work in progress, but a
  freshly introduced one does.
- **`history.py`** writes one JSON file per run, so trend is just reading a directory.
- **`trend.py`** computes direction, first/latest, per-category change and points. The
  sparkline falls back to ASCII (`.:-=+*#@`) when the console encoding cannot take the Unicode
  blocks — Windows `cp1252` crashed on this once.

## Reporting

Three renderers over the same `RunResult`: `rich` table, Markdown, JSON.

One subtlety worth keeping: **data cells are wrapped in `rich.text.Text`**. Findings quote
real values, and a regex like `[a-z]` in a message is parsed by rich as a style tag and
corrupts the output. There is a regression test for it.

## Adapters

**CLI** (`typer` + `rich`) — `init`, `audit`, `ci`, `trend`, `mcp`. Exit codes: `0` pass,
`1` quality gate failed / SoT unreachable, `2` configuration error.

**MCP** (`FastMCP`, stdio) — five read-only tools: `run_audit`, `get_quality_score`,
`get_last_results`, `get_trend`, `explain_finding`. Two design notes:

- `get_last_results` is **shape-first**: it always returns the complete `by_code` and
  `by_severity` distribution, then a bounded sample plus a hint on how to drill down.
  Returning a raw truncated slice of a large run is expensive *and* uninformative — measured
  3.3× cheaper this way (2,873 → 874 tokens) and strictly more useful.
- `explain_finding` is **factual**: it reads static metadata from `mcp/explain.py`. No LLM in
  the loop, consistent with the core principle.

## Testing architecture

169 unit tests, no NetBox required — the engine is exercised through `InMemoryConnector`.
Integration tests sit behind the pytest `integration` marker, deselected by default. Engine
work is test-driven: each check got its tests before its implementation.

See the [testing guide](testing.md) for how to exercise the whole thing yourself.
