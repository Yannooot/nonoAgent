from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from nonoclaw.core.state import RuntimeState
from nonoclaw.tools.bash_tool import run_bash
from nonoclaw.tools.file_tools import edit_file, read_file, write_file
from nonoclaw.tools.grep_tool import grep
from nonoclaw.tools.registry import build_read_only_tools, build_tools
from nonoclaw.tools.todo_tools import build_todo_update_tool


def test_file_tools_are_scoped_and_edit_unique_text(tmp_path: Path) -> None:
    state = RuntimeState(tmp_path)

    written = write_file(state, "notes/example.txt", "alpha\nbeta\n")
    assert written["ok"] is True
    assert read_file(state, "notes/example.txt", offset=1, limit=1)["content"] == "beta\n"

    edited = edit_file(state, "notes/example.txt", "beta", "gamma")
    assert edited["ok"] is True
    assert (tmp_path / "notes" / "example.txt").read_text(encoding="utf-8") == "alpha\ngamma\n"

    duplicate = write_file(state, "duplicate.txt", "same same")
    assert duplicate["ok"] is True
    assert edit_file(state, "duplicate.txt", "same", "changed")["ok"] is False

    escaped = write_file(state, "../outside.txt", "forbidden")
    assert escaped["ok"] is False
    assert not (tmp_path.parent / "outside.txt").exists()


def test_grep_returns_structured_matches(tmp_path: Path) -> None:
    state = RuntimeState(tmp_path)
    write_file(state, "src/a.py", "Alpha\nneedle here\n")
    write_file(state, "src/b.txt", "NEEDLE there\n")

    result = grep(state, "needle", path="src", glob="*.py", head_limit=10)
    assert result["ok"] is True
    assert result["matches"] == [
        {"path": "src/a.py", "line": 2, "text": "needle here"}
    ]

    insensitive = grep(state, "needle", path="src", ignore_case=True)
    assert {item["path"] for item in insensitive["matches"]} == {"src/a.py", "src/b.txt"}


def test_bash_runs_in_workspace_and_times_out(tmp_path: Path) -> None:
    state = RuntimeState(tmp_path)
    cwd_command = subprocess.list2cmdline(
        [sys.executable, "-c", "from pathlib import Path; print(Path.cwd().name)"]
    )
    result = run_bash(state, cwd_command, timeout_seconds=5)
    assert result["ok"] is True
    assert result["stdout"].strip() == tmp_path.name

    encoding_command = subprocess.list2cmdline(
        [sys.executable, "-c", "import os; print(os.environ.get('PYTHONIOENCODING'))"]
    )
    encoding_result = run_bash(state, encoding_command, timeout_seconds=5)
    assert encoding_result["stdout"].strip() == "utf-8"

    sleep_command = subprocess.list2cmdline(
        [sys.executable, "-c", "import time; time.sleep(1)"]
    )
    timed_out = run_bash(state, sleep_command, timeout_seconds=0.05)
    assert timed_out["ok"] is False
    assert timed_out["timed_out"] is True


def test_registry_exposes_stage_one_tools(tmp_path: Path) -> None:
    tools = build_tools(RuntimeState(tmp_path))
    assert [tool.name for tool in tools] == [
        "FileReadTool",
        "FileWriteTool",
        "FileEditTool",
        "GrepTool",
        "BashTool",
        "NotepadReadTool",
        "NotepadAppendTool",
    ]


def test_todo_update_tool_changes_one_known_todo() -> None:
    todos = [
        {"id": "todo-1", "content": "write tests", "status": "pending", "note": ""}
    ]
    tool = build_todo_update_tool(todos)

    result = tool.invoke(
        {"todo_id": "todo-1", "status": "completed", "note": "pytest passed"}
    )

    assert result["ok"] is True
    assert todos[0]["status"] == "completed"
    assert todos[0]["note"] == "pytest passed"
    assert tool.invoke({"todo_id": "missing", "status": "completed"})["ok"] is False


def test_verifier_bash_rejects_commands_outside_plan(tmp_path: Path) -> None:
    command = subprocess.list2cmdline([sys.executable, "-c", "print('allowed')"])
    tools = build_read_only_tools(RuntimeState(tmp_path), allowed_commands=[command])
    bash = next(tool for tool in tools if tool.name == "BashTool")

    allowed = bash.invoke({"command": command})
    rejected = bash.invoke({"command": "dir /s"})

    assert allowed["ok"] is True
    assert allowed["stdout"].strip() == "allowed"
    assert rejected == {
        "ok": False,
        "command": "dir /s",
        "error": "command is not in verification_commands",
        "timed_out": False,
    }
