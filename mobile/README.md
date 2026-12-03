# hisabh phone app (Android)

A read-only copy of your money on your phone. The laptop does the work (imports, local AI, answers); the phone
shows Today, Money, People, Investments, budgets and your money story, and works without the laptop.

## How it stays private

- The phone gets its copy **only from your laptop, over your home Wi-Fi**. No server, no account, no cloud.
- The copy is encrypted (AES-GCM) with a key that only this phone has. The key came in the pairing QR code.
- The laptop app still runs on 127.0.0.1. Phone sync is off until you turn it on (Settings > Phone); then a tiny
  listener answers on your Wi-Fi at one read-only path, for paired phones only.
- The app asks for its own 4-digit PIN and locks itself a minute after you leave it.
- The eye button hides amounts and names, for showing the app to someone.

## Install

1. Open <https://github.com/Ankur0310/hisabh/releases/tag/phone-latest> on your Android phone and download
   `hisabh.apk`. Allow installing apps from your browser when Android asks (once).
2. On the laptop: `./run.sh`, then **Settings > Phone > Turn on > Pair a phone**.
3. In the app: choose a PIN, tap **Scan the QR code**. Keep the phone on the same Wi-Fi.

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

## Building it yourself

Needs Node 24, Java 21 and the Android SDK:

```sh
cd mobile && npm ci && npx cap sync android && cd android && ./gradlew assembleDebug
```

The app itself is plain HTML, CSS and JavaScript in `www/` (no framework, no build step); Capacitor wraps it.
