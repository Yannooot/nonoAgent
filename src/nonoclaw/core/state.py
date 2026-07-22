from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


class WorkspacePathError(ValueError):
    """Raised when a path escapes the active workspace."""


@dataclass
class RuntimeState:
    workspace: Path

    def __post_init__(self) -> None:
        self.workspace = Path(self.workspace).expanduser().resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)

    def assert_workspace_path(self, path: str | Path) -> Path:
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = self.workspace / candidate
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self.workspace)
        except ValueError as exc:
            raise WorkspacePathError(f"path escapes workspace: {path}") from exc
        return resolved
