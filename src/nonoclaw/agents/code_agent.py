from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from nonoclaw.graph.memory import build_layered_memory, memory_event
from nonoclaw.prompts.stage4 import CODE_AGENT_PROMPT
from nonoclaw.providers.openai_provider import create_model
from nonoclaw.tools.registry import build_tools
from nonoclaw.tools.todo_tools import build_todo_update_tool


def _content(message: AIMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    return json.dumps(message.content, ensure_ascii=False, default=str)


def run_code_agent(
    state: dict[str, Any],
    instruction: str,
    *,
    writer: Callable[[dict[str, Any]], None] | None = None,
    max_loops: int = 10,
) -> dict[str, Any]:
    todos = [todo.copy() for todo in state.get("todos", [])]
    memory = build_layered_memory(state, node="codeAgent")
    if writer:
        writer(memory_event(memory, node="codeAgent"))
    tools = [*build_tools(state["runtime"]), build_todo_update_tool(todos)]
    tools_by_name = {tool.name: tool for tool in tools}
    agent = create_model().bind_tools(tools)
    messages: list = [
        SystemMessage(content=CODE_AGENT_PROMPT),
        HumanMessage(
            content=json.dumps(
                {
                    "task": state.get("task", ""),
                    "instruction": instruction,
                    "todos": todos,
                    "research_notes": state.get("research_notes", ""),
                    "sources": state.get("sources", []),
                    "workspace": str(state["runtime"].workspace),
                    "memory": memory,
                },
                ensure_ascii=False,
                default=str,
            )
        ),
    ]
    produced: list = []
    events: list[dict[str, Any]] = []
    summary = ""
    completed = False

    for _ in range(max_loops):
        response = agent.invoke(messages)
        messages.append(response)
        produced.append(response)
        summary = _content(response)
        if not response.tool_calls:
            completed = True
            break
        for call in response.tool_calls:
            name = call["name"]
            args = call.get("args", {})
            event = {"type": "tool_call", "name": name, "args": args}
            events.append(event)
            if writer:
                writer(event)
            tool = tools_by_name.get(name)
            if tool is None:
                result = {"ok": False, "error": f"unknown tool: {name}"}
            else:
                try:
                    result = tool.invoke(args)
                except Exception as exc:
                    result = {"ok": False, "error": str(exc)}
            result_event = {"type": "tool_result", "name": name, "result": result}
            events.append(result_event)
            if writer:
                writer(result_event)
            tool_message = ToolMessage(
                content=json.dumps(result, ensure_ascii=False, default=str),
                tool_call_id=call["id"],
                name=name,
            )
            messages.append(tool_message)
            produced.append(tool_message)

    if not completed:
        summary = f"codeAgent stopped after max_loops={max_loops}."
    return {
        "ok": completed,
        "summary": summary,
        "todos": todos,
        "messages": produced,
        "tool_events": events,
    }
