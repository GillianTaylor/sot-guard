"""The deterministic checks and their registry.

A check maps a rule's in-scope objects to a list of findings. Most are per-object (``regex``,
``required_field``, ``required_tags``, ``min_max``, ``attribute_coherence``, ``custom``).
``unique`` is cross-object; ``aggregate`` counts related objects and ``reference_coherence``
resolves a reference — both need the connector, which they reach through the
:class:`CheckContext`.

Every check is pure with respect to the Source of Truth (it only reads) and stamps each
finding with a stable :class:`FindingCode`, so trend/CI/MCP layers can key on the *kind* of
issue rather than on a rule id.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import TYPE_CHECKING, Any, cast

from sot_guard.connectors.base import SotObject
from sot_guard.core.models import CheckType, Finding, FindingCode, Rule

if TYPE_CHECKING:  # pragma: no cover - import cycle guard, types only
    from sot_guard.connectors.base import Connector


@dataclass(frozen=True, slots=True)
class CheckContext:
    """Everything a check may need beyond its objects and its rule.

    Carrying a context rather than a bare suite name keeps the check interface extensible:
    ``aggregate`` needs the connector to count related objects, and future checks can be given
    more without another breaking signature change.
    """

    suite: str
    connector: Connector | None = None


#: The signature every check (built-in or custom) implements.
CheckFn = Callable[[Sequence[SotObject], Rule, CheckContext], list[Finding]]

_REGISTRY: dict[CheckType, CheckFn] = {}


def register(check_type: CheckType) -> Callable[[CheckFn], CheckFn]:
    """Register a function as the implementation of ``check_type``."""

    def decorator(fn: CheckFn) -> CheckFn:
        _REGISTRY[check_type] = fn
        return fn

    return decorator


def get_check(check_type: CheckType) -> CheckFn:
    """Return the check callable registered for ``check_type``."""
    return _REGISTRY[check_type]


def run_rule(rule: Rule, objects: Sequence[SotObject], context: CheckContext) -> list[Finding]:
    """Evaluate one rule over its in-scope objects and return the findings."""
    return get_check(rule.check)(objects, rule, context)


# --------------------------------------------------------------------------- helpers


def _finding(obj: SotObject, rule: Rule, ctx: CheckContext, message: str, code: str) -> Finding:
    return Finding(
        suite=ctx.suite,
        rule_id=rule.id,
        code=code,
        severity=rule.severity,
        category=rule.category,
        object_type=obj.object_type,
        object_id=obj.id,
        object_repr=obj.display,
        message=message,
        url=obj.url,
    )


def _is_empty(value: Any) -> bool:
    """True if a value counts as missing: None, blank string, or empty collection."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) == 0
    return False


def _as_number(value: Any) -> float | None:
    """Coerce a value to a float, or None when it is not numeric (booleans excluded)."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def _bounds_label(low: float | None, high: float | None) -> str:
    lower = "-inf" if low is None else f"{low:g}"
    upper = "+inf" if high is None else f"{high:g}"
    return f"[{lower}, {upper}]"


def _out_of_bounds(value: float, low: float | None, high: float | None) -> bool:
    return (low is not None and value < low) or (high is not None and value > high)


def _comparable_attribute(obj: SotObject, group: str, attribute_path: str | None) -> Any:
    """Return the scalar attribute a name-encoded ``group`` should equal, or None to skip.

    With an explicit ``attribute_path`` we read exactly that. Otherwise we try ``<group>.slug``
    (NetBox nests related objects) then the bare ``<group>``. Non-scalar or absent values yield
    None so the caller skips the comparison instead of raising a false positive.
    """
    if attribute_path is not None:
        candidate = obj.get(attribute_path)
    else:
        candidate = obj.get(f"{group}.slug")
        if candidate is None:
            candidate = obj.get(group)
    if candidate is None or isinstance(candidate, (Mapping, list, tuple, set)):
        return None
    return candidate


@dataclass(frozen=True, slots=True)
class _ExpectSpec:
    """How a name-encoded capture group maps onto an object attribute.

    Real naming conventions rarely match an attribute byte-for-byte (a site slug
    ``dm-rochester`` vs a name segment ``rochester``, a role slug ``access-switch`` vs ``sw``),
    so the attribute value is normalized before the comparison.
    """

    attribute: str
    strip_prefix: str = ""
    strip_suffix: str = ""
    ignore_case: bool = False
    values: Mapping[str, str] = dataclass_field(default_factory=dict)

    def normalize(self, value: str) -> str:
        """Apply ``map`` then prefix/suffix stripping to an attribute value."""
        value = self.values.get(value, value)
        if self.strip_prefix:
            value = value.removeprefix(self.strip_prefix)
        if self.strip_suffix:
            value = value.removesuffix(self.strip_suffix)
        return value


def _parse_expect(raw: Any) -> dict[str, _ExpectSpec]:
    """Parse ``params.expect``: either ``group: "path"`` or ``group: {attribute: ..., ...}``."""
    specs: dict[str, _ExpectSpec] = {}
    for group, value in dict(raw or {}).items():
        if isinstance(value, Mapping):
            specs[str(group)] = _ExpectSpec(
                attribute=str(value["attribute"]),
                strip_prefix=str(value.get("strip_prefix", "")),
                strip_suffix=str(value.get("strip_suffix", "")),
                ignore_case=bool(value.get("ignore_case", False)),
                values={str(k): str(v) for k, v in dict(value.get("map", {})).items()},
            )
        else:
            specs[str(group)] = _ExpectSpec(attribute=str(value))
    return specs


def _derive_findings(
    obj: SotObject,
    rule: Rule,
    ctx: CheckContext,
    match: re.Match[str],
    expect: Mapping[str, _ExpectSpec],
    field: str,
) -> list[Finding]:
    """Compare each named capture group against the object attribute it should equal."""
    findings: list[Finding] = []
    for group, captured in match.groupdict().items():
        if captured is None:
            continue
        spec = expect.get(group)
        raw = _comparable_attribute(obj, group, spec.attribute if spec else None)
        if raw is None:
            continue
        expected = spec.normalize(str(raw)) if spec else str(raw)
        left, right = (expected, captured)
        if spec is not None and spec.ignore_case:
            left, right = left.lower(), right.lower()
        if left != right:
            source = f" (from {spec.attribute})" if spec else ""
            findings.append(
                _finding(
                    obj,
                    rule,
                    ctx,
                    f"{field}-encoded {group} '{captured}' != '{expected}'{source}",
                    FindingCode.ATTRIBUTE_INCOHERENCE,
                )
            )
    return findings


# --------------------------------------------------------------------------- checks


@register(CheckType.REGEX)
def check_regex(objects: Sequence[SotObject], rule: Rule, ctx: CheckContext) -> list[Finding]:
    field = rule.field
    if field is None:  # guaranteed by Rule validation; defensive
        return []
    pattern = re.compile(str(rule.params["pattern"]))
    derive = bool(rule.params.get("derive_from_attributes", False))
    findings: list[Finding] = []
    for obj in objects:
        value = obj.get(field)
        if not isinstance(value, str):
            findings.append(
                _finding(
                    obj,
                    rule,
                    ctx,
                    f"field '{field}' is missing or not text",
                    FindingCode.MISSING_FIELD,
                )
            )
            continue
        match = pattern.fullmatch(value)
        if match is None:
            findings.append(
                _finding(
                    obj,
                    rule,
                    ctx,
                    f"'{value}' does not match {pattern.pattern!r}",
                    FindingCode.FORMAT_MISMATCH,
                )
            )
            continue
        if derive:
            findings.extend(_derive_findings(obj, rule, ctx, match, {}, field))
    return findings


@register(CheckType.REQUIRED_FIELD)
def check_required_field(
    objects: Sequence[SotObject], rule: Rule, ctx: CheckContext
) -> list[Finding]:
    field = rule.field
    if field is None:
        return []
    return [
        _finding(
            obj,
            rule,
            ctx,
            f"required field '{field}' is missing or empty",
            FindingCode.MISSING_FIELD,
        )
        for obj in objects
        if _is_empty(obj.get(field))
    ]


@register(CheckType.REQUIRED_TAGS)
def check_required_tags(
    objects: Sequence[SotObject], rule: Rule, ctx: CheckContext
) -> list[Finding]:
    required = [str(tag) for tag in rule.params.get("tags", [])]
    findings: list[Finding] = []
    for obj in objects:
        missing = [tag for tag in required if tag not in obj.tags]
        if missing:
            findings.append(
                _finding(
                    obj,
                    rule,
                    ctx,
                    f"missing required tag(s): {', '.join(missing)}",
                    FindingCode.MISSING_TAGS,
                )
            )
    return findings


@register(CheckType.UNIQUE)
def check_unique(objects: Sequence[SotObject], rule: Rule, ctx: CheckContext) -> list[Finding]:
    field = rule.field
    if field is None:
        return []
    buckets: dict[Any, list[SotObject]] = {}
    for obj in objects:
        value = obj.get(field)
        if _is_empty(value):
            continue
        key = value if isinstance(value, (str, int, float, bool)) else str(value)
        buckets.setdefault(key, []).append(obj)
    findings: list[Finding] = []
    for key, group in buckets.items():
        if len(group) > 1:
            findings.extend(
                _finding(
                    obj,
                    rule,
                    ctx,
                    f"duplicate value {key!r} for field '{field}' (shared by {len(group)} objects)",
                    FindingCode.DUPLICATE_VALUE,
                )
                for obj in group
            )
    return findings


@register(CheckType.MIN_MAX)
def check_min_max(objects: Sequence[SotObject], rule: Rule, ctx: CheckContext) -> list[Finding]:
    field = rule.field
    if field is None:
        return []
    low = _as_number(rule.params.get("min"))
    high = _as_number(rule.params.get("max"))
    findings: list[Finding] = []
    for obj in objects:
        raw = obj.get(field)
        if raw is None or raw == "":
            continue  # an absent value is `required_field`'s concern, not this check's
        value = _as_number(raw)
        if value is None:
            findings.append(
                _finding(
                    obj,
                    rule,
                    ctx,
                    f"field '{field}' is not numeric: {raw!r}",
                    FindingCode.OUT_OF_RANGE,
                )
            )
        elif _out_of_bounds(value, low, high):
            findings.append(
                _finding(
                    obj,
                    rule,
                    ctx,
                    f"field '{field}' is {raw}, outside the allowed range "
                    f"{_bounds_label(low, high)}",
                    FindingCode.OUT_OF_RANGE,
                )
            )
    return findings


@register(CheckType.AGGREGATE)
def check_aggregate(objects: Sequence[SotObject], rule: Rule, ctx: CheckContext) -> list[Finding]:
    """Count *related* objects per in-scope object and assert the count sits in a range.

    Covers the "redundancy" family of rules ("every access switch has at least two cabled
    uplinks"). Related objects are fetched in a **single** bulk query keyed on the in-scope
    ids — never one query per object.
    """
    if ctx.connector is None or not objects:
        return []
    params = rule.params
    related_type = str(params["related"])
    related_key = str(params["related_key"])
    group_by = str(params["group_by"])
    low = _as_number(params.get("min"))
    high = _as_number(params.get("max"))

    filters: dict[str, Any] = dict(params.get("filter") or {})
    filters[related_key] = [obj.id for obj in objects]

    counts: dict[str, int] = {}
    for related in ctx.connector.fetch(related_type, filters):
        parent = related.get(group_by)
        if parent is not None:
            counts[str(parent)] = counts.get(str(parent), 0) + 1

    findings: list[Finding] = []
    for obj in objects:
        count = counts.get(str(obj.id), 0)
        if _out_of_bounds(float(count), low, high):
            findings.append(
                _finding(
                    obj,
                    rule,
                    ctx,
                    f"has {count} related '{related_type}' object(s), expected "
                    f"{_bounds_label(low, high)}",
                    FindingCode.AGGREGATE_OUT_OF_RANGE,
                )
            )
    return findings


@register(CheckType.REFERENCE_COHERENCE)
def check_reference_coherence(
    objects: Sequence[SotObject], rule: Rule, ctx: CheckContext
) -> list[Finding]:
    """Follow a reference on each object and assert a field agrees with the referenced object.

    The cross-object check ("a device in a rack must share the rack's site"). Referenced
    objects are resolved in a SINGLE bulk query keyed on their ids -- never one per object.
    """
    if ctx.connector is None:
        return []
    params = rule.params
    reference = str(params["reference"])
    reference_type = str(params["reference_type"])
    object_field = str(params["object_field"])
    reference_field = str(params["reference_field"])

    pairs: list[tuple[SotObject, str]] = []
    raw_ids: list[Any] = []
    seen: set[str] = set()
    for obj in objects:
        ref_id = obj.get(f"{reference}.id")
        if ref_id is None:
            ref_id = obj.get(reference)
        if isinstance(ref_id, (int, str)):
            pairs.append((obj, str(ref_id)))
            if str(ref_id) not in seen:
                seen.add(str(ref_id))
                raw_ids.append(ref_id)  # keep original type: NetBox filters ids as integers
    if not raw_ids:
        return []

    referenced = ctx.connector.fetch(reference_type, {"id": raw_ids})
    lookup = {str(ref.id): ref for ref in referenced}

    findings: list[Finding] = []
    for obj, ref_id in pairs:
        ref = lookup.get(ref_id)
        if ref is None:
            continue
        left = obj.get(object_field)
        right = ref.get(reference_field)
        if left is not None and right is not None and str(left) != str(right):
            findings.append(
                _finding(
                    obj,
                    rule,
                    ctx,
                    f"{object_field} '{left}' != {reference}.{reference_field} '{right}'",
                    FindingCode.REFERENCE_INCOHERENCE,
                )
            )
    return findings


@register(CheckType.ATTRIBUTE_COHERENCE)
def check_attribute_coherence(
    objects: Sequence[SotObject], rule: Rule, ctx: CheckContext
) -> list[Finding]:
    field = rule.field
    if field is None:
        return []
    pattern = re.compile(str(rule.params["pattern"]))
    expect = _parse_expect(rule.params.get("expect"))
    findings: list[Finding] = []
    for obj in objects:
        value = obj.get(field)
        if not isinstance(value, str):
            continue
        match = pattern.search(value)
        if match is None:  # cannot derive; the format itself is the naming check's concern
            continue
        findings.extend(_derive_findings(obj, rule, ctx, match, expect, field))
    return findings


@register(CheckType.CUSTOM)
def check_custom(objects: Sequence[SotObject], rule: Rule, ctx: CheckContext) -> list[Finding]:
    ref = str(rule.params["function"])
    module_name, _, func_name = ref.partition(":")
    if not module_name or not func_name:
        raise ValueError(f"custom check function must be 'module.path:function', got {ref!r}")
    module = importlib.import_module(module_name)
    fn = getattr(module, func_name, None)
    if not callable(fn):
        raise ValueError(f"custom check target {ref!r} is not callable")
    return cast("list[Finding]", fn(objects, rule, ctx))
