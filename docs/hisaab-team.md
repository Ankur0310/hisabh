# The hisaab team: five Claude Code agents for hisabh

A small product-engineering team that audits, plans, debates, builds, reviews and release-checks hisabh. It uses only
Claude Code's own subagents and skills: no framework, no extra packages, nothing installed.

## What is installed

```
CLAUDE.md                         project rules and check commands (every agent reads it)
.claude/settings.json             privacy guard: file tools can't read data folders; push/merge ask first
.claude/hisaab/protocol.md        shared rules, report, rebuttal and decision formats
.claude/agents/hisaab-pm.md           Product Manager
.claude/agents/hisaab-engineer.md     Senior Product Engineer
.claude/agents/hisaab-fintech.md      Fintech Domain Specialist
.claude/agents/hisaab-consumer.md     Consumer Product Reviewer
.claude/agents/hisaab-qa.md           QA and Devil's Advocate
.claude/skills/hisaab-{audit,plan,debate,implement,review,release-check}/SKILL.md
docs/team/reports/                where each run writes its report
```

## The agents

| Agent | Owns | Can edit? |
|---|---|---|
| hisaab-pm | Vision, priorities, roadmap; settles disagreements; measurable acceptance criteria; the final decision | No (read-only, no shell) |
| hisaab-engineer | Architecture, code quality, SQLite schema and migrations, FastAPI routes, React screens; builds approved changes | Only in /hisaab-implement, on a `hisaab/` branch |
| hisaab-fintech | Indian personal finance: statements, cards, UPI, loans, SIPs, net worth, ledger; calculation errors, double counting, privacy | No |
| hisaab-consumer | Onboarding, friction, "would I come back?", missing value; labels simulated opinion vs evidence | No (no shell) |
| hisaab-qa | Bugs, edge cases, regressions; challenges everyone; writes and runs tests; reviews before done | Only `tests/`, only in /hisaab-implement |

All five use the Sonnet model to keep cost down. Change `model:` in an agent file to `opus` for harder work.

## How a run works

The command runs in your main Claude Code session, which acts as the coordinator. Each agent runs as a **separate
subagent**: its own context window, started fresh, seeing only what the coordinator passes it. This is a real
separation of context, but all agents are the same underlying model with different instructions; it is not five
independent people.

1. **Round 1, independent:** the chosen agents start in parallel with the same scope note. None sees another's findings.
2. **Shared format:** every finding has evidence and a label: Verified, Assumption or Hypothesis.
3. **Round 2, rebuttal:** each agent gets the others' round-1 tables and agrees, challenges or adds evidence.
4. **Decision:** the Product Manager gets everything, settles disagreements, and returns one prioritised list.
5. **Report:** written to `docs/team/reports/`.

A subagent in Claude Code can't start other subagents, so the coordinator (your session) passes findings between
rounds. The Product Manager agent decides; it doesn't drive the rounds.

## Commands

| Command | What it does | Changes code? |
|---|---|---|
| `/hisaab-audit <area>` | Independent reports → rebuttal → PM decision on one area | No |
| `/hisaab-plan <feature or report>` | PM drafts, specialists critique, PM finalises tasks and acceptance criteria | No |
| `/hisaab-debate <question>` | 2–4 agents take positions, rebut, PM rules and records dissent | No |
| `/hisaab-implement <approved plan>` | On a new `hisaab/<slug>` branch: engineer builds, QA tests, fix loop, checks run | Yes, on a branch; never pushes |
| `/hisaab-review [range]` | Engineer, QA (runs the tests), fintech if money is touched; PM verdict | No |
| `/hisaab-release-check` | Runs every check for real, QA and fintech review, PM go/no-go | No |

Typical flow: `/hisaab-audit` → `/hisaab-plan` (you approve) → `/hisaab-implement` → `/hisaab-review` →
`/hisaab-release-check` → you push.

The commands only run when you type them; Claude won't start them by itself, because each run starts several agents.

## Cost

An audit typically starts 4 agents, then up to 4 rebuttals, then the PM: about 9 subagent runs. Keep the area
narrow ("card bill payments and transfers", not "the whole app"). Plan, debate and review usually need fewer agents.

## Security

- **Data stays on the machine.** The agents work from code, tests and invented data. They are told never to
  open `~/hisabh-data`, `*.db`, statements or `private/` data folders, and `.claude/settings.json` blocks
  Claude's file tools from reading them.
- **Limit:** the settings block the Read and Edit tools, not every shell command. An agent with a shell could
  still `cat` a file if it ignored its instructions. The commit hook (`tools/dev/check_private.py`) still blocks
  data files and your private terms from being committed.
- **Nothing leaves the machine** except the normal Claude Code conversation: the code an agent reads is sent to
  the Claude model, as in any Claude Code session. No other outside service is used.
- **Git:** only /hisaab-implement edits code, and only on a `hisaab/` branch. Push, merge, hard reset and
  branch deletion ask you first.

## Other agents in this repo

`.claude/agents/` also holds 12 generic agents from an earlier template (product-manager, developer, tester,
ux-designer, reviewers, fixer, ...). The hisaab agents don't use them. Three of them (developer, fixer,
advanced-developer) edit files without asking. If the overlap is confusing, the starter template's four agents
and five skills can be removed.

## Limitations

- Consumer opinions are simulated until you give the team real beta feedback.
- The agents can't use the running app or your phone; they read code. Screen issues need a check in the app.
- New agent or command files are picked up when a Claude Code session starts; restart after editing them.
