from __future__ import annotations

import json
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
        self.actor_calls = 0

    def bind_tools(self, tools):
        names = {tool.name for tool in tools}
        if names == {"TodoWriteTool"}:
            self.role = "planner"
        elif "FileWriteTool" in names:
            self.role = "actor"
        else:
            self.role = "verifier"
        return self

    def invoke(self, messages):
        if self.role == "planner":
            command = subprocess.list2cmdline([sys.executable, "-c", "print('ok')"])
            return AIMessage(
                content=json.dumps(
                    {
                        "plan_summary": "Create a file",
                        "todos": ["create result.txt"],
                        "acceptance_criteria": ["command passes"],
                        "verification_commands": [command],
                    }
                )
            )
        if self.role == "actor":
            self.actor_calls += 1
            if self.actor_calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "FileWriteTool",
                            "args": {"file_path": "result.txt", "content": "done"},
                            "id": "write-1",
                            "type": "tool_call",
                        }
                    ],
                )
            return AIMessage(content="actor complete")
        return AIMessage(
            content=(
                '{"passed": true, "reason": "verified", "checks": [], '
                '"recommended_next_instruction": ""}'
            )
        )


def test_fake_model_runs_complete_workflow(monkeypatch, tmp_path: Path) -> None:
    model = WorkflowModel()
    monkeypatch.setattr(nodes, "create_model", lambda: model)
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
        "actor",
        "verifier",
        "final",
    ]
    assert updates[-1]["final"]["passed"] is True
    assert updates[-1]["final"]["final_answer"].startswith("Task completed")
    assert (tmp_path / "result.txt").read_text(encoding="utf-8") == "done"


class RetryWorkflowModel:
    def __init__(self) -> None:
        self.role = ""
        self.planner_calls = 0

    def bind_tools(self, tools):
        names = {tool.name for tool in tools}
        if names == {"TodoWriteTool"}:
            self.role = "planner"
        elif "FileWriteTool" in names:
            self.role = "actor"
        else:
            self.role = "verifier"
        return self

    def invoke(self, messages):
        if self.role == "planner":
            self.planner_calls += 1
            command = subprocess.list2cmdline([sys.executable, "-c", "print('ok')"])
            return AIMessage(
                content=json.dumps(
                    {
                        "plan_summary": f"attempt {self.planner_calls}",
                        "todos": ["try the task"],
                        "acceptance_criteria": ["verifier passes"],
                        "verification_commands": [command],
                    }
                )
            )
        if self.role == "actor":
            return AIMessage(content="actor stopped")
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
        "actor",
        "verifier",
        "planner",
        "actor",
        "verifier",
        "final",
    ]
    assert model.planner_calls == 2
    assert updates[-1]["final"]["passed"] is False
    assert updates[-1]["final"]["final_answer"].startswith("Task failed after 2")
