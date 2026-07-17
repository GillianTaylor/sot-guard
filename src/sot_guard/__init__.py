"""SoT Guard — data-quality & compliance engine for network Sources of Truth.

A deterministic, read-only auditing engine that scores the quality of the data held in a
network Source of Truth (NetBox first). The engine is a pure Python library; the CLI, CI mode
and MCP server are thin adapters on top of it.

This module is the single source of truth for the package version (read by hatchling at
build time — see ``[tool.hatch.version]`` in ``pyproject.toml``).
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "0.1.0.dev0"
