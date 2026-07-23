from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, TextIO

import typer

from nonoclaw.core.agent import stream_agent_events
from nonoclaw.core.paths import create_default_workspace


app = typer.Typer(add_completion=False, no_args_is_help=True)


def _echo(value: object, *, err: bool = False, file: TextIO | None = None) -> None:
    target = file or (sys.stderr if err else sys.stdout)
    encoding = getattr(target, "encoding", None) or "utf-8"
    text = str(value)
    safe_text = text.encode(encoding, errors="replace").decode(encoding)
    typer.echo(safe_text, file=target)


@app.command()
def main(
    task: Annotated[str, typer.Argument(help="Task for the agent to perform.")],
    workspace: Annotated[
        Path | None,
        typer.Option("--workspace", "-w", help="Workspace directory."),
    ] = None,
    max_loops: Annotated[
        int,
        typer.Option("--max-loops", min=1, help="Maximum agent iterations per attempt."),
    ] = 10,
    max_attempts: Annotated[
        int,
        typer.Option("--max-attempts", min=1, help="Maximum verification attempts."),
    ] = 3,
) -> None:
    active_workspace = workspace.resolve() if workspace else create_default_workspace()
    _echo(f"Workspace: {active_workspace}")
    succeeded = True
    try:
        for event in stream_agent_events(
            task,
            workspace=active_workspace,
            max_loops=max_loops,
            max_attempts=max_attempts,
        ):
            event_type = event["type"]
            if event_type == "planner":
                _echo(f"Planner: {event['content']}")
            elif event_type == "handoff":
                _echo(
                    f"Handoff: {event['from']} -> {event['to']}: "
                    f"{event['instruction']}"
                )
            elif event_type == "tool_call":
                _echo(f"Tool call: {event['name']} {json.dumps(event['args'], ensure_ascii=False)}")
            elif event_type == "tool_result":
                _echo(f"Tool result: {event['name']} {json.dumps(event['result'], ensure_ascii=False)}")
            elif event_type == "verification_command":
                _echo(
                    "Verification command: "
                    + json.dumps(event["result"], ensure_ascii=False)
                )
            elif event_type == "context_monitor":
                _echo(
                    f"Context Monitor: tokens={event['tokens']} / "
                    f"{event['limit']} compress={event['should_compress']}"
                )
            elif event_type == "context_compression":
                _echo(
                    f"Context Compression: {event['before_tokens']} -> "
                    f"{event['after_tokens']} tokens, removed "
                    f"{event['removed_messages']} messages"
                )
            elif event_type == "verifier":
                status = "PASS" if event["passed"] else "FAIL"
                _echo(
                    f"Verifier [attempt {event['attempts']}]: "
                    f"{status} - {event['content']}"
                )
            elif event_type == "final_answer":
                _echo(event["content"])
                succeeded = bool(event.get("ok", True))
    except Exception as exc:
        _echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    if not succeeded:
        raise typer.Exit(code=1)
