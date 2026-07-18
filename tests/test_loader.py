"""Unit tests for the YAML rules loader (Phase 1, test-first)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sot_guard.rules.loader import RuleLoadError, load_suite, load_suites

_NAMING_YAML = """\
suite: naming-standards
scope:
  connector: netbox
  object_type: dcim.device
  filter: { status: active }
rules:
  - id: device-naming-convention
    description: "hostnames follow <site>-<role>-<index>"
    severity: critical
    category: conformite
    check: regex
    field: name
    params:
      pattern: "^(?P<site>[a-z]{3})-(?P<role>[a-z]{2,4})-(?P<index>\\\\d{2})$"
      derive_from_attributes: true
  - id: device-required-tags
    severity: major
    category: completude
    check: required_tags
    params: { tags: [owner, environment] }
"""

_TAGS_YAML = """\
suite: tag-hygiene
scope:
  connector: netbox
  object_type: dcim.device
rules:
  - id: needs-owner
    severity: minor
    category: dette-doc
    check: required_tags
    params: { tags: [owner] }
"""


def _write(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    return path


def test_load_suite_parses_a_valid_file(tmp_path: Path) -> None:
    suite = load_suite(_write(tmp_path / "naming.yaml", _NAMING_YAML))
    assert suite.suite == "naming-standards"
    assert suite.scope.object_type == "dcim.device"
    assert suite.scope.filter == {"status": "active"}
    assert [rule.id for rule in suite.rules] == [
        "device-naming-convention",
        "device-required-tags",
    ]
    assert suite.rules[0].params["derive_from_attributes"] is True


def test_load_suite_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(RuleLoadError, match="not found"):
        load_suite(tmp_path / "nope.yaml")


def test_load_suite_invalid_yaml_raises(tmp_path: Path) -> None:
    with pytest.raises(RuleLoadError, match="YAML"):
        load_suite(_write(tmp_path / "bad.yaml", "suite: [unterminated"))


def test_load_suite_non_mapping_raises(tmp_path: Path) -> None:
    with pytest.raises(RuleLoadError, match="mapping"):
        load_suite(_write(tmp_path / "list.yaml", "- just\n- a\n- list\n"))


def test_load_suite_schema_violation_raises_with_context(tmp_path: Path) -> None:
    bad = "suite: x\nscope: { connector: netbox, object_type: dcim.device }\nrules: []\n"
    with pytest.raises(RuleLoadError, match=r"bad\.yaml"):
        load_suite(_write(tmp_path / "bad.yaml", bad))


def test_load_suite_unknown_check_raises(tmp_path: Path) -> None:
    bad = (
        "suite: x\n"
        "scope: { connector: netbox, object_type: dcim.device }\n"
        "rules:\n"
        "  - id: r\n"
        "    severity: minor\n"
        "    category: conformite\n"
        "    check: not_a_check\n"
        "    field: name\n"
    )
    with pytest.raises(RuleLoadError):
        load_suite(_write(tmp_path / "x.yaml", bad))


def test_load_suites_from_directory_sorted(tmp_path: Path) -> None:
    _write(tmp_path / "naming.yaml", _NAMING_YAML)
    _write(tmp_path / "tags.yaml", _TAGS_YAML)
    _write(tmp_path / "notes.txt", "ignored")  # non-YAML ignored
    suites = load_suites(tmp_path)
    assert [suite.suite for suite in suites] == ["naming-standards", "tag-hygiene"]


def test_load_suites_accepts_a_single_file(tmp_path: Path) -> None:
    path = _write(tmp_path / "naming.yaml", _NAMING_YAML)
    suites = load_suites(path)
    assert len(suites) == 1
    assert suites[0].suite == "naming-standards"


def test_load_suites_empty_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(RuleLoadError, match="no YAML"):
        load_suites(tmp_path)


def test_load_suites_rejects_duplicate_suite_names(tmp_path: Path) -> None:
    _write(tmp_path / "a.yaml", _NAMING_YAML)
    _write(tmp_path / "b.yaml", _NAMING_YAML)  # same 'suite:' name
    with pytest.raises(RuleLoadError, match="duplicate suite"):
        load_suites(tmp_path)
