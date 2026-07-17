"""Renderers for run results: rich console tables, Markdown and JSON exports.

Renderers are pure functions of a ``RunResult`` — they never re-query the Source of Truth.
Populated in Phase 1.
"""

from __future__ import annotations
