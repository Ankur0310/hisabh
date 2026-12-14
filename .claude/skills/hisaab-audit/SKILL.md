---
name: hisaab-audit
description: Read-only multi-agent audit of an area of hisabh, with independent reports, one rebuttal round and a Product Manager decision
argument-hint: "<area to audit, e.g. 'credit card import and transfers'>"
disable-model-invocation: true
---

# /hisaab-audit

Audit this area of hisabh: **$ARGUMENTS** (if empty, ask what to audit; don't audit the whole repo).

This is read-only. No edits to code, tests or data. Follow `.claude/hisaab/protocol.md`.

## Steps

1. **Scope (you, the main session).** Find the files for the area with Grep/Glob. Write a scope note: the files,
   about 10–25 of them, and what each agent should look at. Pick only the agents the area needs (usually
   hisaab-engineer, hisaab-fintech, hisaab-consumer, hisaab-qa).
2. **Round 1: independent.** Start the chosen agents in one message so they run in parallel, each with the same
   scope note and its role's question. Don't pass any agent another's findings. Ask for the protocol's report format.
3. **Round 2: rebuttal.** Collect the significant findings (P0/P1, or ones that contradict each other). Send each
   agent the other agents' round-1 tables, labelled by role, and ask for the rebuttal format. Again in parallel.
   Skip agents with nothing to rebut, and say so.
4. **Decision.** Send hisaab-pm all round-1 and round-2 tables. It settles disagreements and returns the Decision.
5. **Report.** Write `docs/team/reports/<YYYY-MM-DD>-audit-<slug>.md` with: scope, which agents ran (and that each
   ran as a separate subagent), round-1 tables, rebuttals, the decision, what was not checked. No real data in it.
6. Tell the user the top items and the report's path. Changes to code come later through /hisaab-plan and
   /hisaab-implement.
