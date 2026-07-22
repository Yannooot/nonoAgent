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

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.config import get_stream_writer

from nonoclaw.graph.state import NonoGraphState, TodoItem, VerificationResult
from nonoclaw.prompts.stage2 import ACTOR_PROMPT, PLANNER_PROMPT, VERIFIER_PROMPT
from nonoclaw.providers.openai_provider import create_model
from nonoclaw.tools.bash_tool import run_bash
from nonoclaw.tools.registry import build_read_only_tools, build_tools
from nonoclaw.tools.todo_tools import build_todo_update_tool, build_todo_write_tool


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
    except RuntimeError:
        pass


def _runtime_context(runtime) -> dict[str, str]:
    return {
        "platform": platform.system(),
        "shell": os.getenv("COMSPEC") or os.getenv("SHELL") or "unknown",
        "python": sys.executable,
        "workspace": str(runtime.workspace),
    }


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


def planner_node(state: NonoGraphState) -> dict[str, Any]:
    planner = create_model().bind_tools([build_todo_write_tool()])
    request = {
        "task": state["task"],
        "current_plan": state.get("plan_summary", ""),
        "current_todos": state.get("todos", []),
        "verifier_feedback": state.get("last_error", ""),
        "runtime": _runtime_context(state["runtime"]),
    }
    response = planner.invoke(
        [
            SystemMessage(content=PLANNER_PROMPT),
            HumanMessage(content=_json_result(request)),
        ]
    )
    try:
        plan = _plan_from_response(response)
    except (json.JSONDecodeError, ValueError):
        plan = {
            "plan_summary": state["task"],
            "todos": ["Implement the requested task and verify the result"],
            "acceptance_criteria": ["The requested task is implemented"],
            "verification_commands": [],
        }
    todos = _normalize_todos(plan.get("todos", []), state.get("todos", []))
    acceptance_criteria = [str(item) for item in plan.get("acceptance_criteria", [])]
    return {
        "messages": [response],
        "plan_summary": str(plan.get("plan_summary", state["task"])),
        "todos": todos,
        "acceptance_criteria": acceptance_criteria,
        "verification_commands": _normalize_verification_commands(
            plan.get("verification_commands", []),
            task=state["task"],
            todos=todos,
            acceptance_criteria=acceptance_criteria,
        ),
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
        "actor_summary": state.get("last_actor_summary", ""),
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
    passed = bool(review.get("passed")) and commands_passed
    reason = str(review.get("reason", ""))
    if not verification_results:
        reason = "No verification commands were provided or run."
    elif not commands_passed:
        reason = "One or more verification commands failed."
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
