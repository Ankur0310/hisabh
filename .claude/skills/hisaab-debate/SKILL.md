---
name: hisaab-debate
description: Settle one hisabh product or engineering question with independent positions, a rebuttal round and a Product Manager ruling
argument-hint: "<the question, e.g. 'should SMS or statements win when they disagree?'>"
disable-model-invocation: true
---

# /hisaab-debate

Question: **$ARGUMENTS**

Read-only. Follow `.claude/hisaab/protocol.md`.

## Steps

1. **Frame (you).** Restate the question in one line, list the options, and pick the 2–4 agents whose role bears
   on it. Find the relevant code.
2. **Positions, independently.** In one message, ask each chosen agent for its position: the option it picks,
   its reasons, and each reason labelled Verified / Assumption / Hypothesis. No agent sees another's position.
3. **Rebuttal.** Send each agent the others' positions (by role). Each answers: what it agrees with, what it
   challenges and why, and whether it changes its pick. Add a second rebuttal only if positions moved and still
   conflict.
4. **Ruling.** Send everything to hisaab-pm. It rules, records the dissent, and lists what evidence would change
   the ruling.
5. Write `docs/team/reports/<YYYY-MM-DD>-debate-<slug>.md` and give the user the ruling in a few lines.
