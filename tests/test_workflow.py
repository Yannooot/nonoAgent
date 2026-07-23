from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from langchain_core.messages import AIMessage

from nonoclaw.core.state import RuntimeState
from nonoclaw.graph import nodes
from nonoclaw.graph.workflow import build_workflow


class WorkflowModel:
    def __init__(self) -> None:
        self.role = ""
        self.supervisor_calls = 0

    def bind_tools(self, tools):
        names = {tool.name for tool in tools}
        if names == {
            "TodoWriteTool",
            "CallSearchAgentTool",
            "CallCodeAgentTool",
        }:
            self.role = "supervisor"
        else:
            self.role = "verifier"
        return self

    def invoke(self, messages):
        if self.role == "supervisor":
            self.supervisor_calls += 1
            command = subprocess.list2cmdline([sys.executable, "-c", "print('ok')"])
            calls = {
                1: (
                    "TodoWriteTool",
                    {
                        "plan_summary": "Research then create a file",
                        "todos": ["research", "create result.txt"],
                        "acceptance_criteria": ["command passes"],
                        "verification_commands": [command],
                    },
                ),
                2: ("CallSearchAgentTool", {"instruction": "research input"}),
                3: ("CallCodeAgentTool", {"instruction": "create result.txt"}),
            }
            if self.supervisor_calls in calls:
                name, args = calls[self.supervisor_calls]
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": name,
                            "args": args,
                            "id": f"supervisor-{self.supervisor_calls}",
                            "type": "tool_call",
                        }
                    ],
                )
            return AIMessage(content="supervision complete")
        return AIMessage(
            content=(
                '{"passed": true, "reason": "verified", "checks": [], '
                '"recommended_next_instruction": ""}'
            )
        )


def test_fake_model_runs_complete_workflow(monkeypatch, tmp_path: Path) -> None:
    model = WorkflowModel()
    handoff_calls: list[str] = []

    def fake_search(state, instruction, **kwargs):
        handoff_calls.append("searchAgent")
        return {
            "ok": True,
            "summary": "research complete",
            "sources": [{"title": "source", "url": "https://example.com"}],
            "messages": [],
        }

    def fake_code(state, instruction, **kwargs):
        handoff_calls.append("codeAgent")
        (state["runtime"].workspace / "result.txt").write_text(
            "done", encoding="utf-8"
        )
        todos = [dict(todo, status="completed") for todo in state["todos"]]
        return {"ok": True, "summary": "file created", "todos": todos, "messages": []}

    monkeypatch.setattr(nodes, "create_model", lambda: model)
    monkeypatch.setattr(nodes, "run_search_agent", fake_search)
    monkeypatch.setattr(nodes, "run_code_agent", fake_code)
    graph = build_workflow()

    updates = list(
        graph.stream(
            {
                "task": "create a file",
                "runtime": RuntimeState(tmp_path),
                "messages": [],
                "attempts": 0,
                "max_attempts": 3,
                "max_loops": 10,
            },
            stream_mode="updates",
        )
    )

    assert [next(iter(update)) for update in updates] == [
        "planner",
        "context_monitor",
        "verifier",
        "context_monitor",
        "final",
    ]
    assert handoff_calls == ["searchAgent", "codeAgent"]
    assert [
        item["to_agent"] for item in updates[0]["planner"]["agent_handoffs"]
    ] == ["searchAgent", "codeAgent"]
    assert updates[-1]["final"]["passed"] is True
    assert updates[-1]["final"]["final_answer"].startswith("Task completed")
    assert (tmp_path / "result.txt").read_text(encoding="utf-8") == "done"


class RetryWorkflowModel:
    def __init__(self) -> None:
        self.role = ""
        self.planner_calls = 0
        self.supervisor_step = 0

    def bind_tools(self, tools):
        names = {tool.name for tool in tools}
        if names == {
            "TodoWriteTool",
            "CallSearchAgentTool",
            "CallCodeAgentTool",
        }:
            self.role = "supervisor"
            self.supervisor_step = 0
        else:
            self.role = "verifier"
        return self

    def invoke(self, messages):
        if self.role == "supervisor":
            self.supervisor_step += 1
            if self.supervisor_step > 1:
                return AIMessage(content="supervision stopped")
            self.planner_calls += 1
            command = subprocess.list2cmdline([sys.executable, "-c", "print('ok')"])
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "TodoWriteTool",
                        "args": {
                            "plan_summary": f"attempt {self.planner_calls}",
                            "todos": ["try the task"],
                            "acceptance_criteria": ["verifier passes"],
                            "verification_commands": [command],
                        },
                        "id": f"plan-{self.planner_calls}",
                        "type": "tool_call",
                    }
                ],
            )
        return AIMessage(
            content=(
                '{"passed": false, "reason": "still wrong", "checks": [], '
                '"recommended_next_instruction": "revise it"}'
            )
        )


def test_workflow_replans_and_stops_at_max_attempts(monkeypatch, tmp_path: Path) -> None:
    model = RetryWorkflowModel()
    monkeypatch.setattr(nodes, "create_model", lambda: model)
    graph = build_workflow()

    updates = list(
        graph.stream(
            {
                "task": "retry task",
                "runtime": RuntimeState(tmp_path),
                "messages": [],
                "attempts": 0,
                "max_attempts": 2,
                "max_loops": 2,
            },
            stream_mode="updates",
        )
    )

    assert [next(iter(update)) for update in updates] == [
        "planner",
        "context_monitor",
        "verifier",
        "context_monitor",
        "planner",
        "context_monitor",
        "verifier",
        "context_monitor",
        "final",
    ]
    assert model.planner_calls == 2
    assert updates[-1]["final"]["passed"] is False
    assert updates[-1]["final"]["final_answer"].startswith("Task failed after 2")


def test_workflow_low_limit_routes_through_compressor(
    monkeypatch, tmp_path: Path
) -> None:
    model = WorkflowModel()

    def fake_search(state, instruction, **kwargs):
        return {
            "ok": True,
            "summary": "research complete",
            "sources": [{"title": "source", "url": "https://example.com"}],
            "messages": [],
        }

    def fake_code(state, instruction, **kwargs):
        (state["runtime"].workspace / "result.txt").write_text(
            "done", encoding="utf-8"
        )
        todos = [dict(todo, status="completed") for todo in state["todos"]]
        return {"ok": True, "summary": "file created", "todos": todos, "messages": []}

    monkeypatch.setattr(nodes, "create_model", lambda: model)
    monkeypatch.setattr(nodes, "run_search_agent", fake_search)
    monkeypatch.setattr(nodes, "run_code_agent", fake_code)

    updates = list(
        build_workflow().stream(
            {
                "task": "create a file",
                "runtime": RuntimeState(tmp_path),
                "messages": [],
                "attempts": 0,
                "max_attempts": 3,
                "max_loops": 10,
                "context_token_limit": 1,
            },
            stream_mode="updates",
        )
    )

    assert [next(iter(update)) for update in updates] == [
        "planner",
        "context_monitor",
        "context_compressor",
        "verifier",
        "context_monitor",
        "final",
    ]
    compressed = updates[2]["context_compressor"]
    assert compressed["compression_events"][-1]["fallback"] is True
    assert len(compressed["messages"]) == 2
    assert (tmp_path / "HISTORY_SUMMARY.md").is_file()
