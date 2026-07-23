from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

from nonoclaw.core.state import RuntimeState
from nonoclaw.tools.notepad_tool import NOTEPAD_FILE, read_notepad


HISTORY_SUMMARY_FILE = "HISTORY_SUMMARY.md"
RULES_LAYER = {
    "scope": "workspace",
    "storage": "internal",
    "rules": [
        "Work inside the current workspace only.",
        "Use paths relative to the workspace; do not prefix paths with workspace/.",
        "Keep durable task context outside the raw messages transcript when possible.",
        (
            "Treat TODO.md as working plan state, NOTEPAD.md as durable notes, "
            "and HISTORY_SUMMARY.md as compressed history."
        ),
        (
            "Do not expose memory write tools to agents; layered memory is "
            "assembled by the runtime."
        ),
    ],
}


def _short_text(value: Any, limit: int) -> str:
    text = str(value or "")
    if len(text) <= limit:
        return text
    if limit <= 3:
        return "." * limit
    return text[: limit - 3] + "..."


def _trim_handoffs(handoffs: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    recent = list(handoffs)[-6:]
    return [
        {
            "from_agent": _short_text(item.get("from_agent", ""), 80),
            "to_agent": _short_text(item.get("to_agent", ""), 80),
            "instruction": _short_text(item.get("instruction", ""), 600),
            "result": _short_text(item.get("result", ""), 800),
        }
        for item in recent
    ]


def read_history_summary(state: RuntimeState) -> dict:
    try:
        path = state.assert_workspace_path(HISTORY_SUMMARY_FILE)
        exists = path.is_file()
        return {
            "ok": True,
            "path": HISTORY_SUMMARY_FILE,
            "exists": exists,
            "content": path.read_text(encoding="utf-8", errors="replace")
            if exists
            else "",
        }
    except (OSError, ValueError) as exc:
        return {
            "ok": False,
            "path": HISTORY_SUMMARY_FILE,
            "exists": False,
            "content": "",
            "error": str(exc),
        }


def persist_history_summary(state: RuntimeState, summary: str) -> dict:
    summary = summary.strip()
    if not summary:
        return {
            "ok": False,
            "path": HISTORY_SUMMARY_FILE,
            "error": "summary must not be empty",
        }
    try:
        path = state.assert_workspace_path(HISTORY_SUMMARY_FILE)
        content = f"# NonoClaw History Summary\n\n{summary}\n"
        path.write_text(content, encoding="utf-8")
        return {
            "ok": True,
            "path": HISTORY_SUMMARY_FILE,
            "chars": len(content),
        }
    except (OSError, ValueError) as exc:
        return {"ok": False, "path": HISTORY_SUMMARY_FILE, "error": str(exc)}


def build_layered_memory(
    state: Mapping[str, Any],
    *,
    node: str = "graph",
) -> dict[str, Any]:
    runtime = state["runtime"]
    notepad = read_notepad(runtime)
    history = read_history_summary(runtime)
    sources = [
        {
            "title": _short_text(source.get("title", ""), 240),
            "url": _short_text(source.get("url", ""), 600),
        }
        for source in state.get("sources", [])
        if isinstance(source, Mapping)
    ]
    working_memory = {
        "node": node,
        "task": _short_text(state.get("task", ""), 1800),
        "session_id": state.get("session_id", ""),
        "session_turn": state.get("session_turn", 0),
        "plan_summary": _short_text(state.get("plan_summary", ""), 1600),
        "todos": list(state.get("todos", [])),
        "acceptance_criteria": list(state.get("acceptance_criteria", [])),
        "verification_commands": list(state.get("verification_commands", [])),
        "research_notes": _short_text(state.get("research_notes", ""), 1600),
        "sources": sources,
        "agent_handoffs": _trim_handoffs(state.get("agent_handoffs", [])),
        "code_agent_summary": _short_text(
            state.get("code_agent_summary", ""), 1000
        ),
        "verifier_summary": _short_text(
            state.get("verifier_reason", state.get("verifier_summary", "")),
            1000,
        ),
        "last_error": _short_text(state.get("last_error", ""), 1400),
        "attempts": state.get("attempts", 0),
        "max_attempts": state.get("max_attempts", 3),
    }
    history_summary_store = {
        "history_path": HISTORY_SUMMARY_FILE,
        "history_exists": bool(history.get("exists")),
        "history_summary": _short_text(history.get("content", ""), 2200),
        "notepad_path": NOTEPAD_FILE,
        "notepad_exists": bool(notepad.get("exists")),
        "notepad": _short_text(notepad.get("content", ""), 1800),
        "context_summary": _short_text(state.get("context_summary", ""), 1600),
        "compression_events": list(state.get("compression_events", []))[-3:],
    }
    return {
        "rules": dict(RULES_LAYER),
        "working_memory": working_memory,
        "history_summary_store": history_summary_store,
    }


def format_layered_memory_for_prompt(memory: Mapping[str, Any]) -> str:
    return json.dumps(memory, ensure_ascii=False, default=str)


def memory_event(memory: Mapping[str, Any], *, node: str) -> dict[str, Any]:
    return {"type": "memory", "node": node, "memory": dict(memory)}
