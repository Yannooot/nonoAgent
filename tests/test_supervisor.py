from __future__ import annotations

from pathlib import Path

from langchain_core.messages import AIMessage

from nonoclaw.core.state import RuntimeState
from nonoclaw.graph import nodes


class SupervisorModel:
    def __init__(self) -> None:
        self.calls = 0
        self.tool_names: set[str] = set()

    def bind_tools(self, tools):
        self.tool_names = {tool.name for tool in tools}
        return self

    def invoke(self, messages):
        self.calls += 1
        tool_calls = {
            1: (
                "TodoWriteTool",
                {
                    "plan_summary": "Research then build",
                    "todos": ["research", "build page"],
                    "acceptance_criteria": ["two source links"],
                    "verification_commands": ["python -c \"print('verified')\""],
                },
            ),
            2: ("CallSearchAgentTool", {"instruction": "research Amiya"}),
            3: ("CallCodeAgentTool", {"instruction": "build HTML from research"}),
        }
        if self.calls in tool_calls:
            name, args = tool_calls[self.calls]
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": name, "args": args, "id": f"supervisor-{self.calls}", "type": "tool_call"}
                ],
            )
        return AIMessage(content="supervision complete")


def test_supervisor_delegates_search_then_code_and_merges_state(
    monkeypatch, tmp_path: Path
) -> None:
    model = SupervisorModel()
    calls: list[str] = []

    def fake_search(state, instruction, **kwargs):
        calls.append("searchAgent")
        return {
            "ok": True,
            "summary": "Amiya research",
            "queries": ["Amiya"],
            "sources": [
                {"title": "A", "url": "https://a.example", "content": "a", "score": 1.0},
                {"title": "A dup", "url": "https://a.example", "content": "dup", "score": 0.8},
            ],
            "messages": [],
        }

    def fake_code(state, instruction, **kwargs):
        calls.append("codeAgent")
        todos = [todo.copy() for todo in state["todos"]]
        for todo in todos:
            todo["status"] = "completed"
        return {"ok": True, "summary": "HTML created", "todos": todos, "messages": []}

    monkeypatch.setattr(nodes, "create_model", lambda: model)
    monkeypatch.setattr(nodes, "run_search_agent", fake_search)
    monkeypatch.setattr(nodes, "run_code_agent", fake_code)

    result = nodes.planner_node(
        {"task": "research and build", "runtime": RuntimeState(tmp_path), "todos": []}
    )

    assert model.tool_names == {
        "TodoWriteTool",
        "CallSearchAgentTool",
        "CallCodeAgentTool",
    }
    assert calls == ["searchAgent", "codeAgent"]
    assert [item["to_agent"] for item in result["agent_handoffs"]] == [
        "searchAgent",
        "codeAgent",
    ]
    assert [source["url"] for source in result["sources"]] == ["https://a.example"]
    assert result["research_notes"] == "Amiya research"
    assert result["code_agent_summary"] == "HTML created"
    assert all(todo["status"] == "completed" for todo in result["todos"])


def test_supervisor_blocks_code_handoff_after_failed_search(
    monkeypatch, tmp_path: Path
) -> None:
    model = SupervisorModel()
    code_called = False

    def failed_search(state, instruction, **kwargs):
        return {
            "ok": False,
            "summary": "Search failed: missing TAVILY_API_KEY",
            "sources": [],
            "messages": [],
        }

    def fake_code(state, instruction, **kwargs):
        nonlocal code_called
        code_called = True
        return {"ok": True, "summary": "should not run", "messages": []}

    monkeypatch.setattr(nodes, "create_model", lambda: model)
    monkeypatch.setattr(nodes, "run_search_agent", failed_search)
    monkeypatch.setattr(nodes, "run_code_agent", fake_code)

    result = nodes.planner_node(
        {"task": "research and build", "runtime": RuntimeState(tmp_path), "todos": []}
    )

    assert code_called is False
    assert result["sources"] == []
    assert result["code_agent_summary"] == "codeAgent blocked: no successful web sources."


def test_supervisor_todo_write_accepts_existing_todo_records(tmp_path: Path) -> None:
    existing = {
        "id": "todo-1",
        "content": "research",
        "status": "completed",
        "note": "done",
    }
    working = {
        "task": "continue",
        "runtime": RuntimeState(tmp_path),
        "todos": [existing],
    }
    todo_tool = nodes._build_supervisor_tools(working)[0]

    result = todo_tool.invoke(
        {
            "plan_summary": "continue",
            "todos": [existing, "build page"],
            "acceptance_criteria": ["page exists"],
            "verification_commands": [],
        }
    )

    assert result["ok"] is True
    assert result["todos"][0] == existing
