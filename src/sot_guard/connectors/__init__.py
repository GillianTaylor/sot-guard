"""Source-of-Truth connectors.

The core engine reaches a Source of Truth only through the abstract connector interface, so
NetBox (the first backend) can later be joined by Nautobot and Infrahub without touching the
engine.
"""

from __future__ import annotations

from sot_guard.connectors.base import Connector, ConnectorError, SotObject
from sot_guard.connectors.memory import InMemoryConnector

__all__ = ["Connector", "ConnectorError", "InMemoryConnector", "SotObject"]
