"""Pre-commit guard: refuse files that could hold real financial or personal data.

1. Blocks data-like files (statements, databases, spreadsheets) and anything under private/ or data/.
2. If private/denylist.txt exists (git-ignored, one term per line), blocks staged files containing any term,
   e.g. real names, UPI ids, account numbers. The list itself never enters the repo.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BLOCKED = re.compile(r"(^|/)(private|data|pfos-data|verification)/|\.(pdf|db|sqlite|xlsx|xls|csv)$", re.I)
DENYLIST = Path("private/denylist.txt")
# Public on purpose: the GitHub handle in the repo's own address (install line, Feedback link).
# Only this exact handle is allowed; the terms inside it stay blocked everywhere else.
ALLOWED = ("ankur0310",)


def main(paths: list[str]) -> int:
    terms = []
    if DENYLIST.exists():
        terms = [t.strip().lower() for t in DENYLIST.read_text().splitlines() if t.strip() and not t.startswith("#")]
    bad = []
    for p in paths:
        if BLOCKED.search(p):
            bad.append(f"{p}: private or data file")
            continue
        try:
            text = Path(p).read_text(errors="ignore").lower()
            for ok in ALLOWED:
                text = text.replace(ok, " ")
        except (IsADirectoryError, FileNotFoundError):
            continue
        hits = [t for t in terms if t in text]
        if hits:
            bad.append(f"{p}: contains {len(hits)} private term(s) from private/denylist.txt")
    for line in bad:
        print(f"BLOCKED  {line}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
