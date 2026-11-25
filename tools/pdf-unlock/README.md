# PDF Unlock

Removes the password from bank and credit card statement PDFs, fully offline.

## One-time setup (Mac Terminal)

```bash
cd ~/Desktop/project_1/tools/pdf-unlock
python3 -m pip install -r requirements.txt
```

## Use

1. Copy the locked PDFs into `input/`.
2. Run:
   ```bash
   cd ~/Desktop/project_1/tools/pdf-unlock
   python3 unlock.py
   ```
3. Type the password when asked (it stays hidden on screen). If several files share a password, it is asked only once.
4. Unlocked copies appear in `output/` as `<name>_unlocked.pdf`.
5. Copy the ones you want to share into `docs/samples/` after hiding personal details.

## Privacy

- Works with no internet. Nothing is uploaded.
- Passwords are never saved to disk; they live only in memory while the tool runs.
- Original files are never changed.
- `input/` and `output/` contain real financial data: they are excluded from git (see the project `.gitignore`). Delete them when you no longer need them.

## Common Indian bank statement passwords

Banks usually tell you the format in the statement email, typically a mix of your name, date of birth, customer ID or the last digits of your mobile/card number.
