from __future__ import annotations

from datetime import datetime

from nonoclaw.core.state import RuntimeState


NOTEPAD_FILE = "NOTEPAD.md"
NOTEPAD_HEADER = "# NonoClaw Notepad\n"


def read_notepad(state: RuntimeState) -> dict:
    try:
        path = state.assert_workspace_path(NOTEPAD_FILE)
        exists = path.is_file()
        return {
            "ok": True,
            "path": NOTEPAD_FILE,
            "exists": exists,
            "content": path.read_text(encoding="utf-8", errors="replace")
            if exists
            else "",
        }
    except (OSError, ValueError) as exc:
        return {
            "ok": False,
            "path": NOTEPAD_FILE,
            "exists": False,
            "content": "",
            "error": str(exc),
        }


def append_notepad(state: RuntimeState, heading: str, content: str) -> dict:
    heading = heading.strip()
    content = content.strip()
    if not heading or not content:
        return {
            "ok": False,
            "path": NOTEPAD_FILE,
            "error": "heading and content must not be empty",
        }
    try:
        path = state.assert_workspace_path(NOTEPAD_FILE)
        existing = (
            path.read_text(encoding="utf-8", errors="replace")
            if path.is_file()
            else NOTEPAD_HEADER
        )
        timestamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
        entry = f"\n## {heading}\n\n_Recorded: {timestamp}_\n\n{content}\n"
        updated = existing.rstrip() + "\n" + entry
        path.write_text(updated, encoding="utf-8")
        return {
            "ok": True,
            "path": NOTEPAD_FILE,
            "heading": heading,
            "lines": len(updated.splitlines()),
        }
    except (OSError, ValueError) as exc:
        return {"ok": False, "path": NOTEPAD_FILE, "error": str(exc)}
