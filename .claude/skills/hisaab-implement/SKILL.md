---
name: hisaab-implement
description: Build an approved hisabh plan on its own hisaab/ branch; the engineer implements, QA tests and reviews; never pushes
argument-hint: "<approved plan path or task>"
disable-model-invocation: true
---

# /hisaab-implement

Build: **$ARGUMENTS**

Follow `.claude/hisaab/protocol.md`. This is the only command that changes code.

## Before anything

- Confirm the plan is approved by the user. If it isn't, stop and ask.
- Check `git status`. If there are uncommitted changes, stop and ask.
- Make sure you're not on `main`: create or switch to `hisaab/<slug>` from the current branch.
- If the change needs a new dependency, a database migration, or anything destructive, stop and ask first.
- Before any change to how data is stored, the owner backs up the database. Never touch `~/hisabh-data`.

## Steps

1. **Build.** Ask hisaab-engineer to implement the plan's tasks in implement mode: smallest complete change,
   existing patterns, tests for new logic, then ruff, mypy, the relevant pytest files and (for screens) the
   frontend build. It reports what it ran.
2. **Test and challenge.** Ask hisaab-qa, in implement mode, to read the diff (`git diff`), add tests for edge
   cases the engineer missed (under `tests/` only, invented data), run them, and list problems.
3. **Fix loop.** Send QA's problems back to hisaab-engineer. At most two rounds; then stop and report what's left.
4. **Money check.** If the change touches amounts, transfers, investments or net worth, ask hisaab-fintech to
   review the diff.
5. **Verify yourself.** Run the checks again in this session and read the output:
   `.venv/bin/python -m ruff check src tests`, `.venv/bin/python -m ruff format --check src tests`,
   `PYTHONPATH=src .venv/bin/python -m mypy src`, the changed tests, and `cd frontend && npm run build` if screens
   changed. Report exactly what ran and passed. Never claim a check you didn't run.
6. **Commit** on the branch with the venv hooks: `PATH="$PWD/.venv/bin:$PATH" git commit ...`. Don't push or
   merge. Tell the user the branch name and what's on it.
