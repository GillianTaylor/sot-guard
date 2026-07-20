# Testing guide — how to exercise SoT Guard

Four levels, from **zero risk** to **your production NetBox**. Each one answers a different
question, and you should be able to do them in order in about an hour.

| Level | What it proves | Needs NetBox? | Risk |
| --- | --- | --- | --- |
| [0 — Unit tests](#level-0--the-test-suite) | The engine is correct | no | none |
| [1 — Narrated demo](#level-1--the-narrated-demo) | It finds real defects, without noise | lab | read-only |
| [2 — Full lab cycle](#level-2--the-full-lab-cycle) | Score, CI gate and trend actually move | lab | writes (lab only) |
| [3 — Your NetBox](#level-3--your-own-netbox) | It works on *your* data | yours | read-only |

---

## Level 0 — the test suite

No NetBox, no credentials, no network. The engine is tested through `InMemoryConnector`.

```bash
uv sync --extra dev
uv run pytest                     # 169 tests, ~3 s
uv run ruff check .               # lint
uv run ruff format --check .      # formatting
uv run mypy                       # strict type checking
```

Useful slices while working on a check:

```bash
uv run pytest tests/test_checks.py -v          # the nine checks
uv run pytest -k attribute_coherence           # one behaviour
uv run pytest --cov=sot_guard --cov-report=term-missing
```

Integration tests are deselected by default and need a live lab:

```bash
export NETBOX_URL=http://localhost:8000
export NETBOX_TOKEN=<read-only token>
uv run pytest -m integration
```

If Level 0 is green, the logic is sound. Everything after this is about **your data and your
rules**, not about the code.

---

## Level 1 — the narrated demo

Read-only, against a NetBox loaded with the official
[`netbox-community/netbox-demo-data`](https://github.com/netbox-community/netbox-demo-data).

```bash
uv run python scripts/demo.py --url http://localhost:8000 --token "$NETBOX_TOKEN"
```

Three acts, each answering a question an experienced engineer is actually asking:

**Act 1 — "Will it find something I would have missed?"**
It reports `dmi01-rochster-sw01`, a device at site `dm-rochester`. The hostname matches the
naming convention *perfectly* — every segment is well-formed. Only comparing the name against
the device's **real site** catches it. That is a genuine defect in published data, not a
staged one.

**Act 2 — "Will it cry wolf?"** — the question that decides adoption.
The same rule, twice: naive equality flags **39** devices (1 real, 38 false positives);
with `strip_prefix: "dm-"` normalization it flags **1** (1 real). This is the act that
convinces people.

**Act 3 — "Can I trust it, and can I afford it?"**
Three consecutive runs, identical score/findings/digest (deterministic — no LLM). ~1000 devices
in about 2 s. Then a live `POST` with the same token, which NetBox refuses with **HTTP 403** —
read-only proven, not promised.

---

## Level 2 — the full lab cycle

This is where you watch the score actually move. It requires a **write-enabled** token because
`inject_drift.py` mutates data — **never point it at production.**

### Stand up the lab

```bash
git clone https://github.com/netbox-community/netbox-docker
cd netbox-docker
docker compose up -d
# load netbox-community/netbox-demo-data, then create an API token in the UI
```

NetBox ≥ 4.6 issues **v2 tokens** shaped `nbt_<key>.<plaintext>` — pass the whole string.

### The cycle

```bash
export NETBOX_URL=http://localhost:8000
export NETBOX_TOKEN=<write-enabled lab token>

# 1. make the dataset conform, and capture that as the baseline
uv run python scripts/inject_drift.py seed
uv run sot-guard audit --rules ./rules/netbox-demo-convention.yaml --history ./.hist
uv run sot-guard ci --rules ./rules/netbox-demo-convention.yaml --update-baseline

# 2. introduce known, reproducible defects
uv run python scripts/inject_drift.py inject --seed 42

# 3. the audit must now find exactly those defects
uv run sot-guard audit --rules ./rules/netbox-demo-convention.yaml --history ./.hist

# 4. the CI gate must now fail, with reasons
uv run sot-guard ci --rules ./rules/netbox-demo-convention.yaml ; echo "exit=$?"

# 5. undo everything, exactly
uv run python scripts/inject_drift.py revert

# 6. and the trend tells the story
uv run sot-guard audit --rules ./rules/netbox-demo-convention.yaml --history ./.hist
uv run sot-guard trend --history ./.hist
```

What you should see: the score climbs on `seed`, drops on `inject`, and returns on `revert` —
and `sot-guard ci` exits **1** at step 4 with a JSON verdict naming the new critical finding.
`inject` uses a seeded RNG, so the same `--seed` produces the same drift on every replay, and
every mutation is recorded in `scripts/.drift-state.json` so `revert` is exact.

Drift injected: `FORMAT_MISMATCH` (a name broken outright), `ATTRIBUTE_INCOHERENCE` (valid
format, wrong city), `MISSING_FIELD` (a serial cleared), `DUPLICATE_VALUE` (a cloned IP).

### Test the MCP server too

```bash
claude mcp add sot-guard sot-guard-mcp \
  -e NETBOX_URL=http://localhost:8000 \
  -e NETBOX_TOKEN=<read-only token> \
  -e SOT_GUARD_RULES=./rules \
  -e SOT_GUARD_HISTORY=./.hist
```

Then ask the assistant: *"run an audit, show me the score, and explain the biggest problem."*
It should call `run_audit` → `get_last_results` → `explain_finding` and never attempt a write.

---

## Level 3 — your own NetBox

Read-only, but this is real data. Do it in this order or you will hate the result.

### 1. Get a read-only token

Create an API token in NetBox with **`write_enabled` unchecked**. Defence in depth: SoT Guard
has no write path, and the token cannot write even if something else tried.

```bash
export NETBOX_URL=https://netbox.example.com
export NETBOX_TOKEN=<read-only token>
```

### 2. Start with **one** rule — not the template

> **The template will flag almost everything.** `rules/TEMPLATE.yaml` encodes an *example*
> convention, not yours. Running it as-is against a real instance produces a wall of findings
> and teaches you nothing.

```bash
uv run sot-guard init            # writes rules/starter.yaml
```

Edit it down to a single rule expressing one convention you are confident about, on a small
scope:

```yaml
suite: pilot
scope:
  connector: netbox
  object_type: dcim.device
  filter: { status: active, site: your-pilot-site }
rules:
  - id: device-naming
    severity: major
    category: conformite
    check: regex
    field: name
    params: { pattern: "^..." }     # your convention
```

```bash
uv run sot-guard audit --rules ./rules/pilot.yaml
```

### 3. Read every finding, and decide

For each one, exactly one of three things is true:

- **A real defect** → good, that is the point.
- **A legitimate exception** → scope it out (`role__n: patch-panel`), don't tolerate the noise.
- **A wrong rule** → fix the rule. Usually it needs normalization (`strip_prefix`,
  `ignore_case`, `map`) because your convention doesn't match an attribute byte-for-byte.

Iterate until the report is **all signal**. A noisy report gets ignored, and an ignored tool
catches nothing.

### 4. Widen, then gate

Add rules one at a time, widen the scope, and only then commit a baseline and wire it into CI:

```bash
uv run sot-guard ci --rules ./rules --update-baseline
git add .sot-guard-baseline.json && git commit -m "chore: sot-guard baseline"
```

New rules that would fail broadly can ship as `advisory: true` — reported, never scored, never
blocking — and be promoted once the backlog is cleared.

### 5. Watch it move

```bash
uv run sot-guard audit --rules ./rules --history ./.sot-guard-history
uv run sot-guard trend --history ./.sot-guard-history
```

---

## Checklist before you call it tested

- [ ] `uv run pytest` green, plus `ruff` and `mypy`
- [ ] `scripts/demo.py` finds the `dmi01-rochster-sw01` defect
- [ ] The score drops on `inject` and returns on `revert`
- [ ] `sot-guard ci` exits **1** on injected drift and **0** when clean
- [ ] `sot-guard trend` shows the movement across runs
- [ ] A write attempt with your audit token returns **HTTP 403**
- [ ] On your own NetBox, every finding is signal — no known false positives left
