"""Source-of-Truth connectors.

The core engine reaches a Source of Truth only through the abstract connector interface, so
NetBox (the first backend) can later be joined by Nautobot and Infrahub without touching the
engine. The abstraction lands in Phase 1.
"""

from __future__ import annotations
