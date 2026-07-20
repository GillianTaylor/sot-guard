# Operations — running SoT Guard for real

## Install

```bash
git clone https://github.com/GillianTaylor/sot-guard && cd sot-guard
uv sync --extra dev          # or: pip install -e ".[dev]"
uv run sot-guard --help
```

Python 3.11+. The MCP server needs the extra: `pip install "sot-guard[mcp]"`.

## Credentials

| Setting | CLI flag | Environment |
| --- | --- | --- |
| NetBox URL | `--url` | `NETBOX_URL` |
| API token | `--token` | `NETBOX_TOKEN` |
| CA bundle | `--ca-bundle` | `SOT_GUARD_CA_BUNDLE` |
| Skip TLS verification | `--insecure` | `SOT_GUARD_INSECURE` |
| Rules path (MCP) | — | `SOT_GUARD_RULES` |
| History path (MCP) | — | `SOT_GUARD_HISTORY` |

**Use a read-only token.** SoT Guard has no write path, and NetBox tokens carry a native
`write_enabled` flag — leave it unchecked. NetBox ≥ 4.6 issues hashed **v2 tokens** shaped
`nbt_<key>.<plaintext>`; pass the entire string, it is the credential.

## Internal PKI

```bash
sot-guard audit --rules ./rules --ca-bundle /etc/ssl/corp-ca.pem   # internal CA
sot-guard audit --rules ./rules --insecure                          # trusted networks only
```

`--insecure` prints a warning to stderr every time, deliberately. A per-request timeout stops a
stalled NetBox from hanging a pipeline indefinitely.

## Object types and custom fields

Use NetBox's **canonical content-types**: `dcim.device`, `dcim.devicerole`, `dcim.devicetype`,
`ipam.ipaddress`, `ipam.prefix`, `ipam.vlan`, `ipam.vlangroup`, `virtualization.virtualmachine`,
`tenancy.tenant`, … A curated endpoint map resolves the ones naive pluralisation gets wrong;
22 types are verified against a live NetBox.

Custom fields are auditable with dotted paths:

```yaml
check: required_field
field: custom_fields.compliance_owner
```

The same works for nested data anywhere: `site.slug`, `device.id`, `tenant.name`.

## The CI gate

```bash
# once, committed to Git
sot-guard ci --rules ./rules --update-baseline
git add .sot-guard-baseline.json

# on every PR
sot-guard ci --rules ./rules --fail-under 80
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

Exit codes: **0** pass · **1** quality gate failed (or the SoT is unreachable) · **2**
configuration error (bad rules, bad baseline).

The gate fails on a score regression *or* a **new** critical finding. A pre-existing critical
does not block work in progress; a freshly introduced one does. That distinction is what makes
the gate adoptable on a dirty instance.

A ready-made workflow lives in
[`examples/github-actions-sot-guard.yml`](../examples/github-actions-sot-guard.yml). Store the
token as a repository secret; never in the rules.

### Rolling the baseline

When you deliberately change the rule set, the score is no longer comparable — the run's
`rules_digest` changes. Re-capture the baseline in the same commit as the rule change, so the
diff shows both together.

## Trend

```bash
sot-guard audit --rules ./rules --history ./.sot-guard-history   # after every run
sot-guard trend --history ./.sot-guard-history --last 20
sot-guard trend --history ./.sot-guard-history --format json     # for a dashboard
```

One JSON file per run. Point `--history` at a shared volume if you want the trend to span CI
runs rather than a single machine.

## MCP server

```bash
claude mcp add sot-guard sot-guard-mcp \
  -e NETBOX_URL=https://netbox.example.com/ \
  -e NETBOX_TOKEN=<read-only token> \
  -e SOT_GUARD_RULES=./rules \
  -e SOT_GUARD_HISTORY=./.sot-guard-history
```

Five read-only tools: `run_audit`, `get_quality_score`, `get_last_results`, `get_trend`,
`explain_finding`. It serves over stdio and runs the same deterministic engine as the CLI.

`explain_finding` answers from static metadata — factual, no LLM. `get_last_results` returns
the complete distribution first, then a bounded sample: call it once with no arguments to see
the shape, then filter on `code=` or `severity=` to drill down.

## Scale

- **Scope hard.** Every rule is filtered by native NetBox API filters (site, tenant, role,
  status, site_group). Audit the objects you mean to; a suite scoped to a site group runs in
  seconds where an unscoped one crawls the whole DCIM.
- **One fetch per scope, one bulk query per relation.** `aggregate` and `reference_coherence`
  never issue a request per object. If you write a `custom` check, hold to the same rule.
- **Measured:** ~1000 devices in about 2 s against a local NetBox.
- **Split large estates into several suites** and run them in parallel jobs; each emits its own
  JSON.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `Cannot read from the Source of Truth: ... 403` | Token invalid or lacking read permission | Check the token; v2 tokens need the full `nbt_<key>.<plaintext>` string |
| `Failed to load rules: ... extra fields not permitted` | Typo in a YAML key | Models use `extra="forbid"` — the message names the key |
| Every device is flagged by a coherence rule | Missing normalization | Add `strip_prefix` / `ignore_case` / `map` — see [checks.md](checks.md#7-attribute_coherence--an-encoded-segment-agrees-with-a-real-attribute) |
| A known-bad device isn't flagged | The scope filters on the audited field | Scope on structure (`site_group`, `role`), never on `name` |
| Score jumped without a data change | The rule set changed | Compare `rules_digest`; re-baseline |
| Audit is slow | Scope too broad, or an N+1 in a `custom` check | Tighten the filter; bulk-fetch related objects |
| `SSLError` against internal NetBox | Private CA | `--ca-bundle /path/ca.pem` |
| Garbled report on Windows | Console encoding | Handled — the sparkline falls back to ASCII; report anything else as a bug |

## Security

- Read-only by construction; there is no write path in `src/sot_guard`.
- `scripts/inject_drift.py` is the **only** thing in the repo that writes to NetBox. It is
  deliberately outside the package and is lab tooling. Never point it at production.
- Tokens come from the environment or flags — never commit them. See [SECURITY.md](../SECURITY.md).
