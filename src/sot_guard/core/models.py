"""Core data models for SoT Guard: rules, suites, findings and run results.

Pure pydantic v2 models — no I/O, no LLM. These deterministic definitions are shared by the
engine, the YAML loader, the checks and the reporters, and they map 1:1 onto the declarative
YAML rule schema (see the README / ``CLAUDE.md``).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Severity(StrEnum):
    """How badly a violation hurts. Drives severity-weighted scoring."""

    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"
    INFO = "info"


class Category(StrEnum):
    """The quality dimension a rule measures — the product's four score axes."""

    CONFORMITE = "conformite"
    COHERENCE = "coherence"
    COMPLETUDE = "completude"
    DETTE_DOC = "dette-doc"


class CheckType(StrEnum):
    """The deterministic check a rule runs (v1 vocabulary)."""

    REGEX = "regex"
    REQUIRED_FIELD = "required_field"
    REQUIRED_TAGS = "required_tags"
    UNIQUE = "unique"
    MIN_MAX = "min_max"
    AGGREGATE = "aggregate"
    ATTRIBUTE_COHERENCE = "attribute_coherence"
    REFERENCE_COHERENCE = "reference_coherence"
    CUSTOM = "custom"


class FindingCode(StrEnum):
    """Stable, machine-readable identifier for the *kind* of a finding.

    A fixed vocabulary (inspired by netclaw's typed discrepancies) that stays constant across
    runs, so trend dashboards, CI and the MCP layer can key on it regardless of a rule's id.
    """

    FORMAT_MISMATCH = "FORMAT_MISMATCH"
    MISSING_FIELD = "MISSING_FIELD"
    MISSING_TAGS = "MISSING_TAGS"
    DUPLICATE_VALUE = "DUPLICATE_VALUE"
    OUT_OF_RANGE = "OUT_OF_RANGE"
    AGGREGATE_OUT_OF_RANGE = "AGGREGATE_OUT_OF_RANGE"
    ATTRIBUTE_INCOHERENCE = "ATTRIBUTE_INCOHERENCE"
    REFERENCE_INCOHERENCE = "REFERENCE_INCOHERENCE"
    CUSTOM = "CUSTOM"


#: Checks that operate on a single named object field and therefore require ``field``.
_FIELD_REQUIRED_CHECKS = frozenset(
    {
        CheckType.REGEX,
        CheckType.REQUIRED_FIELD,
        CheckType.UNIQUE,
        CheckType.MIN_MAX,
        CheckType.ATTRIBUTE_COHERENCE,
    }
)

#: Checks that require a ``params.pattern`` regular expression.
_PATTERN_REQUIRED_CHECKS = frozenset({CheckType.REGEX, CheckType.ATTRIBUTE_COHERENCE})


class Scope(BaseModel):
    """Which objects, in which connector, a suite applies to."""

    model_config = ConfigDict(extra="forbid")

    connector: str
    object_type: str
    filter: dict[str, Any] = Field(default_factory=dict)


class Rule(BaseModel):
    """A single declarative check applied to every in-scope object."""

    model_config = ConfigDict(extra="forbid")

    id: str
    description: str = ""
    severity: Severity
    category: Category
    check: CheckType
    field: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    #: Advisory rules are reported but never affect the score or fail CI (a SodaCL-style warn).
    advisory: bool = False

    @model_validator(mode="after")
    def _validate_check_requirements(self) -> Rule:
        if self.check in _FIELD_REQUIRED_CHECKS and not self.field:
            raise ValueError(f"check '{self.check.value}' requires 'field'")
        if self.check in _PATTERN_REQUIRED_CHECKS and not self.params.get("pattern"):
            raise ValueError(f"check '{self.check.value}' requires params.pattern")
        if self.check is CheckType.REQUIRED_TAGS:
            tags = self.params.get("tags")
            if not isinstance(tags, list) or not tags:
                raise ValueError("check 'required_tags' requires a non-empty params.tags list")
        if self.check is CheckType.CUSTOM and not self.params.get("function"):
            raise ValueError("check 'custom' requires params.function (dotted path to a callable)")
        if self.check is CheckType.MIN_MAX and not ("min" in self.params or "max" in self.params):
            raise ValueError("check 'min_max' requires params.min and/or params.max")
        if self.check is CheckType.AGGREGATE:
            missing = [k for k in ("related", "related_key", "group_by") if not self.params.get(k)]
            if missing:
                raise ValueError(f"check 'aggregate' requires params: {', '.join(missing)}")
            if not ("min" in self.params or "max" in self.params):
                raise ValueError("check 'aggregate' requires params.min and/or params.max")
        if self.check is CheckType.REFERENCE_COHERENCE:
            required = ("reference", "reference_type", "object_field", "reference_field")
            missing = [k for k in required if not self.params.get(k)]
            if missing:
                raise ValueError(
                    f"check 'reference_coherence' requires params: {', '.join(missing)}"
                )
        return self


class Suite(BaseModel):
    """A named set of rules with a shared scope — the unit held in a YAML rules file."""

    model_config = ConfigDict(extra="forbid")

    suite: str
    scope: Scope
    rules: list[Rule] = Field(min_length=1)

    @field_validator("rules")
    @classmethod
    def _reject_duplicate_ids(cls, rules: list[Rule]) -> list[Rule]:
        seen: set[str] = set()
        dupes: set[str] = set()
        for rule in rules:
            if rule.id in seen:
                dupes.add(rule.id)
            seen.add(rule.id)
        if dupes:
            raise ValueError(f"duplicate rule ids in suite: {sorted(dupes)}")
        return rules


class Finding(BaseModel):
    """One rule violation on one object — the atom of a run's output."""

    model_config = ConfigDict(extra="forbid")

    suite: str
    rule_id: str
    code: str = ""
    severity: Severity
    category: Category
    object_type: str
    object_id: int | str | None = None
    object_repr: str | None = None
    message: str
    url: str | None = None
    #: True when produced by an advisory rule (reported, but excluded from score and CI gate).
    advisory: bool = False


class RunMetadata(BaseModel):
    """Reproducibility and trend metadata for a single audit run."""

    model_config = ConfigDict(extra="forbid")

    tool_version: str
    started_at: datetime
    duration_seconds: float
    connector: str
    object_types: list[str] = Field(default_factory=list)
    suites: list[str] = Field(default_factory=list)
    objects_evaluated: int = 0
    rules_evaluated: int = 0
    rules_digest: str | None = None


class Scores(BaseModel):
    """0-100 quality scores: overall, per category and per site."""

    model_config = ConfigDict(extra="forbid")

    overall: float
    by_category: dict[Category, float] = Field(default_factory=dict)
    by_site: dict[str, float] = Field(default_factory=dict)


class RunResult(BaseModel):
    """The full, historisable result of one audit run."""

    model_config = ConfigDict(extra="forbid")

    metadata: RunMetadata
    scores: Scores
    findings: list[Finding] = Field(default_factory=list)

    @property
    def findings_by_severity(self) -> dict[Severity, int]:
        counts: dict[Severity, int] = dict.fromkeys(Severity, 0)
        for finding in self.findings:
            counts[finding.severity] += 1
        return counts
