from __future__ import annotations

from pathlib import Path

from nonoclaw.core.state import RuntimeState
from nonoclaw.graph.memory import (
    build_layered_memory,
    persist_history_summary,
    read_history_summary,
)
from nonoclaw.tools.notepad_tool import append_notepad, read_notepad


def test_notepad_and_history_are_persisted_in_workspace(tmp_path: Path) -> None:
    runtime = RuntimeState(tmp_path)

    first = append_notepad(runtime, "Key Files", "- app.py")
    second = append_notepad(runtime, "Decisions", "- Keep routes small")
    notepad = read_notepad(runtime)
    persisted = persist_history_summary(runtime, "Authentication is complete.")
    history = read_history_summary(runtime)

    assert first["ok"] is True
    assert second["ok"] is True
    assert persisted["ok"] is True
    assert notepad["exists"] is True
    assert "## Key Files" in notepad["content"]
    assert "## Decisions" in notepad["content"]
    assert history["exists"] is True
    assert "Authentication is complete." in history["content"]
    assert (tmp_path / "NOTEPAD.md").is_file()
    assert (tmp_path / "HISTORY_SUMMARY.md").is_file()


def test_layered_memory_trims_large_and_repeated_state(tmp_path: Path) -> None:
    runtime = RuntimeState(tmp_path)
    append_notepad(runtime, "Key Files", "- app.py")
    persist_history_summary(runtime, "Previous compressed history")
    state = {
        "runtime": runtime,
        "task": "build admin",
        "plan_summary": "implement auth",
        "todos": [],
        "acceptance_criteria": ["tests pass"],
        "verification_commands": ["python -m pytest -q"],
        "research_notes": "r" * 2000,
        "sources": [
            {
                "title": "Official",
                "url": "https://example.com",
                "content": "discard this long source body",
                "score": 1.0,
            }
        ],
        "agent_handoffs": [
            {
                "from_agent": "planner",
                "to_agent": "codeAgent",
                "instruction": f"step {index}",
                "result": "done",
            }
            for index in range(8)
        ],
        "compression_events": [
            {
                "before_tokens": index + 100,
                "after_tokens": index + 10,
                "removed_messages": index,
            }
            for index in range(5)
        ],
    }

    memory = build_layered_memory(state, node="planner")
    working = memory["working_memory"]
    history = memory["history_summary_store"]

    assert memory["rules"]["scope"] == "workspace"
    assert working["node"] == "planner"
    assert len(working["research_notes"]) <= 1600
    assert working["research_notes"].endswith("...")
    assert [item["instruction"] for item in working["agent_handoffs"]] == [
        "step 2",
        "step 3",
        "step 4",
        "step 5",
        "step 6",
        "step 7",
    ]
    assert working["sources"] == [
        {"title": "Official", "url": "https://example.com"}
    ]
    assert [item["before_tokens"] for item in history["compression_events"]] == [
        102,
        103,
        104,
    ]
    assert "app.py" in history["notepad"]
    assert "Previous compressed history" in history["history_summary"]
