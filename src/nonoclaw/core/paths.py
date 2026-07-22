from __future__ import annotations

from datetime import datetime
from pathlib import Path
from uuid import uuid4


def create_default_workspace(root: Path | None = None) -> Path:
    base = (root or Path.cwd()) / ".nonoclaw" / "workspaces"
    suffix = uuid4().hex[:6]
    name = f"workspace-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{suffix}"
    workspace = (base / name).resolve()
    workspace.mkdir(parents=True, exist_ok=False)
    return workspace
