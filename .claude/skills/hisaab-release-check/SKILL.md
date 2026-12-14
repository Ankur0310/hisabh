---
name: hisaab-release-check
description: Go/no-go check before the owner pushes or ships hisabh; runs every check for real and asks QA, fintech and the PM
argument-hint: "[what is being released; default: commits not yet on origin/main]"
disable-model-invocation: true
---

# /hisaab-release-check

Release: **$ARGUMENTS** (default: `git log origin/main..HEAD`).

Read-only: no edits, no push, no merge, no tags. The owner pushes.

## Steps

1. **Run the checks yourself** and keep the real output (run the long ones in the background):
   - `.venv/bin/python -m ruff check src tests` and `.venv/bin/python -m ruff format --check src tests`
   - `PYTHONPATH=src .venv/bin/python -m mypy src`
   - `cd frontend && npm run build`, then `git status --short src/pfos/web/spa` (is the committed build current?)
   - `.venv/bin/python tools/dev/check_private.py $(git diff --name-only --diff-filter=d origin/main..HEAD)`
     (blocks data files and the owner's private terms; prints only file names)
   - the full test suite: `.venv/bin/python -m pytest -q -p no:warnings` (long; in the background)
2. **What changed.** List the commits and changed areas since the last release.
3. **Independent checks, in parallel:** hisaab-qa (what could break for users; which changes lack tests) and
   hisaab-fintech (money and privacy in the changed areas). Give them the commit list and the check results.
4. **Go / no-go.** hisaab-pm decides from the results: Go, Go with known issues (listed), or No-go (blockers).
5. Write `docs/team/reports/<YYYY-MM-DD>-release-check.md` with each check's command and result. Any check not
   run is written as "not run", never as passed.
