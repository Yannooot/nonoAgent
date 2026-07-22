from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from nonoclaw.core.agent import stream_agent_events
from nonoclaw.core.paths import create_default_workspace


app = typer.Typer(add_completion=False, no_args_is_help=True)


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
    typer.echo(f"Workspace: {active_workspace}")
    try:
        for event in stream_agent_events(task, workspace=active_workspace, max_loops=max_loops):
            event_type = event["type"]
            if event_type == "tool_call":
                typer.echo(f"Tool call: {event['name']} {json.dumps(event['args'], ensure_ascii=False)}")
            elif event_type == "tool_result":
                typer.echo(f"Tool result: {event['name']} {json.dumps(event['result'], ensure_ascii=False)}")
            elif event_type == "final_answer":
                typer.echo(event["content"])
    except Exception as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
