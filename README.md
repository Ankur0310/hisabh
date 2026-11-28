# Personal Finance OS

A private, local-first personal finance app for Indian bank, credit card and investment statements.
It imports statements, checks every row against the printed balances, tags each transaction
(rules first, then a local AI model), and shows balances, investments, insights and a financial plan.

Everything runs on your own computer: the server listens on `127.0.0.1` only, the AI runs locally
through [Ollama](https://ollama.com), and no data leaves the machine.

> Status: being rebuilt around a double-entry ledger (see Roadmap). V0 works and its balances are
> verified against real statements.

## Quick start

```bash
# needs uv: curl -LsSf https://astral.sh/uv/install.sh | sh
./run.sh          # starts http://127.0.0.1:8765; first visit sets your name and PIN
./test.sh         # lint, format, type checks and tests (same as CI)
```

Your data (database, backups, statements) is stored in `~/pfos-data`, outside the repo.
Set `PFOS_DATA_DIR` to use another folder.

All Python runs through `uv` (Python 3.12 and the project's packages); the macOS system
`python3` is too old. Run any tool as `uv run python tools/...`.

### Ledger preview (owner's private data, during the rebuild)

```bash
bash tools/dev/run_preview.sh --rebuild   # rebuild from project_1's data, then http://127.0.0.1:8766
bash tools/dev/run_preview.sh             # start again without rebuilding
```

## Try it with sample statements

```bash
uv run python tools/demo/make_statements.py ~/Desktop/sample-statements
```

Ten PDFs for an invented person (Riya Kapoor): an HDFC savings account and three credit cards over three
months, with rent, salary, SIPs, a parent, a loan to a friend that comes back, and a friend paying their
share of a dinner. `README.txt` in that folder says which file goes to which account.

## First run

A new person goes through seven steps, then lands on Today:

1. Profile: name and PIN.
2. Tour: one stop per view (Today, Inbox, Money, People, Investments, Plan, Reports, Import
   statements), shown with the invented sample person; skippable, and open again from Settings.
3. Accounts: tick banks, cards, stocks, mutual funds (one CAMS + KFintech statement), crypto, bonds, cash.
4. Statements: add every statement per account; locked PDFs ask for their password once.
5. Reading: rules first, then the local AI; anything unsure becomes an Inbox question.
6. People: say once who each person is (family, friend, my own account, work); that becomes the rule.
7. Your statement: the ledger is built and checked (balances match statements, every row placed once,
   every entry balances), with money in, spent, invested and kept for each month.

## The screens

Seven views, plus Import statements and Settings at the foot of the menu:

| View | What it answers |
| --- | --- |
| Today | How much you have, where this month's income went, who owes you, what needs an answer |
| Inbox | Every question in one queue: where money went, friends' shares of bills, people to name or join, payees to categorise. One open at a time, keyboard J / K / Y |
| Money | Each account's lines with the statement text, what each line went to and the running balance |
| People | One person across every name and UPI id, what they owe and the history behind it |
| Investments, Plan, Reports | Money put in by platform; budgets, goals and the plan; reports and the money story |

Type is Anek Latin (Ek Type, SIL Open Font License), served from the app itself. The colours come
from Indian banknotes, and chart colours are checked for colour-blind separation.

## Supported statements

| Source | Kind |
| --- | --- |
| SBI, IDFC First, Kotak | Savings account PDFs |
| SBI Card, SBM ZET, SBM novio | Credit card PDFs |
| INDmoney | Indian stocks (PDF/Excel), mutual funds, US stocks |
| CoinDCX | Crypto trade reports |
| CAMS + KFintech | Mutual fund CAS (summary and detailed) |
| Any bank, anywhere (UCO, HDFC, a Canadian bank…) | General reader: PDF with a date per row and a running balance (every row checked against it), or a CSV / Excel export |
| Any credit card | General card reader: PDF rows ending in an amount ("Cr" = payment), totals checked when printed; or CSV / Excel |
| Anything without statements (PPF, bonds, a foreign account) | Value typed in by you, updated any time |

Accounts can be in any currency (CAD, USD, GBP, EUR, AED, SGD, AUD). Amounts stay in their own currency;
totals show in rupees at the rate you set in Settings.

## Project layout

| Path | Holds |
| --- | --- |
| `src/pfos/importers` | One reader per statement source, with balance checks |
| `src/pfos/services` | Imports, transfers, investments, insights, plan |
| `src/pfos/tagging` | Rules, learned rules, local AI, Train page logic |
| `src/pfos/web` | FastAPI routes, Jinja2 templates, CSS, bundled Chart.js and font |
| `src/pfos/views` | What the Today, Inbox and Money screens show, read from the ledger |
| `src/pfos/db`, `src/pfos/domain` | Tables, migrations, money in paise, transaction types |
| `tests/` | Tests on synthetic statements only |
| `tools/` | PDF unlock, local AI setup, verification checklist, dev checks |

## Roadmap

| Phase | Work | Gate |
| --- | --- | --- |
| 0 Foundation | Repo, src layout, ruff, mypy, pre-commit, CI, private data outside the repo | All tests pass in CI |
| 1 Ledger core | Double-entry journal, people, obligations, event log | Every balance equals V0 to the paisa |
| 2 Engines | Reader plug-ins, transfer and settlement matching, split bills | All split edge cases pass |
| 3 Public | JSON API, CLI, demo data, docs | A fresh clone runs the demo in one command |
| 4 AI | Classifier pipeline, evaluation harness, embeddings, active learning | 70–80%+ auto-tagged for a new user |

## Privacy rules for contributors

- Never commit statements, databases or spreadsheets. `.gitignore` and the `check-private`
  pre-commit hook block them.
- Tests use invented names and synthetic statements only.
