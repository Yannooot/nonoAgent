from __future__ import annotations

from pathlib import Path

from langchain_core.messages import AIMessage

from nonoclaw.core import agent


class FakeAgent:
    def __init__(self) -> None:
        self.invocations = 0

    def bind_tools(self, tools):
        assert {tool.name for tool in tools} >= {"FileWriteTool", "BashTool"}
        return self

    def invoke(self, messages):
        self.invocations += 1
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
