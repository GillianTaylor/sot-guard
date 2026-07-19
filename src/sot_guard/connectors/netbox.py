"""NetBox connector: read-only access to a NetBox instance via pynetbox.

Reads only (``.all()`` / ``.filter()``); it never writes. Point it at a NetBox URL and a
**read-only** API token. Each NetBox object is normalized into a :class:`SotObject` whose
``data`` is the object's nested JSON (``dict(record)``), so checks can reach related fields
such as ``site.slug``. Tags are lifted to a tuple of slugs and a direct web URL is derived.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

import pynetbox
import requests
from pynetbox.core.query import RequestError

from sot_guard.connectors.base import Connector, ConnectorError, SotObject


class NetBoxConnector(Connector):
    """Read-only NetBox connector backed by pynetbox."""

    name = "netbox"

    def __init__(
        self,
        url: str,
        token: str,
        *,
        api: Any | None = None,
        threading: bool = True,
    ) -> None:
        if api is not None:
            self._api: Any = api
        else:
            self._api = pynetbox.api(url, token=token, threading=threading)

    def fetch(
        self, object_type: str, filters: Mapping[str, Any] | None = None
    ) -> Iterator[SotObject]:
        endpoint = self._endpoint(object_type)
        try:
            records = endpoint.filter(**dict(filters)) if filters else endpoint.all()
            for record in records:
                yield _to_sot_object(object_type, record)
        except RequestError as exc:
            raise ConnectorError(f"NetBox API error while fetching {object_type}: {exc}") from exc
        except requests.RequestException as exc:
            raise ConnectorError(
                f"cannot reach NetBox while fetching {object_type}: {exc}"
            ) from exc

    def _endpoint(self, object_type: str) -> Any:
        app_name, _, model = object_type.partition(".")
        if not app_name or not model:
            raise ValueError(
                f"object_type must be 'app.model' (e.g. 'dcim.device'), got {object_type!r}"
            )
        try:
            app = getattr(self._api, app_name)
        except AttributeError as exc:
            raise ValueError(f"unknown NetBox app '{app_name}' in {object_type!r}") from exc
        return getattr(app, _endpoint_name(model))


def _endpoint_name(model: str) -> str:
    """Pluralize a NetBox model to its pynetbox endpoint attribute (``device`` -> ``devices``)."""
    if model.endswith(("s", "x", "z", "ch", "sh")):
        return f"{model}es"
    if model.endswith("y") and model[-2:-1] not in "aeiou":
        return f"{model[:-1]}ies"
    return f"{model}s"


def _to_sot_object(object_type: str, record: Any) -> SotObject:
    data: dict[str, Any] = dict(record)
    return SotObject(
        object_type=object_type,
        id=_object_id(data),
        display=str(data.get("display") or data.get("name") or data.get("id") or ""),
        data=data,
        tags=_tag_slugs(data.get("tags")),
        url=_web_url(data),
    )


def _object_id(data: Mapping[str, Any]) -> int | str:
    raw = data.get("id")
    return raw if isinstance(raw, (int, str)) else str(raw)


def _tag_slugs(tags: Any) -> tuple[str, ...]:
    if not isinstance(tags, (list, tuple)):
        return ()
    slugs: list[str] = []
    for tag in tags:
        if isinstance(tag, Mapping):
            value = tag.get("slug") or tag.get("name")
            if value:
                slugs.append(str(value))
        elif isinstance(tag, str):
            slugs.append(tag)
    return tuple(slugs)


def _web_url(data: Mapping[str, Any]) -> str | None:
    display_url = data.get("display_url")
    if isinstance(display_url, str) and display_url:
        return display_url
    api_url = data.get("url")
    if isinstance(api_url, str):
        return api_url.replace("/api/", "/", 1) if "/api/" in api_url else api_url
    return None
