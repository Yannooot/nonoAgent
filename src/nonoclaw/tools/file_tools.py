from __future__ import annotations

from nonoclaw.core.state import RuntimeState


def _error(exc: Exception) -> dict:
    return {"ok": False, "error": str(exc)}


def read_file(
    state: RuntimeState,
    file_path: str,
    offset: int = 0,
    limit: int = 2000,
) -> dict:
    try:
        if offset < 0 or limit < 0:
            raise ValueError("offset and limit must be non-negative")
        path = state.assert_workspace_path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"file not found: {file_path}")
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        return {
            "ok": True,
            "path": path.relative_to(state.workspace).as_posix(),
            "content": "".join(lines[offset : offset + limit]),
            "offset": offset,
            "limit": limit,
            "total_lines": len(lines),
        }
    except (OSError, ValueError) as exc:
        return _error(exc)


def write_file(state: RuntimeState, file_path: str, content: str) -> dict:
    try:
        path = state.assert_workspace_path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return {
            "ok": True,
            "path": path.relative_to(state.workspace).as_posix(),
            "chars": len(content),
        }
    except (OSError, ValueError) as exc:
        return _error(exc)


def edit_file(state: RuntimeState, file_path: str, old_text: str, new_text: str) -> dict:
    try:
        if not old_text:
            raise ValueError("old_text must not be empty")
        path = state.assert_workspace_path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"file not found: {file_path}")
        content = path.read_text(encoding="utf-8", errors="replace")
        matches = content.count(old_text)
        if matches != 1:
            raise ValueError(f"old_text must match exactly once; found {matches}")
        updated = content.replace(old_text, new_text, 1)
        path.write_text(updated, encoding="utf-8")
        return {
            "ok": True,
            "path": path.relative_to(state.workspace).as_posix(),
            "chars": len(updated),
        }
    except (OSError, ValueError) as exc:
        return _error(exc)
