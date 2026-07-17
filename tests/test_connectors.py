"""Unit tests for the connector abstraction and the in-memory connector (Phase 1).

No live NetBox: the ``InMemoryConnector`` is a real ``Connector`` backed by a fixed list, so
it doubles as the engine's test fixture and as proof the abstraction is backend-agnostic.
"""

from __future__ import annotations

import pytest

from sot_guard.connectors.base import Connector, SotObject
from sot_guard.connectors.memory import InMemoryConnector


def _device(id_: int, name: str, site: str, tags: tuple[str, ...] = ()) -> SotObject:
    return SotObject(
        object_type="dcim.device",
        id=id_,
        display=name,
        data={"name": name, "status": "active", "site": {"slug": site}},
        tags=tags,
        url=f"https://netbox.example/dcim/devices/{id_}/",
    )


def test_sotobject_get_supports_dotted_paths() -> None:
    dev = _device(1, "par-rtr-01", "par")
    assert dev.get("name") == "par-rtr-01"
    assert dev.get("site.slug") == "par"
    assert dev.get("missing") is None
    assert dev.get("site.missing") is None


def test_sotobject_exposes_tags_and_url() -> None:
    dev = _device(7, "par-rtr-07", "par", tags=("owner", "prod"))
    assert dev.tags == ("owner", "prod")
    assert dev.url == "https://netbox.example/dcim/devices/7/"


def test_connector_base_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError):
        Connector()  # type: ignore[abstract]  # abstract base has no fetch impl


def test_in_memory_connector_filters_by_object_type() -> None:
    site = SotObject(object_type="dcim.site", id=1, display="par", data={"slug": "par"})
    dev = _device(1, "par-rtr-01", "par")
    conn = InMemoryConnector([site, dev])
    assert list(conn.fetch("dcim.device")) == [dev]


def test_in_memory_connector_applies_simple_equality_filters() -> None:
    d1 = _device(1, "par-rtr-01", "par")
    d2 = _device(2, "lon-rtr-01", "lon")
    conn = InMemoryConnector([d1, d2])
    assert list(conn.fetch("dcim.device", {"site.slug": "par"})) == [d1]
    assert list(conn.fetch("dcim.device", {"status": "active"})) == [d1, d2]


def test_in_memory_connector_advertises_its_name() -> None:
    assert InMemoryConnector([]).name == "memory"
