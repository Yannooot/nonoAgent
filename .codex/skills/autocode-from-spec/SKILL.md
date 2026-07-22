---
name: autocode-from-spec
description: Implement a repository from its spec.md while maintaining a root-level progress.md, resuming unfinished work on every invocation, validating each completed item, and automatically committing the run to the local Git repository. Use when the user asks to autocode, continue implementation, or build a project according to spec.md with persistent progress tracking.
---

# Autocode From Spec

Follow this workflow in order. Treat `spec.md` as the requirements source and
`progress.md` as the persistent execution state.

## 1. Load Repository State

1. Locate the repository's `spec.md`. If more than one exists, use the one in
   the working repository root unless the user identifies another one.
2. Read `spec.md` completely before changing code. Also read applicable
   repository instructions such as `AGENTS.md`.
3. Read the root-level `progress.md` completely if it exists. Do this at the
   start of every invocation, before selecting or implementing work.
4. If `progress.md` does not exist, create it before coding from the template
   below. Derive its checklist only from explicit requirements in `spec.md`.
5. If `spec.md` is missing, stop and ask the user for it. Do not invent a spec.
6. Run `git rev-parse --show-toplevel`. If it fails because no repository
   exists, run `git init` in the directory containing `spec.md` before coding.
7. Capture `git status --short` so pre-existing user changes are known.

The current user request and repository instructions take precedence when they
conflict with `spec.md`. Ask before proceeding when the conflict changes
behavior or scope. Never edit `spec.md` unless the user explicitly requests it.

## 2. Initialize Progress

Create `progress.md` in the same repository root as `spec.md`:

```markdown
# Autocode Progress

- Spec: `spec.md`
- Status: in_progress
- Updated: YYYY-MM-DD HH:MM TZ

## Checklist

- [ ] Requirement or verifiable implementation unit

## Current Run

- Goal: First unfinished checklist item
- Result: pending
- Files: none
- Validation: not run
- Next: First concrete action

## Decisions and Blockers

- None.

## Run Log

- YYYY-MM-DD HH:MM TZ - Initialized progress from `spec.md`.
```

Keep this file concise. Preserve completed items and prior run-log entries. If
the spec changes, reconcile the checklist without deleting history.

## 3. Resume and Implement

1. Select the first unfinished, unblocked checklist item in dependency order.
2. Set `Current Run` to the selected item before editing code.
3. Inspect the relevant existing code and tests. Make the smallest change that
   satisfies the selected requirement; do not add unspecified features or
   refactor unrelated code.
4. Implement one coherent unit at a time. Continue with later pending items
   only after the current item is verified or recorded as blocked.
5. After each unit, update `progress.md` immediately:
   - Check the item only when its acceptance behavior is verified.
   - Record the result, changed files, exact validation commands and outcomes.
   - Record decisions or blockers and the next unfinished item.
   - Append a timestamped run-log entry.
6. Set the overall status to `complete` only when every spec requirement is
   implemented and verified. Otherwise use `in_progress` or `blocked`.

Do not claim completion based only on code inspection. Run focused tests first,
then broader tests or the project build when the change can affect shared or
user-facing behavior. Record unavailable or failing validation honestly.

## 4. Commit Every Run

Before ending any normal run, including a partial or blocked run:

1. Review the final diff and ensure `progress.md` reflects the run's actual
   state.
2. Stage `progress.md` and only files changed for this autocode run. Never stage
   unrelated pre-existing changes. If a touched file already contained user
   changes, stage only the autocode hunks; if they cannot be separated safely,
   leave that file unstaged and report the commit blocker instead of including
   the user's work.
3. Commit with `autocode: <short completed or attempted item>`.
4. If Git rejects the commit only because identity is missing, set a repository-
   local identity to `Codex Autocode <codex-autocode@local>` and retry once.
5. Verify the commit with `git status --short` and `git log -1 --oneline`.
   Unrelated baseline changes may remain; autocode-owned changes must not.
6. Report the commit hash, validation outcome, and next pending item to the
   user. If there is no diff, report a no-op instead of creating an empty commit.

Do not push, rewrite history, amend existing commits, or discard working-tree
changes unless the user explicitly asks.
