from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from nonoclaw.prompts.stage3 import SEARCH_AGENT_PROMPT
from nonoclaw.providers.openai_provider import create_model
from nonoclaw.tools.web_search_tool import build_web_search_tool


def _content(message: AIMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    return json.dumps(message.content, ensure_ascii=False, default=str)


def _dedupe_sources(sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for source in sources:
        url = str(source.get("url", "")).strip()
        if url and url not in seen:
            seen.add(url)
            unique.append(source)
    return unique


def run_search_agent(
    state: dict[str, Any],
    instruction: str,
    *,
    writer: Callable[[dict[str, Any]], None] | None = None,
    max_loops: int = 4,
) -> dict[str, Any]:
    tool = build_web_search_tool()
    agent = create_model().bind_tools([tool])
    messages: list = [
        SystemMessage(content=SEARCH_AGENT_PROMPT),
        HumanMessage(
            content=json.dumps(
                {
                    "task": state.get("task", ""),
                    "instruction": instruction,
                    "existing_research": state.get("research_notes", ""),
                },
                ensure_ascii=False,
            )
        ),
    ]
    produced: list = []
    events: list[dict[str, Any]] = []
    queries: list[str] = []
    sources: list[dict[str, Any]] = []
    answers: list[str] = []
    errors: list[str] = []
    summary = ""
    completed = False
    search_succeeded = False

    for _ in range(max_loops):
        response = agent.invoke(messages)
        messages.append(response)
        produced.append(response)
        summary = _content(response)
        if not response.tool_calls:
            completed = True
            break
        for call in response.tool_calls:
            args = call.get("args", {})
            event = {"type": "tool_call", "name": call["name"], "args": args}
            events.append(event)
            if writer:
                writer(event)
            try:
                result = tool.invoke(args)
            except Exception as exc:
                result = {"ok": False, "error": str(exc)}
            if result.get("ok"):
                search_succeeded = True
                query = str(result.get("query", args.get("query", "")))
                if query and query not in queries:
                    queries.append(query)
                sources.extend(result.get("results", []))
                answer = str(result.get("answer", ""))
                if answer:
                    answers.append(answer)
            else:
                error = str(result.get("error", "no successful results"))
                if error not in errors:
                    errors.append(error)
            result_event = {"type": "search_results", "result": result}
            events.append(result_event)
            if writer:
                writer(result_event)
            tool_message = ToolMessage(
                content=json.dumps(result, ensure_ascii=False, default=str),
                tool_call_id=call["id"],
                name=call["name"],
            )
            messages.append(tool_message)
            produced.append(tool_message)

    if not completed:
        summary = f"searchAgent stopped after max_loops={max_loops}."
    elif not search_succeeded:
        summary = "Search failed: " + "; ".join(errors or ["no successful results"])
    elif not summary and answers:
        summary = "\n".join(answers)
    return {
        "ok": search_succeeded and completed,
        "summary": summary,
        "queries": queries,
        "sources": _dedupe_sources(sources),
        "messages": produced,
        "tool_events": events,
    }
