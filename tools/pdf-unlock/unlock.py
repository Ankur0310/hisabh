#!/usr/bin/env python3
"""
PDF Unlock — removes the password from bank / credit card statement PDFs.

- Runs fully offline on your laptop. Nothing is uploaded anywhere.
- Passwords are typed in hidden, kept in memory only for this run, never saved.
- Originals are never changed. Unlocked copies go to the output folder.

Usage:
    python3 unlock.py                       # uses ./input and ./output
    python3 unlock.py --input X --output Y  # custom folders
"""

import argparse
import getpass
import sys
from pathlib import Path

try:
    import pikepdf
except ImportError:
    sys.exit("pikepdf is not installed. Run:  python3 -m pip install -r requirements.txt")

HERE = Path(__file__).resolve().parent


def try_unlock(src: Path, dst: Path, passwords) -> bool:
    """Try each password; on success save an unencrypted copy to dst."""
    for pw in passwords:
        try:
            with pikepdf.open(src, password=pw) as pdf:
                pdf.save(dst, encryption=False)
            return True
        except pikepdf.PasswordError:
            continue
    return False


def main() -> None:
    ap = argparse.ArgumentParser(description="Remove passwords from statement PDFs (offline).")
    ap.add_argument("--input", type=Path, default=HERE / "input", help="folder with locked PDFs")
    ap.add_argument("--output", type=Path, default=HERE / "output", help="folder for unlocked PDFs")
    args = ap.parse_args()

    in_dir, out_dir = args.input, args.output
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    pdfs = sorted(p for p in in_dir.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    if not pdfs:
        print(f"No PDFs found in {in_dir}. Put your locked statements there and run again.")
        return

    known = [""]  # "" = not password-protected; passwords that worked get added (memory only)
    done, skipped, failed = [], [], []

    for src in pdfs:
        dst = out_dir / f"{src.stem}_unlocked.pdf"
        if dst.exists():
            skipped.append(src.name)
            continue

        # Banks often reuse one password across months, so try known ones first.
        if try_unlock(src, dst, known):
            done.append(src.name)
            continue

        while True:
            pw = getpass.getpass(f"Password for {src.name} (press Enter to skip): ")
            if not pw:
                failed.append(src.name)
                break
            if try_unlock(src, dst, [pw]):
                known.append(pw)
                done.append(src.name)
                break
            print("  Wrong password, try again.")

    print("\nSummary")
    print(f"  Unlocked : {len(done)}")
    for n in done:
        print(f"    - {n}")
    if skipped:
        print(f"  Already done (skipped): {len(skipped)}")
    if failed:
        print(f"  Not unlocked: {len(failed)}")
        for n in failed:
            print(f"    - {n}")
    print(f"\nUnlocked files are in: {out_dir}")


if __name__ == "__main__":
    main()
