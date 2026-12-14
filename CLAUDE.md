# hisabh

A private, local-first personal finance planner for India. Laptop web app (FastAPI + React SPA, Python package
`pfos`) and an Android app (Capacitor + Chaquopy running the same Python engine). No servers, no bank login, no
cloud AI on real data.

## Where things are

- Python: `src/pfos/` (services, importers, web routes). Tests: `tests/`.
- Screens: `frontend/src/`. The build output `src/pfos/web/spa/` is committed: rebuild it after screen changes.
- Phone app: `mobile/`.
- Data lives outside the repo in `~/hisabh-data` (finance.db, statements, backups). Never copy it into the repo.

## Commands

```bash
./run.sh                                              # the app at http://localhost:8765
.venv/bin/python -m ruff check src tests
.venv/bin/python -m ruff format --check src tests
PYTHONPATH=src .venv/bin/python -m mypy src
.venv/bin/python -m pytest -q tests/test_<area>.py    # run per file: the full suite is long
cd frontend && npm run build                          # type check + build into src/pfos/web/spa
```

Commits run pre-commit hooks from the venv: `PATH="$PWD/.venv/bin:$PATH" git commit ...`

## Rules (always)

- Data stays on the owner's devices. No cloud AI on real data; image or AI tools only on 127.0.0.1.
- Never type the owner's passwords, PINs, app passwords, PAN or date of birth; the owner enters them in the app.
- No real names in code, tests or screenshots: invented data only. The check-private hook blocks real names.
- Financial adviser files (Excel, PDFs) and statements are never committed.
- Test or analysis scripts go in git-ignored `private/`. Checks on real data run on temp copies and print counts
  only, never rows.
- Back up the database before changing it; show rows before changing data the owner tagged; never delete data
  without an explicit yes.
- Don't push: the owner pushes. CI builds the APK.
