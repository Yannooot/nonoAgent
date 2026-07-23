from __future__ import annotations

from collections.abc import Sequence

from langchain_core.tools import StructuredTool

from nonoclaw.core.state import RuntimeState
from nonoclaw.tools.bash_tool import run_bash
from nonoclaw.tools.file_tools import edit_file, read_file, write_file
from nonoclaw.tools.grep_tool import grep
from nonoclaw.tools.notepad_tool import append_notepad, read_notepad


def build_tools(state: RuntimeState) -> list[StructuredTool]:
    def file_read(file_path: str, offset: int = 0, limit: int = 2000) -> dict:
        return read_file(state, file_path, offset, limit)

    def file_write(file_path: str, content: str) -> dict:
        return write_file(state, file_path, content)

    def file_edit(file_path: str, old_text: str, new_text: str) -> dict:
        return edit_file(state, file_path, old_text, new_text)

    def grep_text(
        pattern: str,
        path: str = ".",
        glob: str = "*",
        head_limit: int = 100,
        ignore_case: bool = False,
    ) -> dict:
        return grep(state, pattern, path, glob, head_limit, ignore_case)

    def bash(command: str, timeout_seconds: float | None = None) -> dict:
        return run_bash(state, command, timeout_seconds)

    def notepad_read() -> dict:
        return read_notepad(state)

    def notepad_append(heading: str, content: str) -> dict:
        return append_notepad(state, heading, content)

    return [
        StructuredTool.from_function(
            file_read,
            name="FileReadTool",
            description="Read UTF-8 text from a file inside the workspace.",
        ),
        StructuredTool.from_function(
            file_write,
            name="FileWriteTool",
            description="Create or overwrite a UTF-8 file inside the workspace.",
        ),
        StructuredTool.from_function(
            file_edit,
            name="FileEditTool",
            description="Replace one uniquely matching text fragment in a workspace file.",
        ),
        StructuredTool.from_function(
            grep_text,
            name="GrepTool",
            description="Search workspace text files with a regular expression.",
        ),
        StructuredTool.from_function(
            bash,
            name="BashTool",
            description="Run a non-interactive shell command from the workspace.",
        ),
        StructuredTool.from_function(
            notepad_read,
            name="NotepadReadTool",
            description="Read durable task notes from NOTEPAD.md.",
        ),
        StructuredTool.from_function(
            notepad_append,
            name="NotepadAppendTool",
            description="Append durable task context to NOTEPAD.md.",
        ),
    ]


def build_read_only_tools(
    state: RuntimeState,
    *,
    allowed_commands: Sequence[str] = (),
) -> list[StructuredTool]:
    tools = build_tools(state)
    read_and_grep = [tool for tool in tools if tool.name in {"FileReadTool", "GrepTool"}]
    allowed = {command.strip() for command in allowed_commands}

    def verified_bash(command: str, timeout_seconds: float | None = None) -> dict:
        if command.strip() not in allowed:
            return {
                "ok": False,
                "command": command,
                "error": "command is not in verification_commands",
                "timed_out": False,
            }
        return run_bash(state, command, timeout_seconds)

    read_and_grep.append(
        StructuredTool.from_function(
            verified_bash,
            name="BashTool",
            description="Re-run an exact command from verification_commands only.",
        )
    )
    return read_and_grep
