from __future__ import annotations

from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from nonoclaw.core.state import RuntimeState
from nonoclaw.graph import nodes


class BrokenTokenModel:
    def get_num_tokens_from_messages(self, messages):
        raise RuntimeError("tokenizer unavailable")


class CountingTokenModel:
    def get_num_tokens_from_messages(self, messages):
        return 123


class CompressionModel:
    def invoke(self, messages):
        return AIMessage(
            content=(
                '{"summary":"Auth files created; tests remain.",'
                '"active_goal":"finish tests","completed_work":["app.py"],'
                '"open_todos":["tests"],"important_files":["app.py"],'
                '"tool_findings":[],"sources":[],"next_steps":["write tests"],'
                '"risks":[]}'
            )
        )


class BrokenCompressionModel:
    def invoke(self, messages):
        raise RuntimeError("model unavailable")


def _state(tmp_path: Path) -> dict:
    return {
        "task": "build admin",
        "runtime": RuntimeState(tmp_path),
        "messages": [
            HumanMessage(content="create authentication", id="human-1"),
            AIMessage(content="created app.py", id="ai-1"),
        ],
        "plan_summary": "build auth then tests",
        "todos": [
            {
                "id": "todo-1",
                "content": "write tests",
                "status": "pending",
                "note": "",
            }
        ],
        "acceptance_criteria": ["tests pass"],
        "verification_commands": ["python -m pytest -q"],
        "research_notes": "important research",
        "agent_handoffs": [],
        "compression_events": [],
        "attempts": 0,
        "max_attempts": 3,
    }


def test_token_estimation_falls_back_and_monitor_uses_low_limit(
    monkeypatch, tmp_path: Path
) -> None:
    state = _state(tmp_path)
    state["context_token_limit"] = 1
    monkeypatch.setattr(nodes, "create_model", lambda: BrokenTokenModel())

    token_count = nodes.estimate_context_tokens(state)
    result = nodes.context_monitor_node(state)

    assert token_count > 0
    assert result["context_token_count"] == token_count
    assert result["context_token_limit"] == 1
    assert result["context_should_compress"] is True
    assert result["context_next_node"] == "verifier"


def test_token_estimation_uses_model_tokenizer(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(nodes, "create_model", lambda: CountingTokenModel())

    assert nodes.estimate_context_tokens(_state(tmp_path)) == 123


def test_compressor_replaces_messages_and_persists_summary(
    monkeypatch, tmp_path: Path
) -> None:
    state = _state(tmp_path)
    state["context_token_count"] = 500
    monkeypatch.setattr(nodes, "create_model", lambda: CompressionModel())

    result = nodes.context_compressor_node(state)

    assert isinstance(result["messages"][0], RemoveMessage)
    assert result["messages"][0].id == REMOVE_ALL_MESSAGES
    assert isinstance(result["messages"][1], AIMessage)
    assert "Auth files created" in result["context_summary"]
    assert result["context_should_compress"] is False
    assert result["compression_events"][-1]["before_tokens"] == 500
    assert result["compression_events"][-1]["removed_messages"] == 2
    assert "Auth files created" in (
        tmp_path / "HISTORY_SUMMARY.md"
    ).read_text(encoding="utf-8")


def test_compressor_fallback_keeps_resume_context(
    monkeypatch, tmp_path: Path
) -> None:
    state = _state(tmp_path)
    state["context_token_count"] = 500
    monkeypatch.setattr(nodes, "create_model", lambda: BrokenCompressionModel())

    result = nodes.context_compressor_node(state)

    assert "build admin" in result["context_summary"]
    assert "write tests" in result["context_summary"]
    assert result["compression_events"][-1]["fallback"] is True
    assert (tmp_path / "HISTORY_SUMMARY.md").is_file()


def test_context_routes_preserve_verification_and_retry_limits() -> None:
    assert nodes.context_monitor_route({"passed": True}) == "final"
    assert (
        nodes.context_monitor_route({"attempts": 3, "max_attempts": 3})
        == "final"
    )
    assert (
        nodes.context_monitor_route({"context_should_compress": True})
        == "context_compressor"
    )
    assert (
        nodes.context_monitor_route({"context_next_node": "planner"})
        == "planner"
    )
    assert (
        nodes.context_compressor_route({"context_next_node": "verifier"})
        == "verifier"
    )
