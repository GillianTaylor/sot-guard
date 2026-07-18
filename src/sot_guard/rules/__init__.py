"""Built-in check implementations and the check registry.

Checks are deterministic functions (v1: ``regex``, ``required_field``, ``required_tags``,
``unique``, ``attribute_coherence``, ``custom``) that map a rule's in-scope objects to zero or
more findings. Importing this package registers every built-in check.
"""

from __future__ import annotations

from sot_guard.rules.checks import CheckFn, get_check, run_rule
from sot_guard.rules.loader import RuleLoadError, load_suite, load_suites

__all__ = [
    "CheckFn",
    "RuleLoadError",
    "get_check",
    "load_suite",
    "load_suites",
    "run_rule",
]
