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


def test_cli_exits_nonzero_when_agent_exhausts_loops(monkeypatch, tmp_path: Path) -> None:
    def failed_events(*args, **kwargs):
        yield {
            "type": "final_answer",
            "content": "Stopped after reaching max_loops=1.",
            "ok": False,
            "reason": "max_loops_exhausted",
        }

    monkeypatch.setattr(cli_app, "stream_agent_events", failed_events)

    result = CliRunner().invoke(cli_app.app, ["task", "-w", str(tmp_path)])

    assert result.exit_code == 1
    assert "Stopped after reaching max_loops=1." in result.output
