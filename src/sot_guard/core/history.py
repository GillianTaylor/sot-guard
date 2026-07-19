"""Persistence of audit runs — the foundation of trend and run-to-run comparison.

Each run is a timestamped JSON ``RunResult`` in a directory. The filename timestamp is
lexically sortable, so "latest" is simply the last file. Deliberately dependency-free: the
history is just files on disk, versionable or shippable as-is. Shared by the CLI, the CI gate
and the MCP server — all of which need results to survive between invocations.
"""

from __future__ import annotations

from pathlib import Path

from sot_guard.core.models import RunResult


class HistoryStore:
    """A directory of timestamped run results."""

    def __init__(self, directory: str | Path) -> None:
        self._dir = Path(directory)

    def save(self, result: RunResult) -> Path:
        """Persist a run and return the file it was written to."""
        self._dir.mkdir(parents=True, exist_ok=True)
        stamp = result.metadata.started_at.strftime("%Y%m%dT%H%M%S%f")
        path = self._dir / f"run-{stamp}.json"
        path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return path

    def list_runs(self) -> list[Path]:
        """Every stored run file, oldest first."""
        if not self._dir.is_dir():
            return []
        return sorted(self._dir.glob("run-*.json"))

    def load_all(self) -> list[RunResult]:
        """Every stored run, oldest first."""
        return [
            RunResult.model_validate_json(path.read_text(encoding="utf-8"))
            for path in self.list_runs()
        ]

    def latest(self) -> RunResult | None:
        """The most recent stored run, or None if the history is empty."""
        runs = self.list_runs()
        if not runs:
            return None
        return RunResult.model_validate_json(runs[-1].read_text(encoding="utf-8"))
