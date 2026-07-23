from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from nonoclaw.core.state import RuntimeState
from nonoclaw.graph.workflow import build_workflow


def stream_agent_events(
    task: str,
    *,
    workspace: Path,
    max_loops: int = 10,
    max_attempts: int = 3,
) -> Iterator[dict]:
    if max_loops <= 0:
        raise ValueError("max_loops must be positive")
    if max_attempts <= 0:
        raise ValueError("max_attempts must be positive")

    initial_state = {
        "task": task,
        "runtime": RuntimeState(workspace),
        "messages": [],
        "attempts": 0,
        "max_attempts": max_attempts,
        "max_loops": max_loops,
        "compression_events": [],
        "context_next_node": "verifier",
    }
    workflow = build_workflow()

    for mode, payload in workflow.stream(
        initial_state,
        stream_mode=["updates", "custom"],
    ):
        if mode == "custom":
            yield payload
            continue
        for node, update in payload.items():
            if node == "planner":
                yield {
                    "type": "planner",
                    "content": update.get("plan_summary", ""),
                    "todos": update.get("todos", []),
                }
            elif node == "actor":
                yield {
                    "type": "actor",
                    "content": update.get("last_actor_summary", ""),
                }
            elif node == "verifier":
                yield {
                    "type": "verifier",
                    "passed": bool(update.get("passed")),
                    "attempts": update.get("attempts", 0),
                    "content": update.get("verifier_reason", ""),
                    "results": update.get("verification_results", []),
                }
            elif node == "final":
                passed = bool(update.get("passed"))
                yield {
                    "type": "final_answer",
                    "content": update.get("final_answer", ""),
                    "ok": passed,
                }
