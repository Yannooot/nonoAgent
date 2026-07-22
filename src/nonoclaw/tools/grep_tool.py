from __future__ import annotations

import re
from pathlib import Path

from nonoclaw.core.state import RuntimeState


def grep(
    state: RuntimeState,
    pattern: str,
    path: str = ".",
    glob: str = "*",
    head_limit: int = 100,
    ignore_case: bool = False,
) -> dict:
    try:
        if head_limit <= 0:
            raise ValueError("head_limit must be positive")
        root = state.assert_workspace_path(path)
        if not root.exists():
            raise FileNotFoundError(f"path not found: {path}")
        expression = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
        candidates = [root] if root.is_file() else root.rglob(glob)
        matches: list[dict] = []
        for candidate in candidates:
            if not isinstance(candidate, Path) or not candidate.is_file():
                continue
            text = candidate.read_text(encoding="utf-8", errors="replace")
            for line_number, line in enumerate(text.splitlines(), start=1):
                if expression.search(line):
                    matches.append(
                        {
                            "path": candidate.relative_to(state.workspace).as_posix(),
                            "line": line_number,
                            "text": line,
                        }
                    )
                    if len(matches) >= head_limit:
                        return {"ok": True, "matches": matches, "truncated": True}
        return {"ok": True, "matches": matches, "truncated": False}
    except (OSError, ValueError, re.error) as exc:
        return {"ok": False, "error": str(exc), "matches": []}
