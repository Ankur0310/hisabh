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

## Supported statements

| Source | Kind |
| --- | --- |
| SBI, IDFC First, Kotak | Savings account PDFs |
| SBI Card, SBM ZET, SBM novio | Credit card PDFs |
| INDmoney | Indian stocks (PDF/Excel), mutual funds, US stocks |
| CoinDCX | Crypto trade reports |
| CAMS + KFintech | Mutual fund CAS (summary and detailed) |
| Any bank | CSV / Excel exports with a recognisable header |

## Project layout

| Path | Holds |
| --- | --- |
| `src/pfos/importers` | One reader per statement source, with balance checks |
| `src/pfos/services` | Imports, transfers, investments, insights, plan |
| `src/pfos/tagging` | Rules, learned rules, local AI, Train page logic |
| `src/pfos/web` | FastAPI routes, Jinja2 templates, CSS, bundled Chart.js |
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
