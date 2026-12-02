# hisabh

**Where did my money go?** hisabh reads your bank, credit card and investment statements on your own
computer, checks every line against the balances the bank printed, sorts them, and asks you only what it
cannot work out. No bank login, no cloud, no account to create.

![Today in hisabh, with an invented person's money](src/pfos/web/static/tour/today.jpg)

## Install

One command. It installs everything it needs, adds a `hisabh` command (and a hisabh app on a Mac), and
opens the app in your browser.

**macOS or Linux** (Terminal):

```bash
curl -fsSL https://raw.githubusercontent.com/Ankur0310/hisabh/main/install.sh | sh
```

**Windows** (PowerShell, preview):

```powershell
powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/Ankur0310/hisabh/main/install.ps1 | iex"
```

Then:

| Command | Does |
| --- | --- |
| `hisabh` | Starts the app if needed and opens http://127.0.0.1:8765 |
| `hisabh samples` | Makes ten sample statements for an invented person, to try it before using your own |
| `hisabh ai` | Optional: sets up the local AI (Ollama, about 5 GB) that sorts what the rules can't |
| `hisabh update` | Gets the latest version; your data is kept |
| `hisabh stop`, `hisabh uninstall` | Stop it; remove the app (your data is kept) |

## Private by design

- The app listens on `127.0.0.1` only: no other device can open it, and nothing is uploaded.
- Your data lives in `~/hisabh-data` on your computer, behind a PIN.
- The optional AI runs on your computer through [Ollama](https://ollama.com). No cloud AI sees your
  transactions.
- Feedback goes out only when you choose: the app shows you the exact text, then opens it in your browser.

## First run

A new person goes through seven steps, then lands on Today:

1. Profile: name and PIN.
2. Tour: one stop per view (Today, Inbox, Money, People, Investments, Plan, Reports, Import
   statements), shown with an invented person; skippable, and open again from Settings.
3. Accounts: tick banks, cards, stocks, mutual funds (one CAMS + KFintech statement), crypto, bonds,
   cash, or add any other account anywhere, in any currency.
4. Statements: add every statement per account; locked PDFs ask for their password once.
5. Reading: rules first, then the local AI; anything unsure becomes an Inbox question.
6. People: say once who each person is (family, friend, my own account, work); that becomes the rule.
7. Your statement: balances match the statements, every row is placed once, every entry balances,
   with money in, spent, invested and kept for each month.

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
| A loan you are repaying (education, home, car) | Amount owed, rate and EMI typed once; EMIs from any account are found by the loan number's last digits and split into interest and principal |

Accounts can be in any currency (CAD, USD, GBP, EUR, AED, SGD, AUD). Amounts stay in their own currency;
totals show in rupees at the rate you set in Settings.

## Feedback

Use **Feedback** in the app's menu, or [open an issue](https://github.com/Ankur0310/hisabh/issues/new).
Please leave out account numbers and statements.

## For developers

```bash
# needs uv: curl -LsSf https://astral.sh/uv/install.sh | sh
./run.sh          # starts http://127.0.0.1:8765 from this checkout
./test.sh         # lint, format, type checks and tests (same as CI)
uv run python tools/demo/make_statements.py ~/Desktop/sample-statements   # sample PDFs
```

Data goes to `~/hisabh-data` (or `~/pfos-data` if you already have one); set `PFOS_DATA_DIR` to use
another folder. All Python runs through `uv`; the macOS system `python3` is too old.

### Project layout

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

### The starting layer

A new install already knows common Indian merchants and how UPI lines read, before it has learned
anything from you:

- [`merchants/`](merchants/README.md): the public merchant database, about 575 Indian merchants in one JSON
  file per category group (food, bills, health...), read on the laptop with no server call. 68 come with UPI
  handles from the synthetic [finee dataset](https://huggingface.co/datasets/Ranjit0034/finee-dataset)
  (Apache-2.0); the rest are well-known brands added by name. Add a shop with a one-line pull request; CI
  checks the format. Payment gateways (Razorpay, PayU...) are listed in `merchants/gateways.json` and never
  filed as the merchant.
- Shop or person is decided by the part of the UPI handle before the @ (`paytmqr…`, `q12345…`, `blinkit` are
  shops; `ramesh44` is a person). The app after the @ (`@ybl`, `@paytm`) is used by both, so it decides nothing.
- `tagging/starter.py`: worked examples shown to the local AI, including small local shops (chai stall,
  chemist, kirana) that no list can know.
- Payments to people skip the AI: a statement line can't show a loan from family money, so the app asks you.
- Your rule for a shop also covers a near-identical name (`NEW BALAJI MEDICAL` / `...MEDICALS`), using
  rapidfuzz; never for people.
- Before the AI, a payee that reads like ones you already answered gets your answer. With nomic-embed-text in
  Ollama this compares meaning; without it, only near-identical spellings count.
- `tools/dev/ai_eval.py --mine --ai` scores all of this on the rows you reviewed, read-only and on your laptop.

### Roadmap

| Phase | Work | Gate |
| --- | --- | --- |
| 0 Foundation | Repo, src layout, ruff, mypy, pre-commit, CI, private data outside the repo | All tests pass in CI |
| 1 Ledger core | Double-entry journal, people, obligations, event log | Every balance equals V0 to the paisa |
| 2 Engines | Reader plug-ins, transfer and settlement matching, split bills | All split edge cases pass |
| 3 Public | JSON API, CLI, demo data, docs | A fresh clone runs the demo in one command |
| 4 AI | Classifier pipeline, evaluation harness, embeddings, active learning | 70–80%+ auto-tagged for a new user |

### Privacy rules for contributors

- Never commit statements, databases or spreadsheets. `.gitignore` and the `check-private`
  pre-commit hook block them.
- Tests use invented names and synthetic statements only.
