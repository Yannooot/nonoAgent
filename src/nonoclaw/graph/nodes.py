from __future__ import annotations

import json
import os
import platform
import re
import shlex
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import StructuredTool
from langgraph.config import get_stream_writer
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from nonoclaw.agents.code_agent import run_code_agent
from nonoclaw.agents.search_agent import run_search_agent
from nonoclaw.graph.memory import (
    _short_text,
    _trim_handoffs,
    build_layered_memory,
    memory_event,
    persist_history_summary,
)
from nonoclaw.graph.state import NonoGraphState, SourceItem, TodoItem, VerificationResult
from nonoclaw.prompts.stage2 import ACTOR_PROMPT
from nonoclaw.prompts.stage4 import (
    CONTEXT_COMPRESSION_PROMPT,
    SUPERVISOR_PROMPT,
    VERIFIER_PROMPT,
)
from nonoclaw.providers.openai_provider import create_model
from nonoclaw.tools.bash_tool import run_bash
from nonoclaw.tools.registry import build_read_only_tools, build_tools
from nonoclaw.tools.todo_tools import build_todo_update_tool


def _message_content(message: AIMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    return json.dumps(message.content, ensure_ascii=False, default=str)


def _json_result(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _extract_json(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        stripped = "\n".join(lines[1:-1]).strip()
    try:
        value = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start < 0 or end <= start:
            raise
        value = json.loads(stripped[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("model response must be a JSON object")
    return value


def _emit(event: dict[str, Any]) -> None:
    try:
        get_stream_writer()(event)
    except (KeyError, RuntimeError):
        pass


def _runtime_context(runtime) -> dict[str, str]:
    return {
        "platform": platform.system(),
        "shell": os.getenv("COMSPEC") or os.getenv("SHELL") or "unknown",
        "python": sys.executable,
        "workspace": str(runtime.workspace),
    }


def _message_snapshot(message: Any) -> dict[str, Any]:
    return {
        "type": getattr(message, "type", type(message).__name__),
        "content": getattr(message, "content", str(message)),
        "name": getattr(message, "name", None),
        "tool_calls": getattr(message, "tool_calls", []),
    }


def _context_token_limit(state: NonoGraphState) -> int:
    raw_limit: Any = state.get("context_token_limit")
    if raw_limit is None:
        raw_limit = os.getenv("NONO_CONTEXT_TOKEN_LIMIT", "400000")
    try:
        limit = int(raw_limit)
    except (TypeError, ValueError):
        return 400000
    return limit if limit > 0 else 400000


def estimate_context_tokens(state: NonoGraphState) -> int:
    messages = list(state.get("messages", []))
    memory = build_layered_memory(state, node="context_monitor")
    payload = {
        "messages": [_message_snapshot(message) for message in messages],
        "memory": memory,
    }
    payload_message = HumanMessage(content=_json_result(payload))
    try:
        model = create_model()
        return max(
            1,
            int(model.get_num_tokens_from_messages([*messages, payload_message])),
        )
    except Exception:
        return max(1, len(_json_result(payload)) // 4)


def context_monitor_node(state: NonoGraphState) -> dict[str, Any]:
    token_count = estimate_context_tokens(state)
    token_limit = _context_token_limit(state)
    should_compress = token_count >= token_limit
    next_node = state.get("context_next_node") or "verifier"
    memory = build_layered_memory(state, node="context_monitor")
    _emit(memory_event(memory, node="context_monitor"))
    _emit(
        {
            "type": "context_monitor",
            "tokens": token_count,
            "limit": token_limit,
            "should_compress": should_compress,
            "next_node": next_node,
        }
    )
    return {
        "context_token_count": token_count,
        "context_token_limit": token_limit,
        "context_should_compress": should_compress,
        "context_next_node": next_node,
        "memory_snapshot": memory,
    }


def _fallback_compression(
    state: NonoGraphState,
    *,
    error: str,
) -> dict[str, Any]:
    todos = list(state.get("todos", []))
    return {
        "summary": _json_result(
            {
                "task": state.get("task", ""),
                "plan_summary": state.get("plan_summary", ""),
                "completed_work": [
                    todo.get("content", "")
                    for todo in todos
                    if todo.get("status") == "completed"
                ],
                "open_todos": [
                    todo.get("content", "")
                    for todo in todos
                    if todo.get("status") != "completed"
                ],
                "important_context": state.get("code_agent_summary", ""),
                "verifier_feedback": state.get("last_error", ""),
                "sources": [
                    {
                        "title": source.get("title", ""),
                        "url": source.get("url", ""),
                    }
                    for source in state.get("sources", [])
                ],
                "compression_error": error,
            }
        ),
        "active_goal": state.get("task", ""),
        "completed_work": [
            todo.get("content", "")
            for todo in todos
            if todo.get("status") == "completed"
        ],
        "open_todos": [
            todo.get("content", "")
            for todo in todos
            if todo.get("status") != "completed"
        ],
        "important_files": [],
        "tool_findings": [state.get("code_agent_summary", "")],
        "sources": state.get("sources", []),
        "next_steps": [state.get("last_error", "")],
        "risks": [f"context compression fallback: {error}"],
    }


def _compress_context_with_model(
    state: NonoGraphState,
) -> tuple[dict[str, Any], bool]:
    memory = build_layered_memory(state, node="context_compressor")
    payload = {
        "context_summary": state.get("context_summary", ""),
        "memory": memory,
        "messages": [
            _message_snapshot(message) for message in state.get("messages", [])
        ],
    }
    try:
        response = create_model().invoke(
            [
                SystemMessage(content=CONTEXT_COMPRESSION_PROMPT),
                HumanMessage(content=_json_result(payload)),
            ]
        )
        compressed = _extract_json(_message_content(response))
        if not str(compressed.get("summary", "")).strip():
            raise ValueError("compressor response has no summary")
        return compressed, False
    except Exception as exc:
        return _fallback_compression(state, error=str(exc)), True


def _format_compressed_context(compressed: dict[str, Any]) -> str:
    summary = str(compressed.get("summary", "")).strip()
    resume_data = {
        key: compressed.get(key, [])
        for key in (
            "active_goal",
            "completed_work",
            "open_todos",
            "important_files",
            "tool_findings",
            "sources",
            "next_steps",
            "risks",
        )
    }
    return _short_text(
        f"# Compressed Context\n\n{summary}\n\n"
        f"## Resume Data\n\n{_json_result(resume_data)}",
        12000,
    )


def _compact_verification_results(state: NonoGraphState) -> list[dict[str, Any]]:
    return [
        {
            **result,
            "stdout": _short_text(result.get("stdout", ""), 1000),
            "stderr": _short_text(result.get("stderr", ""), 1000),
        }
        for result in state.get("verification_results", [])
    ]


def context_compressor_node(state: NonoGraphState) -> dict[str, Any]:
    before_messages = list(state.get("messages", []))
    before_tokens = state.get("context_token_count") or estimate_context_tokens(state)
    compressed, used_fallback = _compress_context_with_model(state)
    summary = _format_compressed_context(compressed)
    persisted = persist_history_summary(state["runtime"], summary)
    if not persisted.get("ok"):
        raise RuntimeError(str(persisted.get("error", "failed to persist history")))

    summary_message = AIMessage(content=summary)
    compact_state: dict[str, Any] = {
        **state,
        "messages": [summary_message],
        "context_summary": summary,
        "history_summary": summary,
        "research_notes": _short_text(state.get("research_notes", ""), 1200),
        "agent_handoffs": _trim_handoffs(state.get("agent_handoffs", [])),
        "code_agent_summary": _short_text(
            state.get("code_agent_summary", ""), 1000
        ),
        "last_actor_summary": _short_text(
            state.get("last_actor_summary", ""), 1000
        ),
        "last_error": _short_text(state.get("last_error", ""), 1400),
        "verifier_reason": _short_text(state.get("verifier_reason", ""), 1000),
        "verification_results": _compact_verification_results(state),
    }
    after_tokens = estimate_context_tokens(compact_state)
    event = {
        "before_tokens": before_tokens,
        "after_tokens": after_tokens,
        "removed_messages": len(before_messages),
        "fallback": used_fallback,
        "summary": _short_text(summary, 500),
    }
    events = [*list(state.get("compression_events", []))[-2:], event]
    compact_state["compression_events"] = events
    memory = build_layered_memory(compact_state, node="context_compressor")
    _emit(
        {
            "type": "context_compression",
            "before_tokens": before_tokens,
            "after_tokens": after_tokens,
            "removed_messages": len(before_messages),
            "fallback": used_fallback,
            "history_path": persisted["path"],
        }
    )
    return {
        "messages": [
            RemoveMessage(id=REMOVE_ALL_MESSAGES),
            summary_message,
        ],
        "context_summary": summary,
        "context_token_count": after_tokens,
        "context_should_compress": False,
        "history_summary": summary,
        "compression_events": events,
        "memory_snapshot": memory,
        "research_notes": compact_state["research_notes"],
        "agent_handoffs": compact_state["agent_handoffs"],
        "code_agent_summary": compact_state["code_agent_summary"],
        "last_actor_summary": compact_state["last_actor_summary"],
        "last_error": compact_state["last_error"],
        "verifier_reason": compact_state["verifier_reason"],
        "verification_results": compact_state["verification_results"],
    }


def context_monitor_route(state: NonoGraphState) -> str:
    if state.get("passed"):
        return "final"
    if state.get("attempts", 0) >= state.get("max_attempts", 3):
        return "final"
    if state.get("context_should_compress"):
        return "context_compressor"
    return state.get("context_next_node") or "verifier"


def context_compressor_route(state: NonoGraphState) -> str:
    if state.get("passed"):
        return "final"
    if state.get("attempts", 0) >= state.get("max_attempts", 3):
        return "final"
    return state.get("context_next_node") or "verifier"


def _normalize_todos(
    raw_todos: Any,
    existing_todos: Iterable[TodoItem] = (),
) -> list[TodoItem]:
    completed_by_content = {
        todo["content"].strip().casefold(): todo
        for todo in existing_todos
        if todo["status"] == "completed"
    }
    todos: list[TodoItem] = []
    for index, value in enumerate(raw_todos if isinstance(raw_todos, list) else []):
        if isinstance(value, dict):
            content = str(value.get("content", "")).strip()
            note = str(value.get("note", ""))
        else:
            content = str(value).strip()
            note = ""
        if content:
            completed = completed_by_content.get(content.casefold())
            todos.append(
                {
                    "id": f"todo-{index + 1}",
                    "content": content,
                    "status": "completed" if completed else "pending",
                    "note": completed["note"] if completed else note,
                }
            )
    return todos


def _direct_test_script(command: str) -> bool:
    if "pytest" in command.casefold():
        return False
    try:
        tokens = shlex.split(command, posix=False)
    except ValueError:
        tokens = command.split()
    return any(
        Path(token.strip('"')).name.casefold().startswith("test_")
        and Path(token.strip('"')).suffix.casefold() == ".py"
        for token in tokens
    )


def _normalize_verification_commands(
    raw_commands: Any,
    *,
    task: str,
    todos: list[TodoItem],
    acceptance_criteria: list[str],
) -> list[str]:
    command_values = raw_commands if isinstance(raw_commands, list) else []
    commands = [
        str(command).strip()
        for command in command_values
        if str(command).strip() and not _direct_test_script(str(command))
    ]
    planning_text = " ".join(
        [task, *(todo["content"] for todo in todos), *acceptance_criteria]
    ).casefold()
    needs_pytest = (
        "tdd" in planning_text
        or "pytest" in planning_text
        or "测试" in planning_text
        or re.search(r"\btests?(?:ing)?\b", planning_text) is not None
    )
    if needs_pytest and not any("pytest" in command.casefold() for command in commands):
        commands.insert(
            0,
            subprocess.list2cmdline([sys.executable, "-m", "pytest", "-q"]),
        )
    return commands


def _plan_from_response(response: AIMessage) -> dict[str, Any]:
    for call in response.tool_calls:
        if call["name"] == "TodoWriteTool":
            return dict(call.get("args", {}))
    return _extract_json(_message_content(response))


def _dedupe_sources(sources: Iterable[SourceItem]) -> list[SourceItem]:
    unique: list[SourceItem] = []
    seen: set[str] = set()
    for source in sources:
        url = str(source.get("url", "")).strip()
        if url and url not in seen:
            seen.add(url)
            unique.append(source)
    return unique


def _join_notes(existing: str, new: str) -> str:
    return "\n\n".join(part for part in (existing.strip(), new.strip()) if part)


def _build_supervisor_tools(
    working: dict[str, Any],
) -> list[StructuredTool]:
    def todo_write(
        plan_summary: str,
        todos: list[Any],
        acceptance_criteria: list[str],
        verification_commands: list[str],
    ) -> dict[str, Any]:
        normalized_todos = _normalize_todos(todos, working.get("todos", []))
        criteria = [str(item) for item in acceptance_criteria]
        commands = _normalize_verification_commands(
            verification_commands,
            task=working["task"],
            todos=normalized_todos,
            acceptance_criteria=criteria,
        )
        working.update(
            plan_summary=plan_summary,
            todos=normalized_todos,
            acceptance_criteria=criteria,
            verification_commands=commands,
        )
        return {
            "ok": True,
            "plan_summary": plan_summary,
            "todos": normalized_todos,
            "acceptance_criteria": criteria,
            "verification_commands": commands,
        }

    def call_search_agent(instruction: str) -> dict[str, Any]:
        _emit(
            {
                "type": "handoff",
                "from": "planner",
                "to": "searchAgent",
                "instruction": instruction,
            }
        )
        result = run_search_agent(working, instruction, writer=_emit)
        if result.get("ok"):
            working["research_notes"] = _join_notes(
                working.get("research_notes", ""),
                str(result.get("summary", "")),
            )
        working["sources"] = _dedupe_sources(
            [*working.get("sources", []), *result.get("sources", [])]
        )
        working.setdefault("messages_from_specialists", []).extend(
            result.get("messages", [])
        )
        working.setdefault("agent_handoffs", []).append(
            {
                "from_agent": "planner",
                "to_agent": "searchAgent",
                "instruction": instruction,
                "result": str(result.get("summary", "")),
            }
        )
        return {
            "ok": bool(result.get("ok")),
            "summary": result.get("summary", ""),
            "queries": result.get("queries", []),
            "sources": working["sources"],
        }

    def call_code_agent(instruction: str) -> dict[str, Any]:
        _emit(
            {
                "type": "handoff",
                "from": "planner",
                "to": "codeAgent",
                "instruction": instruction,
            }
        )
        searched_without_sources = any(
            handoff.get("to_agent") == "searchAgent"
            for handoff in working.get("agent_handoffs", [])
        ) and not working.get("sources")
        if searched_without_sources:
            summary = "codeAgent blocked: no successful web sources."
            working["code_agent_summary"] = summary
            working.setdefault("agent_handoffs", []).append(
                {
                    "from_agent": "planner",
                    "to_agent": "codeAgent",
                    "instruction": instruction,
                    "result": summary,
                }
            )
            return {"ok": False, "summary": summary, "todos": working["todos"]}
        result = run_code_agent(working, instruction, writer=_emit)
        working["todos"] = result.get("todos", working.get("todos", []))
        working["code_agent_summary"] = str(result.get("summary", ""))
        working.setdefault("messages_from_specialists", []).extend(
            result.get("messages", [])
        )
        working.setdefault("agent_handoffs", []).append(
            {
                "from_agent": "planner",
                "to_agent": "codeAgent",
                "instruction": instruction,
                "result": working["code_agent_summary"],
            }
        )
        return {
            "ok": bool(result.get("ok")),
            "summary": working["code_agent_summary"],
            "todos": working["todos"],
        }

    return [
        StructuredTool.from_function(
            todo_write,
            name="TodoWriteTool",
            description="Publish or revise the plan before delegating specialist work.",
        ),
        StructuredTool.from_function(
            call_search_agent,
            name="CallSearchAgentTool",
            description="Delegate factual web research to searchAgent.",
        ),
        StructuredTool.from_function(
            call_code_agent,
            name="CallCodeAgentTool",
            description="Delegate workspace implementation to codeAgent.",
        ),
    ]


def planner_node(state: NonoGraphState) -> dict[str, Any]:
    working: dict[str, Any] = {
        **state,
        "todos": [todo.copy() for todo in state.get("todos", [])],
        "sources": [source.copy() for source in state.get("sources", [])],
        "agent_handoffs": [
            handoff.copy() for handoff in state.get("agent_handoffs", [])
        ],
        "messages_from_specialists": [],
    }
    memory = build_layered_memory(working, node="planner")
    _emit(memory_event(memory, node="planner"))
    tools = _build_supervisor_tools(working)
    tools_by_name = {tool.name: tool for tool in tools}
    planner = create_model().bind_tools(tools)
    request = {
        "task": state["task"],
        "current_plan": state.get("plan_summary", ""),
        "current_todos": state.get("todos", []),
        "verifier_feedback": state.get("last_error", ""),
        "runtime": _runtime_context(state["runtime"]),
        "research_notes": state.get("research_notes", ""),
        "sources": state.get("sources", []),
        "agent_handoffs": state.get("agent_handoffs", []),
        "memory": memory,
    }
    messages: list = [
        SystemMessage(content=SUPERVISOR_PROMPT),
        HumanMessage(content=_json_result(request)),
    ]
    produced: list = []
    summary = ""

    for _ in range(state.get("max_loops", 10)):
        response = planner.invoke(messages)
        messages.append(response)
        produced.append(response)
        summary = _message_content(response)
        if not response.tool_calls:
            if not working.get("plan_summary"):
                try:
                    plan = _plan_from_response(response)
                except (json.JSONDecodeError, ValueError):
                    plan = {}
                if plan:
                    todo_tool = tools_by_name["TodoWriteTool"]
                    todo_tool.invoke(
                        {
                            "plan_summary": plan.get("plan_summary", state["task"]),
                            "todos": plan.get("todos", []),
                            "acceptance_criteria": plan.get("acceptance_criteria", []),
                            "verification_commands": plan.get(
                                "verification_commands", []
                            ),
                        }
                    )
            break
        for call in response.tool_calls:
            name = call["name"]
            args = call.get("args", {})
            _emit({"type": "tool_call", "name": name, "args": args})
            tool = tools_by_name.get(name)
            if tool is None:
                result = {"ok": False, "error": f"unknown tool: {name}"}
            else:
                try:
                    result = tool.invoke(args)
                except Exception as exc:
                    result = {"ok": False, "error": str(exc)}
            tool_message = ToolMessage(
                content=_json_result(result), tool_call_id=call["id"], name=name
            )
            messages.append(tool_message)
            produced.append(tool_message)
            _emit({"type": "tool_result", "name": name, "result": result})

    if not working.get("plan_summary"):
        working.update(
            plan_summary=state["task"],
            todos=state.get("todos", []),
            acceptance_criteria=state.get("acceptance_criteria", []),
            verification_commands=state.get("verification_commands", []),
        )
    return {
        "messages": [*produced, *working["messages_from_specialists"]],
        "plan_summary": working["plan_summary"],
        "todos": working["todos"],
        "acceptance_criteria": working["acceptance_criteria"],
        "verification_commands": working["verification_commands"],
        "research_notes": working.get("research_notes", ""),
        "sources": working.get("sources", []),
        "agent_handoffs": working.get("agent_handoffs", []),
        "code_agent_summary": working.get("code_agent_summary", summary),
        "last_actor_summary": working.get("code_agent_summary", summary),
        "memory_snapshot": memory,
        "context_next_node": "verifier",
    }


def actor_node(state: NonoGraphState) -> dict[str, Any]:
    todos = [todo.copy() for todo in state.get("todos", [])]
    tools = [*build_tools(state["runtime"]), build_todo_update_tool(todos)]
    tools_by_name = {tool.name: tool for tool in tools}
    actor = create_model().bind_tools(tools)
    request = {
        "task": state["task"],
        "plan_summary": state.get("plan_summary", ""),
        "todos": todos,
        "acceptance_criteria": state.get("acceptance_criteria", []),
        "runtime": _runtime_context(state["runtime"]),
    }
    messages: list = [
        SystemMessage(content=ACTOR_PROMPT),
        HumanMessage(content=_json_result(request)),
    ]
    produced: list = []
    summary = ""
    completed = False

    for _ in range(state.get("max_loops", 10)):
        response = actor.invoke(messages)
        messages.append(response)
        produced.append(response)
        summary = _message_content(response)
        _emit({"type": "ai_message", "content": summary})
        if not response.tool_calls:
            completed = True
            break
        for call in response.tool_calls:
            name = call["name"]
            args = call.get("args", {})
            _emit({"type": "tool_call", "name": name, "args": args})
            tool = tools_by_name.get(name)
            if tool is None:
                result = {"ok": False, "error": f"unknown tool: {name}"}
            else:
                try:
                    result = tool.invoke(args)
                except Exception as exc:
                    result = {"ok": False, "error": str(exc)}
            tool_message = ToolMessage(
                content=_json_result(result),
                tool_call_id=call["id"],
                name=name,
            )
            messages.append(tool_message)
            produced.append(tool_message)
            _emit({"type": "tool_result", "name": name, "result": result})

    if not completed:
        summary = f"Actor stopped after reaching max_loops={state.get('max_loops', 10)}."
    return {
        "messages": produced,
        "todos": todos,
        "last_actor_summary": summary,
    }


def _verification_result(command: str, result: dict[str, Any]) -> VerificationResult:
    return {
        "command": command,
        "ok": bool(result.get("ok")),
        "exit_code": result.get("exit_code"),
        "stdout": str(result.get("stdout", "")),
        "stderr": str(result.get("stderr", result.get("error", ""))),
    }


def verifier_node(state: NonoGraphState) -> dict[str, Any]:
    verification_results: list[VerificationResult] = []
    for command in state.get("verification_commands", []):
        raw_result = run_bash(state["runtime"], command)
        verification_results.append(_verification_result(command, raw_result))
        _emit({"type": "verification_command", "result": raw_result})

    memory = build_layered_memory(state, node="verifier")
    _emit(memory_event(memory, node="verifier"))
    tools = build_read_only_tools(
        state["runtime"],
        allowed_commands=state.get("verification_commands", []),
    )
    tools_by_name = {tool.name: tool for tool in tools}
    verifier = create_model().bind_tools(tools)
    request = {
        "task": state["task"],
        "acceptance_criteria": state.get("acceptance_criteria", []),
        "verification_results": verification_results,
        "actor_summary": state.get("code_agent_summary", state.get("last_actor_summary", "")),
        "research_notes": state.get("research_notes", ""),
        "sources": state.get("sources", []),
        "agent_handoffs": state.get("agent_handoffs", []),
        "memory": memory,
    }
    messages: list = [
        SystemMessage(content=VERIFIER_PROMPT),
        HumanMessage(content=_json_result(request)),
    ]
    produced: list = []
    content = ""

    for _ in range(8):
        response = verifier.invoke(messages)
        messages.append(response)
        produced.append(response)
        content = _message_content(response)
        if not response.tool_calls:
            break
        for call in response.tool_calls:
            name = call["name"]
            args = call.get("args", {})
            _emit({"type": "tool_call", "name": name, "args": args})
            tool = tools_by_name.get(name)
            if tool is None:
                result = {"ok": False, "error": f"unknown tool: {name}"}
            else:
                try:
                    result = tool.invoke(args)
                except Exception as exc:
                    result = {"ok": False, "error": str(exc)}
            tool_message = ToolMessage(
                content=_json_result(result), tool_call_id=call["id"], name=name
            )
            messages.append(tool_message)
            produced.append(tool_message)
            _emit({"type": "tool_result", "name": name, "result": result})

    try:
        review = _extract_json(content)
    except (json.JSONDecodeError, ValueError):
        review = {
            "passed": False,
            "reason": "Verifier returned invalid JSON.",
            "checks": [],
            "recommended_next_instruction": "Return valid verifier JSON.",
        }

    commands_passed = bool(verification_results) and all(
        item["ok"] for item in verification_results
    )
    requires_web_sources = any(
        handoff.get("to_agent") == "searchAgent"
        for handoff in state.get("agent_handoffs", [])
    )
    has_web_sources = any(
        str(source.get("url", "")).strip() for source in state.get("sources", [])
    )
    source_evidence_passed = not requires_web_sources or has_web_sources
    passed = bool(review.get("passed")) and commands_passed and source_evidence_passed
    reason = str(review.get("reason", ""))
    if not verification_results:
        reason = "No verification commands were provided or run."
    elif not commands_passed:
        reason = "One or more verification commands failed."
    elif not source_evidence_passed:
        reason = "No successful web sources were recorded."
    attempts = state.get("attempts", 0) + 1
    todos = [todo.copy() for todo in state.get("todos", [])]
    if passed:
        for todo in todos:
            todo["status"] = "completed"
    recommended = str(review.get("recommended_next_instruction", ""))
    return {
        "messages": produced,
        "verification_results": verification_results,
        "verification_checks": review.get("checks", []),
        "verifier_reason": reason,
        "passed": passed,
        "attempts": attempts,
        "last_error": "" if passed else (recommended or reason),
        "todos": todos,
        "memory_snapshot": memory,
        "context_next_node": "planner",
    }


def verifier_route(state: NonoGraphState) -> str:
    if state.get("passed"):
        return "final"
    if state.get("attempts", 0) >= state.get("max_attempts", 3):
        return "final"
    return "planner"


def final_node(state: NonoGraphState) -> dict[str, Any]:
    attempts = state.get("attempts", 0)
    reason = state.get("verifier_reason", state.get("last_error", ""))
    if state.get("passed"):
        answer = f"Task completed after {attempts} verification attempt(s): {reason}"
    else:
        answer = f"Task failed after {attempts} verification attempt(s): {reason}"
    return {"final_answer": answer, "passed": bool(state.get("passed"))}
