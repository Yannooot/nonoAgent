from __future__ import annotations

from io import StringIO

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
