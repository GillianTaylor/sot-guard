"""Unit tests for the NetBox connector (Phase 1, test-first).

No live NetBox: real pynetbox ``Record`` objects are built from dicts and served through a fake
api, so the genuine ``Record`` -> ``SotObject`` conversion (nested data, tags, URLs) is tested.
An integration smoke test against a real NetBox sits behind the ``integration`` marker.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any

import pynetbox
import pytest
from pynetbox.core.response import Record

from sot_guard.connectors.base import SotObject
from sot_guard.connectors.netbox import NetBoxConnector, _endpoint_name

_API = pynetbox.api("https://nb.example", token="dummy")  # only used to construct Records


def _record(data: dict[str, Any]) -> Record:
    return Record(data, _API, None)


class _FakeEndpoint:
    def __init__(self, records: list[Record]) -> None:
        self.records = records
        self.filter_kwargs: dict[str, Any] | None = None

    def all(self) -> list[Record]:
        return list(self.records)

    def filter(self, **kwargs: Any) -> list[Record]:
        self.filter_kwargs = kwargs
        return list(self.records)


def _device_record(id_: int, name: str, site: str = "par") -> Record:
    return _record(
        {
            "id": id_,
            "name": name,
            "display": name,
            "url": f"https://nb.example/api/dcim/devices/{id_}/",
            "site": {"id": 3, "slug": site, "name": site.upper()},
            "role": {"id": 5, "slug": "rtr", "name": "Router"},
            "tags": [{"id": 9, "slug": "owner", "name": "owner"}],
            "serial": "SN123",
        }
    )


def _connector_with_devices(endpoint: _FakeEndpoint) -> NetBoxConnector:
    api = SimpleNamespace(dcim=SimpleNamespace(devices=endpoint))
    return NetBoxConnector("https://nb.example", "dummy", api=api)


def _fetch_one_device(*records: Record) -> SotObject:
    conn = _connector_with_devices(_FakeEndpoint(list(records)))
    return next(iter(conn.fetch("dcim.device")))


def test_fetch_converts_records_to_sot_objects_with_nested_data() -> None:
    obj = _fetch_one_device(_device_record(1, "par-rtr-01"))
    assert obj.object_type == "dcim.device"
    assert obj.id == 1
    assert obj.display == "par-rtr-01"
    assert obj.get("name") == "par-rtr-01"
    assert obj.get("site.slug") == "par"  # nested access must survive the conversion
    assert obj.get("serial") == "SN123"


def test_fetch_normalizes_tags_to_slugs() -> None:
    assert _fetch_one_device(_device_record(1, "d")).tags == ("owner",)


def test_fetch_builds_web_url_from_api_url() -> None:
    assert _fetch_one_device(_device_record(7, "d")).url == "https://nb.example/dcim/devices/7/"


def test_fetch_passes_filters_to_the_endpoint() -> None:
    endpoint = _FakeEndpoint([_device_record(1, "d")])
    list(_connector_with_devices(endpoint).fetch("dcim.device", {"status": "active"}))
    assert endpoint.filter_kwargs == {"status": "active"}


def test_fetch_uses_all_when_no_filters() -> None:
    endpoint = _FakeEndpoint([_device_record(1, "d")])
    list(_connector_with_devices(endpoint).fetch("dcim.device"))
    assert endpoint.filter_kwargs is None


def test_object_type_maps_to_the_pluralized_endpoint() -> None:
    ip_endpoint = _FakeEndpoint(
        [
            _record(
                {
                    "id": 1,
                    "display": "10.0.0.1/24",
                    "address": "10.0.0.1/24",
                    "url": "https://nb.example/api/ipam/ip-addresses/1/",
                    "tags": [],
                }
            )
        ]
    )
    api = SimpleNamespace(ipam=SimpleNamespace(ip_addresses=ip_endpoint))
    conn = NetBoxConnector("https://nb.example", "dummy", api=api)
    objs = list(conn.fetch("ipam.ip_address"))
    assert objs[0].get("address") == "10.0.0.1/24"


def test_bad_object_type_raises() -> None:
    conn = NetBoxConnector("https://nb.example", "dummy", api=SimpleNamespace())
    with pytest.raises(ValueError, match=r"app\.model"):
        list(conn.fetch("notavalidtype"))


def test_connector_advertises_its_name() -> None:
    assert NetBoxConnector("https://nb.example", "dummy", api=SimpleNamespace()).name == "netbox"


def test_verify_ssl_option_configures_the_session() -> None:
    assert NetBoxConnector("https://nb.example", "t")._api.http_session.verify is True
    assert (
        NetBoxConnector("https://nb.example", "t", verify_ssl=False)._api.http_session.verify
        is False
    )
    ca = NetBoxConnector("https://nb.example", "t", verify_ssl="/etc/ssl/ca.pem")
    assert ca._api.http_session.verify == "/etc/ssl/ca.pem"


def test_default_timeout_is_injected_into_requests() -> None:
    from types import SimpleNamespace

    from sot_guard.connectors.netbox import _apply_default_timeout

    calls: dict[str, Any] = {}
    session = SimpleNamespace(request=lambda method, url, **kw: calls.update(kw))
    _apply_default_timeout(session, 12.0)
    session.request("GET", "http://x")
    assert calls["timeout"] == 12.0
    calls.clear()
    session.request("GET", "http://x", timeout=5)  # an explicit timeout wins
    assert calls["timeout"] == 5


class _RaisingEndpoint:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def all(self) -> list[Record]:
        raise self._exc

    def filter(self, **kwargs: Any) -> list[Record]:
        raise self._exc


def test_fetch_wraps_network_errors_in_connector_error() -> None:
    import requests

    from sot_guard.connectors.base import ConnectorError

    endpoint = _RaisingEndpoint(requests.exceptions.ConnectionError("connection refused"))
    api = SimpleNamespace(dcim=SimpleNamespace(devices=endpoint))
    conn = NetBoxConnector("https://nb.example", "dummy", api=api)
    with pytest.raises(ConnectorError, match="cannot reach NetBox"):
        list(conn.fetch("dcim.device"))


def test_fetch_wraps_api_errors_in_connector_error() -> None:
    from pynetbox.core.query import RequestError

    from sot_guard.connectors.base import ConnectorError

    response = SimpleNamespace(
        status_code=403,
        reason="Forbidden",
        url="https://nb.example/api/dcim/devices/",
        text='{"detail": "Invalid token"}',
        json=lambda: {"detail": "Invalid token"},
        request=SimpleNamespace(body=None),
    )
    endpoint = _RaisingEndpoint(RequestError(response))
    api = SimpleNamespace(dcim=SimpleNamespace(devices=endpoint))
    conn = NetBoxConnector("https://nb.example", "dummy", api=api)
    with pytest.raises(ConnectorError, match="NetBox API error"):
        list(conn.fetch("dcim.device"))


@pytest.mark.parametrize(
    ("model", "endpoint"),
    [
        ("device", "devices"),
        ("site", "sites"),
        ("interface", "interfaces"),
        ("prefix", "prefixes"),
        ("ip_address", "ip_addresses"),  # underscore form resolves via the pluralizer
        ("vlan", "vlans"),
        ("rack", "racks"),
        ("tenant", "tenants"),
    ],
)
def test_endpoint_name_pluralization(model: str, endpoint: str) -> None:
    assert _endpoint_name(model) == endpoint


@pytest.mark.parametrize(
    ("object_type", "app", "endpoint"),
    [
        ("ipam.ipaddress", "ipam", "ip_addresses"),
        ("dcim.devicerole", "dcim", "device_roles"),
        ("dcim.devicetype", "dcim", "device_types"),
        ("dcim.virtualchassis", "dcim", "virtual_chassis"),
        ("dcim.macaddress", "dcim", "mac_addresses"),
        ("ipam.vlangroup", "ipam", "vlan_groups"),
        ("virtualization.virtualmachine", "virtualization", "virtual_machines"),
        ("dcim.device", "dcim", "devices"),  # single-word: via the pluralizer, not the map
    ],
)
def test_canonical_content_types_resolve_to_the_right_endpoint(
    object_type: str, app: str, endpoint: str
) -> None:
    recorded: dict[str, str] = {}

    class _App:
        def __getattr__(self, name: str) -> _FakeEndpoint:
            recorded["endpoint"] = name
            return _FakeEndpoint([])

    class _Api:
        def __getattr__(self, name: str) -> _App:
            recorded["app"] = name
            return _App()

    conn = NetBoxConnector("https://nb.example", "dummy", api=_Api())
    list(conn.fetch(object_type))
    assert recorded == {"app": app, "endpoint": endpoint}


@pytest.mark.integration
def test_integration_fetch_sites_from_live_netbox() -> None:
    url, token = os.environ.get("NETBOX_URL"), os.environ.get("NETBOX_TOKEN")
    if not url or not token:
        pytest.skip("NETBOX_URL / NETBOX_TOKEN not set")
    sites = list(NetBoxConnector(url, token).fetch("dcim.site"))
    assert all(site.object_type == "dcim.site" for site in sites)
