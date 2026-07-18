"""Load declarative rule suites from YAML files into validated :class:`Suite` models.

A thin, well-errored bridge between YAML on disk and the pydantic models: parse, check the
shape, validate, and raise a single :class:`RuleLoadError` (never a raw YAML/pydantic error)
with the offending file's name so misconfigurations are easy to fix.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from sot_guard.core.models import Suite

_YAML_SUFFIXES = frozenset({".yaml", ".yml"})


class RuleLoadError(Exception):
    """Raised when a rules file cannot be read, parsed or validated."""


def load_suite(path: str | Path) -> Suite:
    """Load and validate a single suite YAML file."""
    path = Path(path)
    if not path.is_file():
        raise RuleLoadError(f"rules file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise RuleLoadError(f"{path.name}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise RuleLoadError(
            f"{path.name}: expected a mapping at the top level, got {type(raw).__name__}"
        )
    try:
        return Suite.model_validate(raw)
    except ValidationError as exc:
        raise RuleLoadError(f"{path.name}: does not match the rule schema:\n{exc}") from exc


def load_suites(path: str | Path) -> list[Suite]:
    """Load every suite from a file or a directory of YAML files (sorted, names unique)."""
    path = Path(path)
    if path.is_file():
        files = [path]
    elif path.is_dir():
        files = sorted(p for p in path.iterdir() if p.suffix in _YAML_SUFFIXES)
        if not files:
            raise RuleLoadError(f"no YAML rule files found in {path}")
    else:
        raise RuleLoadError(f"rules path not found: {path}")

    suites: list[Suite] = []
    seen: dict[str, Path] = {}
    for file in files:
        suite = load_suite(file)
        if suite.suite in seen:
            raise RuleLoadError(
                f"duplicate suite name {suite.suite!r} in {file.name} "
                f"(already defined in {seen[suite.suite].name})"
            )
        seen[suite.suite] = file
        suites.append(suite)
    return suites
