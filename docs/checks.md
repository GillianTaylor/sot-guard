# Checks reference

Nine check types. [`rules/TEMPLATE.yaml`](../rules/TEMPLATE.yaml) is the runnable version of
this page; [`rules/netbox-demo-convention.yaml`](../rules/netbox-demo-convention.yaml) is a
suite validated against real demo data.

## Rule anatomy

```yaml
suite: naming-standards           # suite name, appears on every finding
scope:
  connector: netbox
  object_type: dcim.device        # NetBox canonical content-type
  filter: { status: active }      # native NetBox API filters
rules:
  - id: device-naming-convention  # yours; findings also carry a stable machine code
    description: "..."
    severity: critical            # critical | major | minor | info   (weights 10/5/2/1)
    category: conformite          # conformite | coherence | completude | dette-doc
    check: regex
    advisory: false               # true = reported, never scored, never fails CI
    field: name
    params: { ... }
```

## Two rules of thumb, learned against real data

**1. Never scope on the field you audit.** Filtering devices on `name__isw: par-` means a
device renamed off-convention silently leaves the scope — the exact offenders you want to
catch escape the audit. Scope on **structural** attributes: `site_group`, `role`, `tenant`,
`status`.

**2. Scope out legitimate exceptions instead of drowning the report.** If patch panels are
intentionally unnamed at your shop, exclude that role (`role__n: patch-panel`). A report
nobody reads catches nothing.

## The nine checks

### 1. `regex` — the value matches a pattern

```yaml
check: regex
field: name
params:
  pattern: "^(?P<site>[a-z]{3})-(?P<role>[a-z]{2,4})-(?P<index>\\d{2})$"
  derive_from_attributes: true     # optional
```

Code: `FORMAT_MISMATCH`. With `derive_from_attributes: true`, named groups are additionally
compared to the object's real attributes — a cheap way to get format *and* coherence from one
rule.

### 2. `required_field` — present and non-empty

```yaml
check: required_field
field: serial                      # dotted paths work: custom_fields.compliance_owner
```

Code: `MISSING_FIELD`. The workhorse of the `dette-doc` category. Frequently `advisory: true`
at first, then promoted once the backlog is cleared.

### 3. `required_tags` — carries every listed tag

```yaml
check: required_tags
params: { tags: [owner, environment] }
```

Code: `MISSING_TAGS`.

### 4. `unique` — no two in-scope objects share the value

```yaml
check: unique
field: asset_tag
```

Code: `DUPLICATE_VALUE`. Every object sharing a duplicated value is reported, not just the
second one — you need to see the whole collision to resolve it.

### 5. `min_max` — a numeric field sits in a range

```yaml
check: min_max
field: position
params: { min: 1, max: 48 }        # either bound is optional
```

Code: `OUT_OF_RANGE`.

### 6. `aggregate` — count *related* objects per object

```yaml
check: aggregate
params:
  related: dcim.interface          # related object type to count
  related_key: device_id           # API filter used to bulk-fetch by parent id
  group_by: device.id              # dotted path in the RELATED object back to the parent
  filter: { enabled: true }        # optional extra filters on the related objects
  min: 2
```

Code: `AGGREGATE_OUT_OF_RANGE`. This is the *redundancy* family — "every access switch has at
least two enabled uplinks", "every rack holds at least one device".

> Related objects are fetched in **one bulk query** keyed on the in-scope ids. Never introduce
> a per-object query here: that is an N+1, and 1000 devices become 1000 HTTP requests.

### 7. `attribute_coherence` — an encoded segment agrees with a real attribute

The differentiating check. It catches a value that matches the naming convention *perfectly*
but contradicts the object's actual data:

```yaml
check: attribute_coherence
field: name
params:
  pattern: "^dmi01-(?P<city>[a-z]+)-"
  expect:
    city:
      attribute: site.slug
      strip_prefix: "dm-"          # site slug dm-rochester -> rochester
      # strip_suffix: "-prod"
      # ignore_case: true
      # map: { router: rtr, access-switch: sw }
```

Code: `ATTRIBUTE_INCOHERENCE`. `dmi01-rochster-sw01` at site `dm-rochester` is a real defect in
the official NetBox demo dataset — well-formed, and wrong. No regex and no write-time
validator can see it.

> **Normalization is not optional.** Real conventions never match an attribute byte-for-byte:
> there is always a prefix, a case difference, an abbreviation. Without `strip_prefix` here,
> all 39 in-scope devices are flagged and the one real defect is buried. That is how a tool
> loses trust in its first five minutes.

The shorthand `expect: { city: site.slug }` means plain equality, no normalization.

### 8. `reference_coherence` — cross-object

```yaml
check: reference_coherence
params:
  reference: rack                  # field holding the reference (<reference>.id is used)
  reference_type: dcim.rack        # related type to resolve
  object_field: site.slug          # dotted field on the in-scope object
  reference_field: site.slug       # dotted field on the referenced object; must be equal
```

Code: `REFERENCE_INCOHERENCE`. "A device must sit in a rack that belongs to its own site" —
the hardest class of error to spot by hand. Also bulk-resolved in a single query.

### 9. `custom` — the Python escape hatch

```yaml
check: custom
params: { function: "mycompany.sot_rules:check_bgp_asn_matches_region" }
```

```python
def check_bgp_asn_matches_region(
    objects: Sequence[SotObject], rule: Rule, ctx: CheckContext
) -> list[Finding]:
    ...
```

Code: `CUSTOM`. `ctx.suite` is the suite name; `ctx.connector` lets you query related objects
(bulk — the N+1 rule applies to your code too).

## Advisory rules

Any rule can be marked `advisory: true`. Its findings appear in the report, tagged, but are
excluded from the scoring denominator entirely and never fail CI. This is the SodaCL *warn*
state, and it is the right way to introduce a new convention without a score cliff: ship it
advisory, watch the count fall, then promote it.

## Severities, and how to choose

| Severity | Weight | Use for |
| --- | --- | --- |
| `critical` | 10 | Breaks automation *today*. Duplicate IPs, missing primary IP. |
| `major` | 5 | Wrong data that will bite. Site/rack incoherence, missing ownership. |
| `minor` | 2 | Untidy but harmless. Rack position out of range. |
| `info` | 1 | Observations you want counted, not fought over. |

The weights are what make the score move meaningfully — a critical costs five times a minor.
Resist the temptation to make everything critical: a score that is always 0 tells you nothing.
