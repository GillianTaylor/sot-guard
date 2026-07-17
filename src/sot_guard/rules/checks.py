"""The deterministic v1 checks and their registry.

A check maps a rule's in-scope objects to a list of findings. Most checks are per-object
(``regex``, ``required_field``, ``required_tags``, ``attribute_coherence``, ``custom``);
``unique`` is cross-object. Every check is pure and read-only, and stamps each finding with a
stable :class:`FindingCode` so downstream trend/CI/MCP layers can key on the *kind* of issue.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast

from sot_guard.connectors.base import SotObject
from sot_guard.core.models import CheckType, Finding, FindingCode, Rule

#: The signature every check (built-in or custom) implements.
CheckFn = Callable[[Sequence[SotObject], Rule, str], list[Finding]]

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


def run_rule(rule: Rule, objects: Sequence[SotObject], suite: str) -> list[Finding]:
    """Evaluate one rule over its in-scope objects and return the findings."""
    return get_check(rule.check)(objects, rule, suite)


# --------------------------------------------------------------------------- helpers


def _finding(obj: SotObject, rule: Rule, suite: str, message: str, code: str) -> Finding:
    return Finding(
        suite=suite,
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


def _derive_findings(
    obj: SotObject,
    rule: Rule,
    suite: str,
    match: re.Match[str],
    expect: Mapping[str, str],
    field: str,
) -> list[Finding]:
    """Compare each named capture group against the object attribute it should equal."""
    findings: list[Finding] = []
    for group, captured in match.groupdict().items():
        if captured is None:
            continue
        expected = _comparable_attribute(obj, group, expect.get(group))
        if expected is not None and str(expected) != captured:
            findings.append(
                _finding(
                    obj,
                    rule,
                    suite,
                    f"{field}-encoded {group} '{captured}' != attribute '{expected}'",
                    FindingCode.ATTRIBUTE_INCOHERENCE,
                )
            )
    return findings


# --------------------------------------------------------------------------- checks


@register(CheckType.REGEX)
def check_regex(objects: Sequence[SotObject], rule: Rule, suite: str) -> list[Finding]:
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
                    suite,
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
                    suite,
                    f"'{value}' does not match {pattern.pattern!r}",
                    FindingCode.FORMAT_MISMATCH,
                )
            )
            continue
        if derive:
            findings.extend(_derive_findings(obj, rule, suite, match, {}, field))
    return findings


@register(CheckType.REQUIRED_FIELD)
def check_required_field(objects: Sequence[SotObject], rule: Rule, suite: str) -> list[Finding]:
    field = rule.field
    if field is None:
        return []
    return [
        _finding(
            obj,
            rule,
            suite,
            f"required field '{field}' is missing or empty",
            FindingCode.MISSING_FIELD,
        )
        for obj in objects
        if _is_empty(obj.get(field))
    ]


@register(CheckType.REQUIRED_TAGS)
def check_required_tags(objects: Sequence[SotObject], rule: Rule, suite: str) -> list[Finding]:
    required = [str(tag) for tag in rule.params.get("tags", [])]
    findings: list[Finding] = []
    for obj in objects:
        missing = [tag for tag in required if tag not in obj.tags]
        if missing:
            findings.append(
                _finding(
                    obj,
                    rule,
                    suite,
                    f"missing required tag(s): {', '.join(missing)}",
                    FindingCode.MISSING_TAGS,
                )
            )
    return findings


@register(CheckType.UNIQUE)
def check_unique(objects: Sequence[SotObject], rule: Rule, suite: str) -> list[Finding]:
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
                    suite,
                    f"duplicate value {key!r} for field '{field}' (shared by {len(group)} objects)",
                    FindingCode.DUPLICATE_VALUE,
                )
                for obj in group
            )
    return findings


@register(CheckType.ATTRIBUTE_COHERENCE)
def check_attribute_coherence(
    objects: Sequence[SotObject], rule: Rule, suite: str
) -> list[Finding]:
    field = rule.field
    if field is None:
        return []
    pattern = re.compile(str(rule.params["pattern"]))
    expect_raw = rule.params.get("expect", {})
    expect = {str(k): str(v) for k, v in dict(expect_raw).items()}
    findings: list[Finding] = []
    for obj in objects:
        value = obj.get(field)
        if not isinstance(value, str):
            continue
        match = pattern.search(value)
        if match is None:  # cannot derive; the format itself is the naming check's concern
            continue
        findings.extend(_derive_findings(obj, rule, suite, match, expect, field))
    return findings


@register(CheckType.CUSTOM)
def check_custom(objects: Sequence[SotObject], rule: Rule, suite: str) -> list[Finding]:
    ref = str(rule.params["function"])
    module_name, _, func_name = ref.partition(":")
    if not module_name or not func_name:
        raise ValueError(f"custom check function must be 'module.path:function', got {ref!r}")
    module = importlib.import_module(module_name)
    fn = getattr(module, func_name, None)
    if not callable(fn):
        raise ValueError(f"custom check target {ref!r} is not callable")
    return cast("list[Finding]", fn(objects, rule, suite))
