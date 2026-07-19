"""An in-memory connector: a real ``Connector`` backed by a fixed list of objects.

Used to unit-test the engine without a live NetBox and for small demos. Its existence also
proves the connector abstraction is genuinely backend-agnostic.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from sot_guard.connectors.base import Connector, SotObject


def _matches(obj: SotObject, filters: Mapping[str, Any]) -> bool:
    """Match every filter against the object.

    A scalar filter value means equality; a list/tuple means membership, mirroring NetBox's
    multi-value query parameters (``?device_id=1&device_id=2``).
    """
    for key, value in filters.items():
        # `id` is a first-class SotObject field, not a `data` entry — mirror NetBox's ?id= filter.
        actual = obj.id if key == "id" else obj.get(key)
        if isinstance(value, (list, tuple, set)):
            if actual not in value:
                return False
        elif actual != value:
            return False
    return True


class InMemoryConnector(Connector):
    """A Connector that serves a fixed, in-memory collection of :class:`SotObject`."""

    name = "memory"

    def __init__(self, objects: Iterable[SotObject]) -> None:
        self._objects: list[SotObject] = list(objects)

    def fetch(
        self, object_type: str, filters: Mapping[str, Any] | None = None
    ) -> Iterator[SotObject]:
        for obj in self._objects:
            if obj.object_type != object_type:
                continue
            if filters and not _matches(obj, filters):
                continue
            yield obj
