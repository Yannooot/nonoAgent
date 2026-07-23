from __future__ import annotations

from nonoclaw.prompts.stage3 import (
    CODE_AGENT_PROMPT as STAGE3_CODE_AGENT_PROMPT,
)
from nonoclaw.prompts.stage3 import (
    SUPERVISOR_PROMPT as STAGE3_SUPERVISOR_PROMPT,
)
from nonoclaw.prompts.stage3 import (
    VERIFIER_PROMPT as STAGE3_VERIFIER_PROMPT,
)


SUPERVISOR_PROMPT = STAGE3_SUPERVISOR_PROMPT + """

Use the supplied layered memory as the durable source of prior task context.
After compression, continue incomplete todos and do not recreate completed work.
"""

CODE_AGENT_PROMPT = STAGE3_CODE_AGENT_PROMPT + """

Use NotepadAppendTool to record durable findings, decisions, important files,
and the next unfinished step. Use NotepadReadTool to recover prior notes.
Treat layered memory as authoritative after context compression.
"""

VERIFIER_PROMPT = STAGE3_VERIFIER_PROMPT + """

Use the supplied layered memory and persisted history when checking whether work
survived compression. Verify actual files and commands, not summaries alone.
"""

CONTEXT_COMPRESSION_PROMPT = """You are the context_compressor node in NonoClaw stage 4.

Your job is to compress the graph context so the task can continue with a much
smaller message window.

Keep everything needed to resume work:
- user task and active goal
- current plan, todos, acceptance criteria, verification commands
- completed work and current files/artifacts
- important tool findings and command results
- research notes and source URLs
- latest verifier failure and recommended next step
- risks, blockers, and assumptions

Remove redundant transcript detail:
- repeated tool calls
- long stdout/stderr
- duplicate search snippets
- stale intermediate reasoning

Return only JSON with these keys:
- summary
- active_goal
- completed_work
- open_todos
- important_files
- tool_findings
- sources
- next_steps
- risks
"""
