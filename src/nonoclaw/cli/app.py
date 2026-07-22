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
        typer.Option("--max-loops", min=1, help="Maximum ReAct iterations."),
    ] = 10,
) -> None:
    active_workspace = workspace.resolve() if workspace else create_default_workspace()
    _echo(f"Workspace: {active_workspace}")
    succeeded = True
    try:
        for event in stream_agent_events(task, workspace=active_workspace, max_loops=max_loops):
            event_type = event["type"]
            if event_type == "tool_call":
                _echo(f"Tool call: {event['name']} {json.dumps(event['args'], ensure_ascii=False)}")
            elif event_type == "tool_result":
                _echo(f"Tool result: {event['name']} {json.dumps(event['result'], ensure_ascii=False)}")
            elif event_type == "final_answer":
                _echo(event["content"])
                succeeded = bool(event.get("ok", True))
    except Exception as exc:
        _echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    if not succeeded:
        raise typer.Exit(code=1)
