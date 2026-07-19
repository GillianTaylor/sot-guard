"""Connector abstraction: the only surface the engine uses to reach a Source of Truth.

Connectors are **read-only**. Each connector translates its backend's objects into the
normalized ``SotObject`` shape, so the engine, the checks and the scorer never learn
NetBox-specific (or Nautobot-, Infrahub-specific) details. NetBox is the first concrete
connector; others can be added without touching the engine.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar


class ConnectorError(Exception):
    """A connector could not read from its Source of Truth (auth, network, or API error).

    Connectors raise this instead of leaking a backend-specific exception (a pynetbox
    ``RequestError``, a ``requests`` timeout), so the engine and the interfaces handle one
    connector-agnostic error type.
    """


@dataclass(frozen=True, slots=True)
class SotObject:
    """A single Source-of-Truth object, normalized to a connector-agnostic shape.

    ``data`` holds the object's attributes as returned by the backend (possibly nested);
    ``get`` reads into it with a dotted path. ``tags`` and ``url`` are lifted out because the
    checks and the reports need them uniformly across backends.
    """

    object_type: str
    id: int | str
    display: str
    data: Mapping[str, Any] = field(default_factory=dict)
    tags: tuple[str, ...] = ()
    url: str | None = None

    def get(self, path: str) -> Any:
        """Return the value at a dotted ``path`` in ``data`` (e.g. ``"site.slug"``), else None."""
        current: Any = self.data
        for part in path.split("."):
            if isinstance(current, Mapping) and part in current:
                current = current[part]
            else:
                return None
        return current


class Connector(ABC):
    """Read-only interface to a Source of Truth.

    Subclasses set the ``name`` class attribute and implement ``fetch``.
    """

    #: Short connector identifier used in scopes and run metadata, e.g. ``"netbox"``.
    name: ClassVar[str]

    @abstractmethod
    def fetch(
        self, object_type: str, filters: Mapping[str, Any] | None = None
    ) -> Iterator[SotObject]:
        """Yield each object of ``object_type`` matching ``filters`` as a normalized SotObject.

        Implementations must handle backend pagination internally and must never mutate the
        Source of Truth.
        """
