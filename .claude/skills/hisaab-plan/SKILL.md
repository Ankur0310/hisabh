---
name: hisaab-plan
description: Plan a hisabh feature or fix with the team; the Product Manager drafts, specialists critique, the PM finalises acceptance criteria
argument-hint: "<feature, fix, or audit report path>"
disable-model-invocation: true
---

# /hisaab-plan

Plan: **$ARGUMENTS** (a feature, a fix, or a path to an audit report).

Read-only. Follow `.claude/hisaab/protocol.md`.

## Steps

1. **Context (you).** Read the request and any report it names. Find the code involved with Grep/Glob.
2. **Draft.** Ask hisaab-pm for a draft plan: the problem, the smallest version that solves it, tasks with an owner
   role, measurable acceptance criteria, out of scope.
3. **Critique, independently and in parallel.** Send the draft to the specialists the plan touches:
   hisaab-engineer (how to build it, risks, files), hisaab-fintech (money and privacy correctness),
   hisaab-consumer (does it fix a real user problem; simulated vs evidence), hisaab-qa (how to test it, what could
   break). Each answers in the report format.
4. **Final plan.** Send the draft and the critiques to hisaab-pm. It settles disagreements and returns the final plan.
5. Write it to `docs/team/reports/<YYYY-MM-DD>-plan-<slug>.md` and show the user the task table. Nothing is built
   until the user approves and runs /hisaab-implement.
