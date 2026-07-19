"""Read-only MCP server exposing SoT Guard's audit logic (Phase 3).

A thin FastMCP adapter over the core engine: it never adds behaviour, it exposes the same
deterministic audit through the Model Context Protocol so an assistant can run and reason about
data-quality checks. ``explain_finding`` is factual — it reads static metadata, never an LLM.

Requires the ``mcp`` extra (``pip install 'sot-guard[mcp]'``).
"""

from __future__ import annotations
