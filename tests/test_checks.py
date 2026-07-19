"""Unit tests for the v1 checks (Phase 1, written test-first).

Checks are exercised through ``run_rule`` against in-memory :class:`SotObject` instances — no
NetBox involved.
"""

from __future__ import annotations

import sys
import types
from collections.abc import Sequence

import pytest

from sot_guard.connectors.base import SotObject
from sot_guard.connectors.memory import InMemoryConnector
from sot_guard.core.models import Category, CheckType, Finding, Rule, Severity
from sot_guard.rules.checks import CheckContext, get_check, run_rule


def _dev(
    id_: int,
    name: str,
    *,
    site: str = "par",
    role: str = "rtr",
    tags: tuple[str, ...] = (),
    extra: dict[str, object] | None = None,
) -> SotObject:
    data: dict[str, object] = {
        "name": name,
        "status": "active",
        "site": {"slug": site},
        "role": {"slug": role},
    }
    if extra:
        data.update(extra)
    return SotObject(
        object_type="dcim.device",
        id=id_,
        display=name,
        data=data,
        tags=tags,
        url=f"https://nb/dcim/devices/{id_}/",
    )


# --------------------------------------------------------------------------- regex


def _regex_rule(**params: object) -> Rule:
    return Rule(
        id="naming",
        severity=Severity.CRITICAL,
        category=Category.CONFORMITE,
        check=CheckType.REGEX,
        field="name",
        params={"pattern": r"^[a-z]{3}-[a-z]{2,4}-\d{2}$", **params},
    )


def test_regex_flags_non_matching_names() -> None:
    findings = run_rule(
        _regex_rule(), [_dev(1, "par-rtr-01"), _dev(2, "BADNAME")], CheckContext("naming")
    )
    assert [f.object_id for f in findings] == [2]
    assert findings[0].severity is Severity.CRITICAL
    assert findings[0].url == "https://nb/dcim/devices/2/"


def test_regex_flags_missing_field() -> None:
    obj = SotObject(object_type="dcim.device", id=9, display="", data={})
    assert len(run_rule(_regex_rule(), [obj], CheckContext("naming"))) == 1


def test_regex_derive_from_attributes_flags_site_mismatch() -> None:
    rule = _regex_rule(
        pattern=r"^(?P<site>[a-z]{3})-[a-z]{2,4}-\d{2}$",
        derive_from_attributes=True,
    )
    ok = _dev(1, "par-rtr-01", site="par")
    bad = _dev(2, "lon-rtr-01", site="par")  # name says 'lon', site is 'par'
    findings = run_rule(rule, [ok, bad], CheckContext("naming"))
    assert [f.object_id for f in findings] == [2]


# ------------------------------------------------------------------ required_field


def test_required_field_flags_empty_and_missing() -> None:
    rule = Rule(
        id="need-serial",
        severity=Severity.MAJOR,
        category=Category.COMPLETUDE,
        check=CheckType.REQUIRED_FIELD,
        field="serial",
    )
    objs = [
        _dev(1, "par-rtr-01", extra={"serial": "ABC"}),
        _dev(2, "par-rtr-02", extra={"serial": ""}),
        _dev(3, "par-rtr-03"),  # no serial key at all
    ]
    assert {f.object_id for f in run_rule(rule, objs, CheckContext("s"))} == {2, 3}


# ------------------------------------------------------------------- required_tags


def test_required_tags_flags_missing_tags() -> None:
    rule = Rule(
        id="tags",
        severity=Severity.MAJOR,
        category=Category.COMPLETUDE,
        check=CheckType.REQUIRED_TAGS,
        params={"tags": ["owner", "env"]},
    )
    objs = [_dev(1, "a", tags=("owner", "env")), _dev(2, "b", tags=("owner",)), _dev(3, "c")]
    findings = run_rule(rule, objs, CheckContext("s"))
    assert {f.object_id for f in findings} == {2, 3}
    assert "env" in next(f.message for f in findings if f.object_id == 2)


# ------------------------------------------------------------------------- unique


def test_unique_flags_duplicate_values() -> None:
    rule = Rule(
        id="uniq-name",
        severity=Severity.CRITICAL,
        category=Category.COHERENCE,
        check=CheckType.UNIQUE,
        field="name",
    )
    objs = [_dev(1, "dup"), _dev(2, "dup"), _dev(3, "unique-one")]
    assert {f.object_id for f in run_rule(rule, objs, CheckContext("s"))} == {1, 2}


def test_unique_ignores_missing_values() -> None:
    rule = Rule(
        id="uniq-serial",
        severity=Severity.MINOR,
        category=Category.COHERENCE,
        check=CheckType.UNIQUE,
        field="serial",
    )
    assert run_rule(rule, [_dev(1, "a"), _dev(2, "b")], CheckContext("s")) == []


# ------------------------------------------------------------------------ min_max


def _range_rule(**params: object) -> Rule:
    return Rule(
        id="rack-position",
        severity=Severity.MAJOR,
        category=Category.COHERENCE,
        check=CheckType.MIN_MAX,
        field="position",
        params=params,
    )


def test_min_max_flags_values_outside_the_range() -> None:
    rule = _range_rule(min=1, max=42)
    objs = [
        _dev(1, "a", extra={"position": 20}),  # ok
        _dev(2, "b", extra={"position": 0}),  # below min
        _dev(3, "c", extra={"position": 48}),  # above max
    ]
    findings = run_rule(rule, objs, CheckContext("s"))
    assert {f.object_id for f in findings} == {2, 3}
    assert findings[0].code == "OUT_OF_RANGE"


def test_min_max_supports_an_open_ended_range() -> None:
    rule = _range_rule(min=1)  # no upper bound
    objs = [_dev(1, "a", extra={"position": 999}), _dev(2, "b", extra={"position": 0})]
    assert {f.object_id for f in run_rule(rule, objs, CheckContext("s"))} == {2}


def test_min_max_accepts_floats_and_numeric_strings() -> None:
    rule = _range_rule(min=0, max=10)
    objs = [_dev(1, "a", extra={"position": 5.5}), _dev(2, "b", extra={"position": "7"})]
    assert run_rule(rule, objs, CheckContext("s")) == []


def test_checks_read_netbox_custom_fields_via_dotted_paths() -> None:
    # Enterprises audit custom fields; NetBox nests them under `custom_fields`.
    obj = SotObject(
        object_type="dcim.device",
        id=1,
        display="dev",
        data={"name": "dev", "custom_fields": {"compliance_owner": "", "environment": "prod"}},
    )
    missing = Rule(
        id="cf-owner",
        severity=Severity.MAJOR,
        category=Category.COMPLETUDE,
        check=CheckType.REQUIRED_FIELD,
        field="custom_fields.compliance_owner",
    )
    present = Rule(
        id="cf-env",
        severity=Severity.MAJOR,
        category=Category.COMPLETUDE,
        check=CheckType.REQUIRED_FIELD,
        field="custom_fields.environment",
    )
    assert len(run_rule(missing, [obj], CheckContext("s"))) == 1  # empty custom field -> flagged
    assert run_rule(present, [obj], CheckContext("s")) == []  # populated -> ok


def test_min_max_ignores_missing_values() -> None:
    # An absent value is `required_field`'s business, not this check's.
    rule = _range_rule(min=1, max=42)
    assert run_rule(rule, [_dev(1, "a")], CheckContext("s")) == []


def test_min_max_flags_a_non_numeric_value() -> None:
    rule = _range_rule(min=1, max=42)
    findings = run_rule(rule, [_dev(1, "a", extra={"position": "top-shelf"})], CheckContext("s"))
    assert len(findings) == 1
    assert findings[0].code == "OUT_OF_RANGE"


# ---------------------------------------------------------------------- aggregate


def _interface(id_: int, device_id: int, name: str = "eth0") -> SotObject:
    return SotObject(
        object_type="dcim.interface",
        id=id_,
        display=name,
        data={"name": name, "device": {"id": device_id}, "enabled": True},
    )


def _uplink_rule(**params: object) -> Rule:
    base: dict[str, object] = {
        "related": "dcim.interface",
        "related_key": "device.id",
        "group_by": "device.id",
        "min": 2,
    }
    base.update(params)
    return Rule(
        id="redundant-uplinks",
        severity=Severity.MAJOR,
        category=Category.COHERENCE,
        check=CheckType.AGGREGATE,
        params=base,
    )


def test_aggregate_flags_objects_with_too_few_related_objects() -> None:
    devices = [_dev(1, "a"), _dev(2, "b"), _dev(3, "c")]
    interfaces = [
        _interface(10, 1),
        _interface(11, 1),  # device 1 -> 2 interfaces, ok
        _interface(12, 2),  # device 2 -> 1 interface, too few
        # device 3 -> none at all
    ]
    ctx = CheckContext("s", connector=InMemoryConnector(interfaces))
    findings = run_rule(_uplink_rule(), devices, ctx)
    assert {f.object_id for f in findings} == {2, 3}
    assert findings[0].code == "AGGREGATE_OUT_OF_RANGE"
    assert "0 related" in next(f.message for f in findings if f.object_id == 3)


def test_aggregate_enforces_an_upper_bound() -> None:
    devices = [_dev(1, "a")]
    interfaces = [_interface(10, 1), _interface(11, 1), _interface(12, 1)]
    ctx = CheckContext("s", connector=InMemoryConnector(interfaces))
    findings = run_rule(_uplink_rule(min=1, max=2), devices, ctx)
    assert [f.object_id for f in findings] == [1]


def test_aggregate_applies_extra_filters_to_related_objects() -> None:
    devices = [_dev(1, "a")]
    enabled = _interface(10, 1)
    disabled = SotObject(
        object_type="dcim.interface",
        id=11,
        display="eth1",
        data={"name": "eth1", "device": {"id": 1}, "enabled": False},
    )
    ctx = CheckContext("s", connector=InMemoryConnector([enabled, disabled]))
    # only enabled interfaces count -> 1 < min 2 -> flagged
    findings = run_rule(_uplink_rule(filter={"enabled": True}), devices, ctx)
    assert [f.object_id for f in findings] == [1]


def test_aggregate_without_a_connector_is_a_no_op() -> None:
    assert run_rule(_uplink_rule(), [_dev(1, "a")], CheckContext("s")) == []


# -------------------------------------------------------------- reference_coherence


def _rack(id_: int, site: str) -> SotObject:
    return SotObject(
        object_type="dcim.rack",
        id=id_,
        display=f"rack-{id_}",
        data={"name": f"rack-{id_}", "site": {"slug": site}},
    )


def _device_in_rack(id_: int, site: str, rack_id: int | None) -> SotObject:
    data: dict[str, object] = {"name": f"dev-{id_}", "site": {"slug": site}}
    if rack_id is not None:
        data["rack"] = {"id": rack_id, "name": f"rack-{rack_id}"}
    return SotObject(object_type="dcim.device", id=id_, display=f"dev-{id_}", data=data)


def _rack_coherence_rule() -> Rule:
    return Rule(
        id="device-in-rack-site",
        severity=Severity.MAJOR,
        category=Category.COHERENCE,
        check=CheckType.REFERENCE_COHERENCE,
        params={
            "reference": "rack",
            "reference_type": "dcim.rack",
            "object_field": "site.slug",
            "reference_field": "site.slug",
        },
    )


def test_reference_coherence_flags_device_in_a_rack_at_another_site() -> None:
    racks = [_rack(1, "par"), _rack(2, "lon")]
    devices = [
        _device_in_rack(10, "par", rack_id=1),  # ok: device par, rack 1 par
        _device_in_rack(11, "par", rack_id=2),  # BAD: device par, rack 2 is lon
        _device_in_rack(12, "par", rack_id=None),  # no rack -> skipped
    ]
    ctx = CheckContext("s", connector=InMemoryConnector(racks))
    findings = run_rule(_rack_coherence_rule(), devices, ctx)
    assert [f.object_id for f in findings] == [11]
    assert findings[0].code == "REFERENCE_INCOHERENCE"
    assert "lon" in findings[0].message


def test_reference_coherence_fetches_references_in_one_query() -> None:
    class _CountingConnector(InMemoryConnector):
        def __init__(self, objects: list[SotObject]) -> None:
            super().__init__(objects)
            self.fetch_calls = 0

        def fetch(self, object_type, filters=None):  # type: ignore[no-untyped-def]
            self.fetch_calls += 1
            yield from super().fetch(object_type, filters)

    conn = _CountingConnector([_rack(1, "par"), _rack(2, "lon")])
    devices = [_device_in_rack(i, "par", rack_id=(i % 2) + 1) for i in range(10)]
    ctx = CheckContext("s", connector=conn)
    run_rule(_rack_coherence_rule(), devices, ctx)
    assert conn.fetch_calls == 1  # one bulk query, never one-per-object


def test_reference_coherence_without_connector_is_a_no_op() -> None:
    devices = [_device_in_rack(10, "par", rack_id=1)]
    assert run_rule(_rack_coherence_rule(), devices, CheckContext("s")) == []


# ------------------------------------------------------------- attribute_coherence


def test_attribute_coherence_compares_name_segment_to_attribute() -> None:
    rule = Rule(
        id="site-coherence",
        severity=Severity.MAJOR,
        category=Category.COHERENCE,
        check=CheckType.ATTRIBUTE_COHERENCE,
        field="name",
        params={"pattern": r"^(?P<site>[a-z]{3})-", "expect": {"site": "site.slug"}},
    )
    ok = _dev(1, "par-rtr-01", site="par")
    bad = _dev(2, "lon-rtr-01", site="par")
    assert [f.object_id for f in run_rule(rule, [ok, bad], CheckContext("s"))] == [2]


def _coherence_rule(expect: object, pattern: str = r"^dmi01-(?P<city>[a-z]+)-") -> Rule:
    return Rule(
        id="site-coherence",
        severity=Severity.MAJOR,
        category=Category.COHERENCE,
        check=CheckType.ATTRIBUTE_COHERENCE,
        field="name",
        params={"pattern": pattern, "expect": expect},
    )


def _nb_device(id_: int, name: str, site_slug: str, role_slug: str = "router") -> SotObject:
    return SotObject(
        object_type="dcim.device",
        id=id_,
        display=name,
        data={"name": name, "site": {"slug": site_slug}, "role": {"slug": role_slug}},
    )


def test_attribute_coherence_short_form_is_still_exact_equality() -> None:
    rule = _coherence_rule({"city": "site.slug"})
    ok = _nb_device(1, "dmi01-par-sw01", "par")
    bad = _nb_device(2, "dmi01-lon-sw01", "par")
    assert [f.object_id for f in run_rule(rule, [ok, bad], CheckContext("s"))] == [2]


def test_attribute_coherence_strip_prefix_removes_false_positives() -> None:
    # The real NetBox case: name encodes 'rochester', site.slug is 'dm-rochester'.
    rule = _coherence_rule({"city": {"attribute": "site.slug", "strip_prefix": "dm-"}})
    ok = _nb_device(1, "dmi01-rochester-sw01", "dm-rochester")
    typo = _nb_device(2, "dmi01-rochster-sw01", "dm-rochester")
    assert [f.object_id for f in run_rule(rule, [ok, typo], CheckContext("s"))] == [2]


def test_attribute_coherence_map_translates_abbreviations() -> None:
    rule = _coherence_rule(
        {"role": {"attribute": "role.slug", "map": {"access-switch": "sw"}}},
        pattern=r"-(?P<role>[a-z]+)\d{2}$",
    )
    ok = _nb_device(1, "dmi01-akron-sw01", "dm-akron", role_slug="access-switch")
    bad = _nb_device(2, "dmi01-akron-rtr01", "dm-akron", role_slug="access-switch")
    assert [f.object_id for f in run_rule(rule, [ok, bad], CheckContext("s"))] == [2]


def test_attribute_coherence_ignore_case() -> None:
    rule = _coherence_rule(
        {"city": {"attribute": "site.slug", "strip_prefix": "DM-", "ignore_case": True}}
    )
    ok = _nb_device(1, "dmi01-rochester-sw01", "DM-Rochester")
    assert run_rule(rule, [ok], CheckContext("s")) == []


def test_attribute_coherence_skips_when_attribute_is_absent() -> None:
    rule = _coherence_rule({"city": {"attribute": "site.slug", "strip_prefix": "dm-"}})
    orphan = SotObject(
        object_type="dcim.device",
        id=1,
        display="dmi01-nowhere-sw01",
        data={"name": "dmi01-nowhere-sw01"},
    )
    assert run_rule(rule, [orphan], CheckContext("s")) == []  # no attribute -> no false positive


# ------------------------------------------------------------------------- custom


def test_custom_check_delegates_to_a_dotted_function(monkeypatch: pytest.MonkeyPatch) -> None:
    module = types.ModuleType("sot_guard_custom_demo")

    def flag_all(objects: Sequence[SotObject], rule: Rule, ctx: CheckContext) -> list[Finding]:
        return [
            Finding(
                suite=ctx.suite,
                rule_id=rule.id,
                severity=rule.severity,
                category=rule.category,
                object_type=o.object_type,
                object_id=o.id,
                message="flagged by custom",
            )
            for o in objects
        ]

    module.flag_all = flag_all
    monkeypatch.setitem(sys.modules, "sot_guard_custom_demo", module)

    rule = Rule(
        id="cust",
        severity=Severity.INFO,
        category=Category.DETTE_DOC,
        check=CheckType.CUSTOM,
        params={"function": "sot_guard_custom_demo:flag_all"},
    )
    findings = run_rule(rule, [_dev(1, "a"), _dev(2, "b")], CheckContext("s"))
    assert len(findings) == 2
    assert findings[0].message == "flagged by custom"


# ----------------------------------------------------------------------- registry


def test_every_check_type_is_registered() -> None:
    for check_type in CheckType:
        assert callable(get_check(check_type))


def test_findings_carry_stable_codes() -> None:
    assert (
        run_rule(_regex_rule(), [_dev(1, "BADNAME")], CheckContext("s"))[0].code
        == "FORMAT_MISMATCH"
    )

    missing = SotObject(object_type="dcim.device", id=1, display="", data={})
    assert run_rule(_regex_rule(), [missing], CheckContext("s"))[0].code == "MISSING_FIELD"

    required_field = Rule(
        id="rf",
        severity=Severity.MAJOR,
        category=Category.COMPLETUDE,
        check=CheckType.REQUIRED_FIELD,
        field="serial",
    )
    assert run_rule(required_field, [_dev(1, "x")], CheckContext("s"))[0].code == "MISSING_FIELD"

    required_tags = Rule(
        id="rt",
        severity=Severity.MAJOR,
        category=Category.COMPLETUDE,
        check=CheckType.REQUIRED_TAGS,
        params={"tags": ["owner"]},
    )
    assert (
        run_rule(required_tags, [_dev(1, "x", tags=())], CheckContext("s"))[0].code
        == "MISSING_TAGS"
    )

    unique = Rule(
        id="uq",
        severity=Severity.CRITICAL,
        category=Category.COHERENCE,
        check=CheckType.UNIQUE,
        field="name",
    )
    assert (
        run_rule(unique, [_dev(1, "dup"), _dev(2, "dup")], CheckContext("s"))[0].code
        == "DUPLICATE_VALUE"
    )

    coherence = Rule(
        id="ac",
        severity=Severity.MAJOR,
        category=Category.COHERENCE,
        check=CheckType.ATTRIBUTE_COHERENCE,
        field="name",
        params={"pattern": r"^(?P<site>[a-z]{3})-", "expect": {"site": "site.slug"}},
    )
    assert run_rule(coherence, [_dev(2, "lon-rtr-01", site="par")], CheckContext("s"))[0].code == (
        "ATTRIBUTE_INCOHERENCE"
    )
