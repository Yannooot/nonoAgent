from __future__ import annotations

from pathlib import Path

from nonoclaw.core import agent


class FakeWorkflow:
    def __init__(self, passed: bool = True) -> None:
        self.input = None
        self.stream_mode = None
        self.passed = passed

    def stream(self, input_state, *, stream_mode):
        self.input = input_state
        self.stream_mode = stream_mode
        yield (
            "updates",
            {
                "planner": {
                    "plan_summary": "Create a tested file",
                    "todos": [{"id": "todo-1", "content": "write", "status": "pending"}],
                }
            },
        )
        yield "custom", {"type": "tool_call", "name": "FileWriteTool", "args": {}}
        yield "updates", {"actor": {"last_actor_summary": "actor done"}}
        yield (
            "updates",
            {
                "verifier": {
                    "passed": self.passed,
                    "attempts": 1,
                    "verifier_reason": "verified" if self.passed else "failed",
                    "verification_results": [],
                }
            },
        )
        yield (
            "updates",
            {
                "final": {
                    "passed": self.passed,
                    "final_answer": "complete" if self.passed else "failed",
                }
            },
        )


def test_agent_streams_normalized_graph_events(monkeypatch, tmp_path: Path) -> None:
    workflow = FakeWorkflow()
    monkeypatch.setattr(agent, "build_workflow", lambda: workflow)

    events = list(
        agent.stream_agent_events(
            "create a file",
            workspace=tmp_path,
            max_loops=4,
            max_attempts=2,
        )
    )

    assert [event["type"] for event in events] == [
        "planner",
        "tool_call",
        "actor",
        "verifier",
        "final_answer",
    ]
    assert workflow.stream_mode == ["updates", "custom"]
    assert workflow.input["runtime"].workspace == tmp_path.resolve()
    assert workflow.input["max_loops"] == 4
    assert workflow.input["max_attempts"] == 2
    assert events[-1] == {"type": "final_answer", "content": "complete", "ok": True}


def test_agent_reports_failed_final_state(monkeypatch, tmp_path: Path) -> None:
    workflow = FakeWorkflow(passed=False)
    monkeypatch.setattr(agent, "build_workflow", lambda: workflow)

    events = list(agent.stream_agent_events("fail", workspace=tmp_path))

    assert events[-1] == {"type": "final_answer", "content": "failed", "ok": False}
