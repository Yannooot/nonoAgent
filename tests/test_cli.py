from __future__ import annotations

from io import StringIO
from pathlib import Path

from typer.testing import CliRunner

from nonoclaw.cli import app as cli_app
from nonoclaw.cli.app import _echo


class GbkStream(StringIO):
    @property
    def encoding(self) -> str:
        return "gbk"

    def write(self, value: str) -> int:
        value.encode(self.encoding)
        return super().write(value)


def test_echo_handles_model_text_outside_console_encoding() -> None:
    stream = GbkStream()

    _echo("任务完成 ✅", file=stream)

    assert stream.getvalue() == "任务完成 ?\n"


def test_cli_passes_graph_limits_and_exits_on_failed_verification(
    monkeypatch, tmp_path: Path
) -> None:
    captured = {}

    def failed_events(task, *, workspace, max_loops, max_attempts):
        captured.update(
            task=task,
            workspace=workspace,
            max_loops=max_loops,
            max_attempts=max_attempts,
        )
        yield {"type": "planner", "content": "test plan", "todos": []}
        yield {
            "type": "handoff",
            "from": "planner",
            "to": "codeAgent",
            "instruction": "fix tests",
        }
        yield {
            "type": "verifier",
            "passed": False,
            "attempts": 2,
            "content": "tests failed",
            "results": [],
        }
        yield {"type": "final_answer", "content": "verification failed", "ok": False}

    monkeypatch.setattr(cli_app, "stream_agent_events", failed_events)

    result = CliRunner().invoke(
        cli_app.app,
        ["task", "-w", str(tmp_path), "--max-loops", "4", "--max-attempts", "2"],
    )

    assert result.exit_code == 1
    assert captured["max_loops"] == 4
    assert captured["max_attempts"] == 2
    assert "Planner: test plan" in result.output
    assert "Handoff: planner -> codeAgent: fix tests" in result.output
    assert "Verifier [attempt 2]: FAIL - tests failed" in result.output
    assert "verification failed" in result.output
