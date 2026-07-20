# Demonstrating SoT Guard to network engineers

Expert network engineers have seen a lot of tools promise to clean up their SoT. They are not
hostile — they are *calibrated*. A demo survives them only if it answers the questions they are
actually asking, in the order they ask them.

## The three questions

1. **"Will it find something I would have missed?"** — anything less is a linter.
2. **"Will it cry wolf?"** — this is the one that decides adoption. Every tool they abandoned
   was abandoned for false positives.
3. **"Can I trust it, and can I afford it?"** — deterministic? fast? can it break anything?

`scripts/demo.py` is built as exactly those three acts, and every number in it is measured
live in front of the room.

```bash
uv run python scripts/demo.py --url http://localhost:8000 --token "$NETBOX_TOKEN"
```

## Act 1 — the needle

Against the official `netbox-community/netbox-demo-data`, one finding comes back:

```
dmi01-rochster-sw01
name segment 'rochster' does not match site.slug 'dm-rochester' (normalized: 'rochester')
http://localhost:8000/dcim/devices/.../
```

Let the room look at the hostname before you say anything. It matches the naming convention
**perfectly**: right prefix, right separator, right role suffix, right index. A regex passes
it. A write-time validator passes it. Realistically, no human reviewing 72 devices catches it.

Only comparing the name against the device's **real site** does — and that is a genuine defect
in a published dataset that thousands of people have loaded, not a staged one.

This is the moment where the tool stops being "another linter".

## Act 2 — the noise

Same intent, two implementations of the same rule:

| Rule | Findings | Of which real | Verdict |
| --- | --- | --- | --- |
| naive equality (`name` segment == `site.slug`) | 39 | 1 | unusable — drowns the signal |
| with normalization (`strip_prefix: "dm-"`) | 1 | 1 | signal only |

Then explain why: a site slug is `dm-rochester`, the hostname segment is `rochester`. **No real
convention matches an attribute byte-for-byte** — there is always a prefix, a case, an
abbreviation. Without normalization, every *correct* device is a false positive.

That is why `attribute_coherence` ships with `strip_prefix`, `strip_suffix`, `map` and
`ignore_case`. It is not a convenience feature; it is the difference between a tool that gets
adopted and a tool that gets muted in week two.

Say the second lesson out loud here too, because they will recognise it: **never scope a rule
on the field it audits.** Filtering on `name__isw` means a device renamed off-convention
silently leaves the scope — the offenders escape the audit. Scope on structure
(`site_group`, `role`).

## Act 3 — the proof

Three claims, each demonstrated rather than asserted:

- **Deterministic.** Three consecutive runs: identical score, identical findings, identical
  `rules_digest`. No LLM in the evaluation path — which is why the number is safe to gate a
  pipeline on.
- **Fast.** ~1000 devices in roughly 2 seconds. Scopes are native NetBox API filters; fetches
  are paginated; related objects are bulk-queried, never one request per object.
- **Read-only.** A live `POST` with the same token, in front of them, returning **HTTP 403**.
  Not a promise in a README — a status code on screen.

## After the demo: what they'll ask

**"How do I get from here to my instance?"** → [testing.md, Level 3](testing.md#level-3--your-own-netbox).
One rule, one site, read every finding, iterate until it is all signal. Do *not* run
`TEMPLATE.yaml` against production and show them the wall of findings; you will undo Act 2.

**"How is this different from NetBox Labs Validation?"** → It is the open-source, self-hosted,
deterministic equivalent that runs on **NetBox Community Edition**. Their product is
Cloud/Enterprise and proprietary; theirs has 42 built-in checks and a dashboard, ours has nine
composable check types, YAML rules you version in Git, a CI gate and an MCP server. Be honest
about the gap — engineers trust a straight comparison far more than a claim of superiority.

**"What about Nautobot?"** → Nautobot's data-validation-engine has 4 rule types and is
UI-driven. The connector abstraction here exists precisely so Nautobot and Infrahub can be
added without touching the engine — but NetBox comes first and gets solid first.

**"Does it fix anything?"** → No, by design. Writes stay with NetBox custom validators. SoT
Guard tells you what is wrong, where, and gives you a direct link — the fix is a human decision
or your own automation.

## Adding a fourth act

If the audience is a platform team rather than individual engineers, follow with the CI story
live: `sot-guard ci --update-baseline`, then `scripts/inject_drift.py inject --seed 42`, then
`sot-guard ci` failing with exit 1 and a JSON verdict naming the new critical finding. That is
the "dbt test of the network" pitch, and it lands better shown than described.

Full cycle in [testing.md, Level 2](testing.md#level-2--the-full-lab-cycle).
