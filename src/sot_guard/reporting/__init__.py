"""Renderers for run results: rich console tables, Markdown and JSON exports.

Renderers are pure functions of a ``RunResult`` — they never re-query the Source of Truth.
"""

from __future__ import annotations

from sot_guard.reporting.render import render_console, render_trend, to_json, to_markdown

__all__ = ["render_console", "render_trend", "to_json", "to_markdown"]
