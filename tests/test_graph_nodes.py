from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from nonoclaw.core.state import RuntimeState
from nonoclaw.graph import nodes
from nonoclaw.prompts.stage3 import SUPERVISOR_PROMPT


class JsonModel:
    def __init__(self, content: str) -> None:
        self.content = content
        self.messages = None
        self.tool_names: set[str] = set()

    def bind_tools(self, tools):
        self.tool_names = {tool.name for tool in tools}
        return self

    def invoke(self, messages):
        self.messages = messages
        return AIMessage(content=self.content)


def test_planner_parses_fenced_json_and_revises_failed_plan(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model = JsonModel(
        """```json
        {
          "plan_summary": "Fix the implementation",
          "todos": ["write tests", "fix code"],
          "acceptance_criteria": ["tests pass"],
          "verification_commands": ["python -m pytest -q"]
        }
        ```"""
    )
    monkeypatch.setattr(nodes, "create_model", lambda: model)
    state = {
        "task": "fix it",
        "runtime": RuntimeState(tmp_path),
        "todos": [
            {
                "id": "todo-1",
                "content": "write tests",
                "status": "completed",
                "note": "tests written",
            }
        ],
        "last_error": "one test failed",
    }

    result = nodes.planner_node(state)

    assert model.tool_names == {
        "TodoWriteTool",
        "CallSearchAgentTool",
        "CallCodeAgentTool",
    }
    assert result["plan_summary"] == "Fix the implementation"
    assert [todo["id"] for todo in result["todos"]] == ["todo-1", "todo-2"]
    assert result["todos"][0]["status"] == "completed"
    assert result["todos"][0]["note"] == "tests written"
    assert result["verification_commands"] == ["python -m pytest -q"]
    assert "one test failed" in str(model.messages[1].content)
    request = json.loads(str(model.messages[1].content))
    assert request["runtime"]["workspace"] == str(tmp_path.resolve())
    assert request["memory"]["working_memory"]["node"] == "planner"
    assert "never use cd" in SUPERVISOR_PROMPT


def test_planner_replaces_direct_test_script_verification(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model = JsonModel(
        """{
          "plan_summary": "TDD task",
          "todos": ["write tests", "implement", "run demo"],
          "acceptance_criteria": ["pytest passes", "demo runs"],
          "verification_commands": ["python test_game_of_life.py", "python demo.py"]
        }"""
    )
    monkeypatch.setattr(nodes, "create_model", lambda: model)

    result = nodes.planner_node(
        {"task": "build with TDD", "runtime": RuntimeState(tmp_path)}
    )

    assert "python test_game_of_life.py" not in result["verification_commands"]
    assert any("-m pytest -q" in command for command in result["verification_commands"])
    assert "python demo.py" in result["verification_commands"]


def test_planner_does_not_add_pytest_for_latest_report(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model = JsonModel(
        """{
          "plan_summary": "Write latest report",
          "todos": ["write latest report"],
          "acceptance_criteria": ["report exists"],
          "verification_commands": []
        }"""
    )
    monkeypatch.setattr(nodes, "create_model", lambda: model)

    result = nodes.planner_node(
        {"task": "write latest report", "runtime": RuntimeState(tmp_path)}
    )

    assert result["verification_commands"] == []


def test_verifier_runs_commands_with_read_only_tools(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model = JsonModel(
        '{"passed": true, "reason": "all checks pass", "checks": [], '
        '"recommended_next_instruction": ""}'
    )
    monkeypatch.setattr(nodes, "create_model", lambda: model)
    command = subprocess.list2cmdline([sys.executable, "-c", "print('verified')"])

    result = nodes.verifier_node(
        {
            "task": "verify",
            "runtime": RuntimeState(tmp_path),
            "verification_commands": [command],
            "attempts": 0,
            "todos": [],
        }
    )

    assert model.tool_names == {"FileReadTool", "GrepTool", "BashTool"}
    assert result["passed"] is True
    assert result["attempts"] == 1
    assert result["verification_results"][0]["stdout"].strip() == "verified"
    request = json.loads(str(model.messages[1].content))
    assert request["memory"]["working_memory"]["node"] == "verifier"


def test_verifier_rejects_research_handoff_without_sources(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model = JsonModel(
        '{"passed": true, "reason": "looks good", "checks": [], '
        '"recommended_next_instruction": ""}'
    )
    monkeypatch.setattr(nodes, "create_model", lambda: model)
    command = subprocess.list2cmdline([sys.executable, "-c", "print('verified')"])

    result = nodes.verifier_node(
        {
            "task": "research Amiya and create HTML",
            "runtime": RuntimeState(tmp_path),
            "verification_commands": [command],
            "attempts": 0,
            "todos": [],
            "sources": [],
            "agent_handoffs": [
                {
                    "from_agent": "planner",
                    "to_agent": "searchAgent",
                    "instruction": "research Amiya",
                    "result": "Search failed: missing TAVILY_API_KEY",
                }
            ],
        }
    )

    assert result["passed"] is False
    assert result["verifier_reason"] == "No successful web sources were recorded."


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"passed": True, "attempts": 1, "max_attempts": 3}, "final"),
        ({"passed": False, "attempts": 3, "max_attempts": 3}, "final"),
        ({"passed": False, "attempts": 1, "max_attempts": 3}, "planner"),
    ],
)
def test_verifier_route_covers_all_branches(state: dict, expected: str) -> None:
    assert nodes.verifier_route(state) == expected
