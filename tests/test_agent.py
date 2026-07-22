from __future__ import annotations

import platform
import sys
from pathlib import Path

from langchain_core.messages import AIMessage

from nonoclaw.core import agent


class FakeAgent:
    def __init__(self) -> None:
        self.invocations = 0
        self.first_messages = None

    def bind_tools(self, tools):
        assert {tool.name for tool in tools} >= {"FileWriteTool", "BashTool"}
        return self

    def invoke(self, messages):
        self.invocations += 1
        if self.first_messages is None:
            self.first_messages = messages
        if self.invocations == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "FileWriteTool",
                        "args": {"file_path": "hello.txt", "content": "hello"},
                        "id": "call-1",
                        "type": "tool_call",
                    }
                ],
            )
        return AIMessage(content="done")


def test_react_loop_executes_tools_and_streams_events(monkeypatch, tmp_path: Path) -> None:
    fake = FakeAgent()
    monkeypatch.setattr(agent, "create_model", lambda: fake)

    events = list(agent.stream_agent_events("create hello.txt", workspace=tmp_path))

    assert (tmp_path / "hello.txt").read_text(encoding="utf-8") == "hello"
    assert [event["type"] for event in events] == [
        "ai_message",
        "tool_call",
        "tool_result",
        "ai_message",
        "final_answer",
    ]
    assert events[-1]["content"] == "done"
    system_prompt = str(fake.first_messages[0].content)
    assert "After a non-interactive demo or check succeeds" in system_prompt
    assert "do not launch the interactive or GUI program" in system_prompt
    runtime_prompt = str(fake.first_messages[1].content)
    assert f"Host platform: {platform.system()}" in runtime_prompt
    assert f"Python executable: {sys.executable}" in runtime_prompt


class LoopingAgent:
    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "FileWriteTool",
                    "args": {"file_path": "loop.txt", "content": "loop"},
                    "id": "loop-call",
                    "type": "tool_call",
                }
            ],
        )


def test_react_loop_reports_failure_when_max_loops_are_exhausted(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(agent, "create_model", LoopingAgent)

    events = list(agent.stream_agent_events("keep looping", workspace=tmp_path, max_loops=1))

    assert events[-1] == {
        "type": "final_answer",
        "content": "Stopped after reaching max_loops=1.",
        "ok": False,
        "reason": "max_loops_exhausted",
    }
