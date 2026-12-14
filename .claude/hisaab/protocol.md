# Hisaab team protocol

Shared by the five hisaab agents and the six /hisaab-* commands. Read it before you start.

## Ground rules (from CLAUDE.md, repeated because they matter most)

- Real financial data never leaves this machine. Do not read `~/hisabh-data`, `~/pfos-data`, `*.db` files,
  statements, `private/pfos-data`, `private/sample-statements`, `private/datasets` or `private/legacy-docs`.
  Work from code, tests and invented data only.
- Never print, quote or invent-then-present real names, account numbers, PAN, dates of birth or amounts from statements.
- Never send code or data to an outside service. No web uploads, no cloud AI.
- Audit, plan, debate and review are read-only: no edits to `src/`, `frontend/`, `mobile/`, `tests/` or data.
- Only /hisaab-implement changes code, only on a `hisaab/...` branch, never on `main`. Nobody pushes or merges.
- Never say a check passed unless you ran it in this session and saw it pass. Say "not run" otherwise.

## How the team works

1. **Independent first.** In round 1 each agent analyses alone and does not see the others' conclusions.
2. **One report format** (below) for every finding.
3. **Rebuttal round.** For significant findings each agent sees the others' round-1 reports (by role) and
   must agree, challenge or add evidence. At least one rebuttal round for any significant decision.
4. **Facts apart from guesses.** Every finding is labelled Verified, Assumption or Hypothesis.
5. **Disagreements go to the Product Manager**, who decides and records why.
6. **One final prioritised decision** per run, from the Product Manager.

Keep it cheap: only call the agents a question needs; cap reports at about 450 words; read the files you need,
not the whole repo.

## Report format (round 1)

```
### <Role>: <scope>
Summary: <two lines>

| # | Finding | Evidence (file:line, test, command run) | Label | Severity | Recommendation |
|---|---------|------------------------------------------|-------|----------|----------------|

Label: Verified (seen in code or a command run here) | Assumption (believed, not checked) | Hypothesis (to test)
Severity: P0 money wrong / data loss / privacy leak | P1 user-visible bug or big friction | P2 improvement | P3 nice to have
Not checked: <what you did not look at>
```

The Consumer Product Reviewer also marks each claim about users as **Simulated opinion** (reasoning about users)
or **Evidence** (a real source the user gave, such as beta feedback). Without evidence, it is simulated.

## Rebuttal format (round 2)

```
### <Role> rebuttal
| Finding (role #) | Agree / Challenge / Add | Why (evidence) |
```

## Decision format (Product Manager)

```
## Decision
| Priority | Item | Owner role | Acceptance criteria (measurable) | Why |
Disagreements and how they were settled:
Open questions for the owner:
```
