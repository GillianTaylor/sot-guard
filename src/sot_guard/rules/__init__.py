"""Built-in check implementations and the check registry.

Checks are deterministic functions (v1: ``regex``, ``required_field``, ``required_tags``,
``unique``, ``attribute_coherence``, ``custom``) that map a fetched object and rule parameters
to zero or more findings. Populated in Phase 1.
"""

from __future__ import annotations
