# hisabh phone app (Android)

The full hisabh app on your phone: the same engine and pages as the laptop (Python, run inside the app by
Chaquopy), with its data in the app's own private folder. It syncs both ways with your laptop over your home
Wi-Fi: statements you import and answers you give on either device reach the other; if the same thing was
changed on both, the newer change wins and both devices list what was overridden.

What the phone doesn't do: the local AI (too heavy for a phone; rules, the merchant list and your past answers
still sort most lines, and the laptop's AI takes the rest after a sync) and unlocking password-protected files
(save an unlocked copy first, or import those on the laptop).

## How it stays private

- No server, no account, no cloud: the phone and the laptop talk directly, on the same Wi-Fi.
- What travels is encrypted (AES-GCM) with a key only that phone and the laptop have (from the pairing code).
- The engine inside the app answers on 127.0.0.1 only, inside the phone. The laptop app still runs on
  127.0.0.1; with phone sync on, a small listener answers paired phones on your Wi-Fi at two paths only.
- The app has its own PIN, like the laptop.

## Install

1. Open <https://github.com/Ankur0310/hisabh/releases/tag/phone-latest> on your Android phone and download
   `hisabh.apk`. Allow installing apps from your browser when Android asks (once).
2. On the laptop: `./run.sh`, then **Settings > Phone > Turn on > Pair a phone**.
3. In the app: set up your name and PIN, then Settings > Phone: paste the pairing text (on the laptop, open
   "Can't scan? Copy the pairing text") and tap **Pair and sync**. Keep the phone on the same Wi-Fi.

From then on the app syncs each time you open it at home. Away from home it shows the last copy and says when it
was made. The first time, macOS may ask whether Python may accept incoming connections: allow it.

## Updates keep your pairing (one-time setup)

GitHub builds the APK whenever `mobile/` changes. So that each new APK installs over the old one, the build signs
it with the same key every time. Add two repository secrets once (GitHub > Settings > Secrets and variables >
Actions > New repository secret), from the files in `private/phone-signing/` on your laptop:

- `HISABH_KEYSTORE_BASE64`: the contents of `HISABH_KEYSTORE_BASE64.txt`
- `HISABH_KEYSTORE_PASSWORD`: the contents of `HISABH_KEYSTORE_PASSWORD.txt`

Or from a terminal with the GitHub CLI:

```sh
gh secret set HISABH_KEYSTORE_BASE64 < private/phone-signing/HISABH_KEYSTORE_BASE64.txt
gh secret set HISABH_KEYSTORE_PASSWORD < private/phone-signing/HISABH_KEYSTORE_PASSWORD.txt
```

Keep `private/phone-signing/` safe and out of git (it is git-ignored). Without the secrets the build still works,
but debug-signed: to update you uninstall the old app first and pair again.

## Updating the app

In the app: More > Phone and sync > App updates > **Check for updates**, then **Update now**. It downloads the
newest hisabh.apk from the phone-latest release and opens Android's installer; tap Update there. Your data,
PIN and pairing stay. The first time, Android asks you to allow updates from hisabh. This works only when
every build is signed with the same key (the two secrets above); the app says so if a build wasn't.

## Building it yourself

Needs Node 24, Java 21 and the Android SDK:

```sh
cd mobile && npm ci && npx cap sync android && cd android && ./gradlew assembleDebug
```

`www/` is the start screen (it waits for the engine, then opens it) and, in a browser, a read-only viewer.
The engine is `../src/pfos` with `python/requirements-phone.txt`; the CI job "phone-engine" runs the whole test
suite with exactly those packages. `android/` is the Capacitor wrapper with Chaquopy; MainActivity starts the
engine (`pfos.phone.start`). The build copies `../merchants` into `src/pfos/_merchants` first.
