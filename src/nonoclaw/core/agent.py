from __future__ import annotations

import json
import os
import platform
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from nonoclaw.core.state import RuntimeState
from nonoclaw.providers.openai_provider import create_model
from nonoclaw.tools.registry import build_tools


ACTOR_PROMPT = """You are the actor node in NonoClaw's ReAct workflow.

You implement the user's task using tools. Work inside the workspace only.

Rules:
- Use FileWriteTool for new files.
- Use FileReadTool before editing existing files.
- Use FileEditTool for focused edits.
- Use BashTool to run commands and test results.
- BashTool already runs inside the workspace. Use relative paths, never "cd /workspace".
- For GUI or interactive tasks, run a non-interactive demo or check that exits by itself.
- After a non-interactive demo or check succeeds, do not launch the interactive or GUI program; summarize the successful check and stop.
- Never launch background processes for verification.
- End with a concise summary of files changed and commands run.
"""


def _message_content(message: AIMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False, default=str)


def _json_result(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _task_with_runtime_context(task: str) -> str:
    shell = os.getenv("COMSPEC") or os.getenv("SHELL") or "unknown"
    return f"""{task}

Runtime environment:
- Host platform: {platform.system()}
- Host shell: {shell}
- Python executable: {sys.executable}

Command rules:
- Use commands supported by the host platform and shell shown above.
- Use `python` for Python commands on Windows; do not assume `python3`, POSIX paths, or Unix utilities exist.
- For GUI or interactive programs, add and run a non-interactive demo or check that exits by itself.
- Do not launch background processes for verification.
"""


def stream_agent_events(
    task: str,
    *,
    workspace: Path,
    max_loops: int = 10,
) -> Iterator[dict]:
    if max_loops <= 0:
        raise ValueError("max_loops must be positive")
    runtime = RuntimeState(workspace)
    tools = build_tools(runtime)
    tools_by_name = {tool.name: tool for tool in tools}
    actor = create_model().bind_tools(tools)
    messages = [
        SystemMessage(content=ACTOR_PROMPT),
        HumanMessage(content=_task_with_runtime_context(task)),
    ]
    final_content = ""
    completed = False

    for _ in range(max_loops):
        response = actor.invoke(messages)
        messages.append(response)
        final_content = _message_content(response)
        yield {"type": "ai_message", "content": final_content}
        if not response.tool_calls:
            completed = True
            break

        for call in response.tool_calls:
            name = call["name"]
            args = call.get("args", {})
            yield {"type": "tool_call", "name": name, "args": args}
            tool = tools_by_name.get(name)
            if tool is None:
                result = {"ok": False, "error": f"unknown tool: {name}"}
            else:
                try:
                    result = tool.invoke(args)
                except Exception as exc:
                    result = {"ok": False, "error": str(exc)}
            messages.append(
                ToolMessage(
                    content=_json_result(result),
                    tool_call_id=call["id"],
                    name=name,
                )
            )
            yield {"type": "tool_result", "name": name, "result": result}
    if not completed:
        yield {
            "type": "final_answer",
            "content": f"Stopped after reaching max_loops={max_loops}.",
            "ok": False,
            "reason": "max_loops_exhausted",
        }
        return

    yield {"type": "final_answer", "content": final_content, "ok": True}
