# Debate: is hisabh ready for a closed beta?

Date: 15 Dec 2026 · Command: /hisaab-debate · Mode: read-only. No code or data was changed. Agents wrote throwaway scripts
only in the session's scratch folder.

Question: a closed beta for 20–50 invited strangers, free, on laptop and Android. Options: 1 go now, 2 go after
a must-fix list, 3 not yet.

How it ran: the real `hisaab-engineer`, `hisaab-fintech`, `hisaab-consumer` and `hisaab-qa` agents each took a
position on their own (round 1), then answered the others (round 2), and `hisaab-pm` ruled. They are separate
contexts of one model (Sonnet), not independent people. Consumer claims are simulated opinion, because no real
users were asked. About 230k subagent tokens.

## Round 1: positions

| Role | Option | Main reasons |
|---|---|---|
| Engineer | 2 | Install, update and APK all download from a repo the owner's notes call private, so strangers would get a 404 (install.sh:4, 96; tools/install/hisabh:130; phone-apk.yml:93-96). `hisabh update` follows main HEAD (install.sh:12). The APK is debug-signed unless the keystore secret is set, so a later update can't install over it (phone-apk.yml:64). Bug reports need GitHub. Good: migrations back up first (db/migrate.py:35-47), a failed update restores the old app, and the app listens on 127.0.0.1 only. |
| Fintech | 2 | The three verified money bugs from the earlier audit. No tuned HDFC/ICICI/Axis readers. Minimum PIN length is 4 (config.py:26). Android allowBackup and cleartext are on (AndroidManifest.xml:5-6). Good: scrypt PIN hash, Fernet vault, PAN masked. |
| Consumer | 2 | Terminal install suits only hand-picked tech-comfortable people. The first import may fail for HDFC/ICICI/Axis users. Today's empty screen offers no sample data. Feedback needs GitHub. The Inbox question wall is the likely drop-off point. |
| QA | 3 | **Ran the full suite: 9 failures** (d59_history, known_merchants, loans, m1_web, monthly_imports ×3, onboarding, similar). ruff: clean. mypy: no issues in 168 files. Money bugs are not fixed. |

## Round 2: rebuttals

- **Engineer ran the failures.** 8 of 9 are a test-environment cause. Ollama runs on this laptop (tagging/ai.py:10),
  so an import starts a real AI job, the engine state stays "running", and the ledger rebuild is skipped
  (main.py:85, engine.py:286). With the AI host pointed at a dead port, those 8 pass (verified). **test_onboarding
  still fails**: after the first import, Today is empty (tests/test_onboarding.py:40). The cause was not found, so it
  may be a real first-import bug. Side risk: a real user running Ollama may see a stale ledger until the job ends.
- **Fintech** checked the phone sync. It uses AES-GCM with a random nonce, hashed tokens and per-IP rate limits
  (phone_sync.py:120, 350-369, 408-471), so Fintech **dropped** its sync concern. It downgraded the PIN to P2, held
  allowBackup, and said limiting invitees by bank doesn't remove the double count.
- **QA** fed the app invented unrecognised CSV and PDF files. Each gives a clear error message, with no crash and no
  silent skip (verified at the parser level). QA moved to option 2, but only with a hard yes/no gate, and estimated
  1–1.5 weeks of work.
- **Consumer** (simulated): wrong totals make people leave, not report, so fix the money bugs before any
  invite. Proposes a small first beta that the owner supports in person.

## Ruling (Product Manager): option 2

**Beta shape:** 8–10 people the owner knows, at least 3 non-technical, macOS laptop only. The owner screen-shares
each install (about 15 minutes). One WhatsApp group, plus a 5-question form on day 3 and day 14. Grow toward
20–50 only after the gate is met and people come back in week 2. Include 3–4 HDFC/ICICI/Axis users on purpose,
told it is an experiment.

**Gate (all must be yes, otherwise no-go)**

| # | Item | Owner | Acceptance criteria |
|---|---|---|---|
| G0 | First import works | Engineer | test_onboarding passes (fix it if it's a real bug); an autouse fixture in tests/conftest.py blocks the local AI; each test file is green |
| G1 | Card bill counted once | Fintech + Engineer | A UPI-paid HDFC/ICICI/Axis card bill counts once, with a regression test |
| G2 | Unlink sticks; a refund doesn't auto-link to an unrelated payment | Fintech + Engineer | Tests for both |
| G3 | Strangers can install | Engineer | Download works without a login on a clean machine; `hisabh update` follows a tagged beta ref |
| G4 | Clean-machine Mac run | QA | Install, first import and update on a fresh user account |
| G5 | Feedback without GitHub | PM | WhatsApp group and form exist; the password screen says why the password is needed and where it is stored |

**Fix during the beta:** a "questions left" counter, a sample-data button (kept apart from the real ledger),
tuned HDFC/ICICI/Axis readers, minimum PIN 6, allowBackup=false, the stale ledger while Ollama runs.

**Out of scope:** Android (until the APK is signed and the manifest fixed), Windows and Linux, the paid tier,
Gmail setup (stays optional), gamification.

**Effort:** an estimate, not measured: about 1–1.5 weeks. G0's cause is unknown and could take longer.

Settled:
- QA's "not yet" became gate item G0, and QA agreed.
- Limiting invitees by bank doesn't remove the double count, so it gets fixed.
- Android is out for the first beta.

## Open questions for the owner

1. Is the GitHub repo really private? Public repo or a release download?
2. Is the APK keystore secret set (only matters when Android comes back)?
3. Which banks do the invitees use? Do at least 3 non-technical invitees have Macs?
4. Can you give each person about 15 minutes for the install?

## Not checked

- The cause of the onboarding failure.
- Whether the full suite is green with the AI blocked (only the failing files were rerun).
- Whether the web screen shows the parser's error message.
- Any installer on a clean machine; Windows; Linux; the phone app.
- Real statements from HDFC, ICICI or Axis.
