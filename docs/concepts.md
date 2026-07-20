# Concepts — what SoT Guard is for

## The gap

A network Source of Truth is only useful if the data in it is true. Three families of tooling
already exist, and none of them covers the middle:

```mermaid
flowchart LR
    A["<b>Write-time validators</b><br/>NetBox custom validators<br/><i>one object, at save time</i>"]
    B["<b>SoT data quality</b><br/>the whole dataset, on demand<br/><i>this is the gap</i>"]
    C["<b>Config compliance</b><br/>validity, golden config<br/><i>device configs, not SoT data</i>"]
    A --- B --- C
    style B fill:#0b7285,color:#fff,stroke:#0b7285
```

A write-time validator sees **one object at the moment it is saved**. It cannot tell you that
two devices share an IP, that 40 % of your racks have no owner tag, or that the data imported
three years ago never met today's convention. A config-compliance engine looks at the
**device**, not at the SoT — it is downstream of the problem.

SoT Guard audits the dataset itself: **batch, read-only, deterministic, scored, historised.**

## What it actually does, concretely

1. You declare your conventions as YAML rules, versioned in Git next to your infra code.
2. SoT Guard reads NetBox (read-only), fetches each scope once, and evaluates every rule.
3. It emits **findings** — one per object that violates a rule, each with a stable machine
   code and a direct URL to the object in NetBox.
4. It computes a **score** out of 100, weighted by severity, broken down by category and by
   site.
5. The result is structured JSON, so it can be stored, trended, diffed and gated on in CI.

```mermaid
flowchart LR
    Y["rules/*.yaml<br/><i>your conventions</i>"] --> E
    N[("NetBox<br/><i>read-only</i>")] --> E["SoT Guard engine<br/><i>deterministic</i>"]
    E --> F["Findings<br/>code · severity · URL"]
    E --> S["Score /100<br/>by category · by site"]
    F --> R["rich table<br/>Markdown<br/>JSON"]
    S --> R
    R --> CLI["CLI"]
    R --> CI["CI gate"]
    R --> MCP["MCP server"]
```

## The four categories

Every rule declares one. They are the product's vocabulary — the axes a manager reads.

| Category | Question it answers | Typical rule |
| --- | --- | --- |
| `conformite` | Does the data follow the agreed format? | hostnames match `<site>-<role>-<nn>` |
| `coherence` | Do the fields agree with each other? | the site in the name is the device's real site |
| `completude` | Is the required data there at all? | every device carries `owner` and `environment` tags |
| `dette-doc` | Is the documentation debt shrinking? | serial numbers are filled in |

## The score

A weighted pass-rate. Each rule × object pair is one evaluation; a failing evaluation costs
its severity weight:

```
score = 100 × (1 − failed_weight / total_weight)
```

| Severity | Weight |
| --- | --- |
| `critical` | 10 |
| `major` | 5 |
| `minor` | 2 |
| `info` | 1 |

Two consequences worth internalising:

- **The score is relative to your rules.** A digest of the rule set (`rules_digest`) is stamped
  on every run, so you can tell a genuine regression from "we added three rules".
- **Advisory rules (`advisory: true`) are excluded from the denominator entirely.** They are
  reported and never scored — a SodaCL-style *warn*. Use them for nice-to-haves you want
  visible without penalising the team.

## Determinism, and why it is a feature

There is **no LLM in the evaluation path**. The same rules against the same data produce the
same score, the same findings and the same digest, every time. That is what makes the number
safe to gate a pipeline on, and safe to put in front of management. An LLM *explanation* layer
may exist one day — outside the core, never inside it.

## Read-only, and why it is a feature

SoT Guard has no write path. Not a disabled one — none. Enforcement at write time belongs to
NetBox custom validators; auditing belongs here. Practically: hand it a **read-only token**,
and the tool proves the point itself (`scripts/demo.py` attempts a write live and shows the
HTTP 403).

## Where it sits in a workflow

```mermaid
flowchart TD
    D["Engineer edits NetBox"] --> V["NetBox custom validator<br/><i>blocks bad writes, one object</i>"]
    V --> SOT[("Source of Truth")]
    SOT --> G["SoT Guard<br/><i>batch audit of the whole dataset</i>"]
    G --> P["PR gate — sot-guard ci"]
    G --> T["Trend — sot-guard trend"]
    G --> A["Assistant — MCP"]
    P --> D
```

Next: [Architecture](architecture.md) for how it is built, or [Checks](checks.md) to start
writing rules.
