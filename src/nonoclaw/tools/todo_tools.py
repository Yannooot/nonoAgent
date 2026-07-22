from __future__ import annotations

from langchain_core.tools import StructuredTool

from nonoclaw.graph.state import TodoItem


TODO_STATUSES = {"pending", "in_progress", "completed", "blocked"}


def build_todo_write_tool() -> StructuredTool:
    def todo_write(
        plan_summary: str,
        todos: list[str],
        acceptance_criteria: list[str],
        verification_commands: list[str],
    ) -> dict:
        return {
            "plan_summary": plan_summary,
            "todos": todos,
            "acceptance_criteria": acceptance_criteria,
            "verification_commands": verification_commands,
        }

    return StructuredTool.from_function(
        todo_write,
        name="TodoWriteTool",
        description="Create or revise an ordered engineering plan and its verification.",
    )


def build_todo_update_tool(todos: list[TodoItem]) -> StructuredTool:
    def todo_update(todo_id: str, status: str, note: str = "") -> dict:
        if status not in TODO_STATUSES:
            return {"ok": False, "error": f"invalid todo status: {status}"}
        for todo in todos:
            if todo["id"] == todo_id:
                todo["status"] = status  # type: ignore[typeddict-item]
                todo["note"] = note
                return {"ok": True, "todo": todo.copy()}
        return {"ok": False, "error": f"unknown todo: {todo_id}"}

    return StructuredTool.from_function(
        todo_update,
        name="TodoUpdateTool",
        description="Update one todo status and optional note.",
    )
