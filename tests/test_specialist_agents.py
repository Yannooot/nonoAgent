from __future__ import annotations

import json
from pathlib import Path

from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool

from nonoclaw.agents import code_agent, search_agent
from nonoclaw.core.state import RuntimeState
from nonoclaw.prompts.stage4 import CODE_AGENT_PROMPT


class SearchModel:
    def __init__(self) -> None:
        self.calls = 0
        self.tool_names: set[str] = set()

    def bind_tools(self, tools):
        self.tool_names = {tool.name for tool in tools}
        return self

    def invoke(self, messages):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "WebSearchTool",
                        "args": {"query": "Amiya profile"},
                        "id": "search-1",
                        "type": "tool_call",
                    }
                ],
            )
        return AIMessage(content="Amiya research complete")


def test_search_agent_only_uses_web_search_and_dedupes_sources(monkeypatch) -> None:
    model = SearchModel()

    def fake_search(query: str, max_results: int = 5) -> dict:
        return {
            "ok": True,
            "query": query,
            "answer": "summary",
            "results": [
                {"title": "A", "url": "https://a.example", "content": "a", "score": 1.0},
                {"title": "A2", "url": "https://a.example", "content": "dup", "score": 0.8},
            ],
        }

    tool = StructuredTool.from_function(
        fake_search,
        name="WebSearchTool",
        description="Search",
    )
    monkeypatch.setattr(search_agent, "create_model", lambda: model)
    monkeypatch.setattr(search_agent, "build_web_search_tool", lambda: tool)

    result = search_agent.run_search_agent(
        {"task": "research Amiya", "research_notes": ""},
        "find a profile",
    )

    assert model.tool_names == {"WebSearchTool"}
    assert result["ok"] is True
    assert result["queries"] == ["Amiya profile"]
    assert [source["url"] for source in result["sources"]] == ["https://a.example"]


def test_search_agent_rejects_model_summary_when_web_search_fails(monkeypatch) -> None:
    model = SearchModel()

    def failed_search(query: str, max_results: int = 5) -> dict:
        return {"ok": False, "error": "missing TAVILY_API_KEY"}

    tool = StructuredTool.from_function(
        failed_search,
        name="WebSearchTool",
        description="Failed search",
    )
    monkeypatch.setattr(search_agent, "create_model", lambda: model)
    monkeypatch.setattr(search_agent, "build_web_search_tool", lambda: tool)

    result = search_agent.run_search_agent(
        {"task": "research Amiya", "research_notes": ""},
        "find reliable sources",
    )

    assert result["ok"] is False
    assert result["sources"] == []
    assert result["summary"] == "Search failed: missing TAVILY_API_KEY"


class CodeModel:
    def __init__(self) -> None:
        self.calls = 0
        self.tool_names: set[str] = set()
        self.messages = None

    def bind_tools(self, tools):
        self.tool_names = {tool.name for tool in tools}
        return self

    def invoke(self, messages):
        self.messages = messages
        self.calls += 1
        calls = {
            1: ("TodoUpdateTool", {"todo_id": "todo-1", "status": "in_progress"}),
            2: ("FileWriteTool", {"file_path": "amiya.html", "content": "<a href='https://a.example'>A</a>"}),
            3: ("TodoUpdateTool", {"todo_id": "todo-1", "status": "completed"}),
        }
        if self.calls in calls:
            name, args = calls[self.calls]
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": name, "args": args, "id": f"code-{self.calls}", "type": "tool_call"}
                ],
            )
        return AIMessage(content="implementation complete")


def test_code_agent_has_no_search_tool_and_updates_todos(
    monkeypatch, tmp_path: Path
) -> None:
    model = CodeModel()
    monkeypatch.setattr(code_agent, "create_model", lambda: model)
    state = {
        "task": "build page",
        "runtime": RuntimeState(tmp_path),
        "todos": [{"id": "todo-1", "content": "build", "status": "pending", "note": ""}],
        "research_notes": "Amiya notes",
        "sources": [{"title": "A", "url": "https://a.example", "content": "a", "score": 1.0}],
    }

    result = code_agent.run_code_agent(state, "create amiya.html", max_loops=4)

    assert "WebSearchTool" not in model.tool_names
    assert model.tool_names >= {
        "FileWriteTool",
        "BashTool",
        "TodoUpdateTool",
        "NotepadReadTool",
        "NotepadAppendTool",
    }
    assert 'status "in_progress"' in CODE_AGENT_PROMPT
    assert "NotepadAppendTool" in CODE_AGENT_PROMPT
    request = json.loads(str(model.messages[1].content))
    assert request["memory"]["working_memory"]["node"] == "codeAgent"
    assert result["todos"][0]["status"] == "completed"
    assert (tmp_path / "amiya.html").is_file()
