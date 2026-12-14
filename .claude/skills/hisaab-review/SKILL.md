---
name: hisaab-review
description: Multi-agent review of a hisabh change (current diff, branch or commit range) before it is called done
argument-hint: "[branch, commit range or path; default: this branch vs main]"
disable-model-invocation: true
---

# /hisaab-review

Review: **$ARGUMENTS** (default: `git diff main...HEAD`, plus uncommitted changes).

Read-only. Follow `.claude/hisaab/protocol.md`.

## Steps

1. **Collect (you).** Get the diff and the list of changed files. If it's large, summarise it per file for the agents.
2. **Independent review, in parallel:** hisaab-engineer (correctness, design, tests), hisaab-qa (edge cases,
   regressions; it runs the changed tests and reports real output), and hisaab-fintech if money, imports or
   privacy are touched. hisaab-consumer only if screens changed.
3. **Rebuttal** only on findings where agents disagree or that are P0/P1.
4. **Verdict.** hisaab-pm decides: Ready / Ready after fixes (list) / Not ready (why).
5. Write `docs/team/reports/<YYYY-MM-DD>-review-<slug>.md` and give the user the verdict and the must-fix list.
