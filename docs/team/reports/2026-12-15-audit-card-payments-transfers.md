# Audit: card-bill payments and self-transfers (double counting)

Date: 15 Dec 2026 · Command: /hisaab-audit (first test run of the team) · Mode: read-only, no code or data changed

## How this run actually worked

- The coordinator was the main Claude Code session. It scoped the area, passed findings between rounds and
  wrote this report.
- **Round 1 (4 separate subagents, in parallel, none saw the others):** the `hisaab-*` agent types aren't loaded
  until a new session starts, so each role ran as a general-purpose subagent that first read its own
  `.claude/agents/hisaab-*.md` file and followed it. The role files' tool limits were **not** enforced in this
  round; each agent was told to make no edits, and `git status` showed none.
- **Round 2 (rebuttal, 4 separate subagents) and the decision:** by then the real `hisaab-engineer`,
  `hisaab-fintech`, `hisaab-consumer`, `hisaab-qa` and `hisaab-pm` agents had loaded, with their tool limits.
- All agents are the same model (Sonnet) with different instructions: separate contexts, not independent people.
- QA ran experiments on a fresh temporary SQLite database with invented data. The script is in the session's
  scratch folder, not in the repo.
- About 450k subagent tokens in total (round 1 about 340k, round 2 about 100k, PM small).

Scope: `services/transfers.py`, `match/funding.py`, `match/waiting.py`, `domain/calculations.py`,
`domain/money.py`, `ledger/`, `db/models.py`, the transfer routes, the Money and Inbox screens, and the transfer tests.

## Round 1: independent findings (condensed)

### Senior Product Engineer
| # | Finding | Evidence | Label | Sev |
|---|---|---|---|---|
| 1 | Undoing or replacing an import deletes rows by `import_id` only; the partner keeps its transfer link, never re-pairs, and its money vanishes from totals | imports.py:826-836; transfers.py:45 | Verified (reading) | P1 |
| 2 | `unlink` / `drop_card_mirrors` clear the link but leave `txn_type=transfer` | transfers.py:209, 224-231 | Verified (reading) | P1 |
| 3 | Auto-link "sure" signal is loose: bare `CRED` marker, owner alias on one side only | transfers.py:22, 29-34 | Verified logic | P1 |
| 4 | Greedy pairing without a tiebreak or a unique-best check | transfers.py:49-68 | Verified | P2 |
| 5 | `/transfers/confirm` doesn't revalidate client ids | planning.py:56-63 | Verified | P2 |
| 6 | No enforced group size of 2 | transfers.py:71-80; models.py:88 | Verified | P2 |
| 7 | Money is integer paise throughout; re-importing the same statement is de-duplicated | calculations.py:37-62; imports.py:589-594 | Verified | OK |

Tests run: test_d63_card_payments, test_m1_accounting, ledger/test_funding: passed.

### Fintech Domain Specialist
| # | Finding | Evidence | Label | Sev |
|---|---|---|---|---|
| 1 | Card-bill rules know only SBM, SBI Card, "CARDS PAYMENT", CRED CLUB; other issuers' bills may be typed expense and double counted | builtin_rules.py:35-39; transfers.py:22, 45, 90 | Verified code; outcome Hypothesis | P0 |
| 2 | `CRED` matches "CREDIT"/"CREDITED" | transfers.py:22 | Verified | P1 |
| 5 | Owner alias on one side links any same-amount opposite row, including real income | transfers.py:26-35 | Verified code | P1 |
| 7 | No rules for Paytm/Amazon Pay wallet loads or auto-sweep FDs | funding.py:37-43 | Verified (missing) | P1 |
| 8 | Cashback counted as income (inflates savings rate) | builtin_rules.py:272 | Verified | P2 |
| 9 | Net worth subtracts card dues and loans | calculations.py:91-102 | Verified | OK |

### Consumer Product Reviewer (all user claims are simulated opinion: no real users asked)
| # | Finding | Evidence | Label | Sev |
|---|---|---|---|---|
| 1 | "Transfers don't count as spending" is explained only on the 4th tab | MoneyExtras.tsx:272 | Verified text; simulated impact | P2 |
| 2 | Linking looks manual ("Find & link transfers") | MoneyExtras.tsx:274-281 | Hypothesis | P1 → withdrawn in round 2 |
| 3 | The confirm list shows raw narrations and jargon, with no "No" action | MoneyExtras.tsx:287-313 | Verified | P1 |
| 4 | No unlink for auto-matched transfers; the drawer sends users to the Inbox | TransactionEditorDrawer.tsx:171-173 | Verified | P1 |
| 5 | Inbox questions are long and heavy | inbox.py:71; waiting.py:139-153 | Verified | P2 |

### QA and Devil's Advocate
Ran: `.venv/bin/python -m pytest -q -p no:warnings tests/test_d63_card_payments.py tests/test_m1_accounting.py
tests/ledger/test_funding.py tests/ledger/test_waiting.py`: 42 passed. Untested cases listed: same-amount
ties, month/year end, double import, unlink then re-import, refund equal to a bill, partial payments, card added
later, payment on the statement end date, mirror in a gap between statements, mirror dropped without a matching row.

## Round 2: rebuttals

- **Consumer withdrew finding 2:** `import_followup.py:14,19` runs `auto_link` and `sync_card_payments` after
  every import (Gmail auto-import too); only "maybe" pairs wait for the button.
- **Engineer conceded "totals are safe" in part:** the fallback tagger (`l8_inbox.py:28-36`) types a UPI card-bill
  row as expense.
- **Fintech narrowed `CRED`:** it only counts when one side is a credit-card account. It also corrected QA:
  startup runs only the card steps, not `auto_link`.
- **QA's experiments on a temp DB with invented data:**
  - A, **verified true**: "UPI/HDFC CREDIT CARD BILL PAYMENT" and an ICICI UPI bill → `expense` "UPI Payment";
    "NEFT-AXIS CARD PAYMENT" → `unclassified`. So UPI-paid non-SBI card bills are counted twice (until reviewed).
  - B, **verified true**: after `unlink`, the next `auto_link` re-links the same pair (`{'linked': 1}`); the undo
    doesn't stick.
  - E, **verified false** bank-to-bank ("CREDIT INTEREST" is only suggested); **verified true** card-side (a card
    "CREDITED REFUND" auto-linked to an unrelated same-amount bank payment).
- Engineer: the mirror gap (F) is real but narrow (needs a skipped statement; totals unaffected); the strict `>` on
  the statement end date is correct.

## Decision (Product Manager)

| Priority | Item | Owner | Acceptance criteria | Why |
|---|---|---|---|---|
| P1, first run | Unlink sticks: reset `txn_type` to unclassified in `unlink` and `drop_card_mirrors`; `auto_link` skips rejected pairs | Engineer, QA tests | Link → unlink → `auto_link` gives `{'linked': 0}`; rows show in totals or review; no `transfer` type left; rejection survives a re-run of `sync_card_payments`; existing transfer tests pass (run and shown) | B verified by experiment; small fix |
| P1, second run | Card-bill rules for any issuer (UPI and NEFT) | Engineer, fintech review | HDFC/ICICI/Axis UPI and NEFT test rows end as transfer or pairable, never expense; ordinary UPI merchants unchanged | A verified by experiment |
| P2 | Card-side refund/credit rows only suggested, never auto-linked | Engineer | "CREDITED REFUND MERCHANT" + same-amount bank UPI → suggested | E verified, narrow |
| P2 | Undoing an import clears the partner's link | Engineer | Undo → re-import → rows re-pair, no orphan | D read, not run |

Settled: A is P1, not P0 (NEFT/BBPS still pair; rows are flagged for review). B: both the engineer and QA were
right. C: dropped. E: narrowed. F: deferred.

Out of scope: the transfer review strip and jargon clean-up (consumer's G), a "No" action, an unlink button in the
drawer, the mirror gap, the AI and learned tagger layers, any real data.

Open questions for the owner:
1. Have you seen a card bill counted twice in your own data? Which issuer, paid by UPI, NEFT or auto-debit?
2. Is the transfer review strip worth a later run once the logic is fixed?
3. Do beta users mostly pay card bills by UPI? (Hypothesis.)

## Not checked

The AI and learned tagging layers; SMS import; `waiting.py` internals; the frontend in a browser; the mobile app;
the full test suite (only the in-scope transfer tests ran).
