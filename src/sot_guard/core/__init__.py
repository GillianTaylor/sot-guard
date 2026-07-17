"""Core engine: rule/result models, YAML loading, evaluation and scoring.

Everything in this package is deterministic and performs no I/O against a Source of Truth —
connectors fetch the objects, the core decides whether they satisfy the rules and computes
the scores. Populated in Phase 1.
"""

from __future__ import annotations
