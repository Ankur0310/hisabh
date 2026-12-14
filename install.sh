#!/bin/sh
# Install hisabh on macOS or Linux with one command:
#
#   curl -fsSL https://raw.githubusercontent.com/Ankur0310/hisabh/beta/install.sh | sh
#
# It puts the app in ~/.hisabh, adds a `hisabh` command (and a hisabh app on a Mac), then opens it in
# your browser. Your money data lives in ~/hisabh-data and never leaves this computer.
# Running the same command again updates the app and keeps your data.
set -eu

REPO="${HISABH_REPO:-Ankur0310/hisabh}"
REF="${HISABH_REF:-beta}"  # testers follow beta, moved on purpose for a release; main has work in progress
HISABH_HOME="${HISABH_HOME:-$HOME/.hisabh}"
BIN="${HISABH_BIN:-$HOME/.local/bin}"
APP="$HISABH_HOME/app"

PORT="${PFOS_PORT:-8765}"
WAS_RUNNING=""

bold() { printf '\n\033[1m%s\033[0m\n' "$*"; }
fail() {
    printf '\nhisabh could not be installed: %s\n' "$*" >&2
    printf 'Tell us what happened: https://github.com/%s/issues/new\n' "$REPO" >&2
    if [ -n "$WAS_RUNNING" ] && [ -x "$BIN/hisabh" ]; then # an update stopped it: start the old version again
        "$BIN/hisabh" start >/dev/null 2>&1 || true
    fi
    exit 1
}

# Close the browser tabs showing hisabh, so an update doesn't leave a tab on a stopped app and then open a
# second one. Only tabs on this computer's hisabh address; only browsers already open. A Mac asks once
# whether the terminal may control the browser: without that, the tabs stay open, nothing else changes.
close_tabs() {
    [ "$OS" = mac ] || return 0
    for b in "Google Chrome" "Brave Browser" "Microsoft Edge" "Safari"; do
        pgrep -xq "$b" 2>/dev/null || continue
        osascript >/dev/null 2>&1 <<OSA || true
tell application "$b"
    repeat with w in (every window)
        repeat with t in (reverse of (every tab of w))
            set u to URL of t
            if u starts with "http://127.0.0.1:$PORT" or u starts with "http://localhost:$PORT" then close t
        end repeat
    end repeat
end tell
OSA
    done
}

case "$(uname -s)" in
Darwin) OS=mac ;;
Linux) OS=linux ;;
*) fail "this installer is for macOS and Linux. On Windows, use the PowerShell line in the README." ;;
esac
for tool in curl tar; do command -v "$tool" >/dev/null 2>&1 || fail "$tool is missing on this computer"; done
mkdir -p "$HISABH_HOME" "$BIN"
PATH_BEFORE="$PATH"
export PATH="$BIN:$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

# ---------------------------------------------------------------- 1. uv (runs Python for the app)
bold "1/4  Getting the Python tools"
if command -v uv >/dev/null 2>&1; then
    UV=uv
    echo "Already here: $(uv --version)"
else
    if curl -LsSf https://astral.sh/uv/install.sh 2>/dev/null | env UV_INSTALL_DIR="$BIN" UV_NO_MODIFY_PATH=1 sh >/dev/null 2>&1 &&
        command -v uv >/dev/null 2>&1; then
        UV=uv
    elif command -v python3 >/dev/null 2>&1 &&
        { python3 -m pip install --user --quiet uv 2>/dev/null ||
            python3 -m pip install --user --quiet --break-system-packages uv 2>/dev/null; } &&
        python3 -m uv --version >/dev/null 2>&1; then
        UV="python3 -m uv"
    else
        fail "could not install uv. Install it from https://docs.astral.sh/uv/ and run this again."
    fi
    echo "Installed: $($UV --version)"
fi

# ---------------------------------------------------------------- 2. the app
if curl -fsS -o /dev/null --max-time 2 "http://127.0.0.1:$PORT/login" 2>/dev/null; then
    bold "Closing hisabh first"
    WAS_RUNNING=1
    close_tabs
    if [ -x "$BIN/hisabh" ]; then "$BIN/hisabh" stop >/dev/null 2>&1 || true; fi
fi

bold "2/4  Downloading hisabh"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir "$TMP/src"
if [ -n "${HISABH_SRC:-}" ]; then # a local copy, for testing the installer
    (cd "$HISABH_SRC" && tar --exclude=./.git --exclude=./.venv --exclude=./private --exclude='__pycache__' -cf - .) |
        (cd "$TMP/src" && tar -xf -)
else
    curl -fsSL "https://github.com/$REPO/archive/refs/heads/$REF.tar.gz" -o "$TMP/app.tgz" ||
        fail "could not download the app from github.com/$REPO"
    tar -xzf "$TMP/app.tgz" -C "$TMP/src" --strip-components=1
fi
[ -f "$TMP/src/pyproject.toml" ] || fail "the download does not look like hisabh"

# stop a running copy before its files change
if [ -x "$BIN/hisabh" ]; then "$BIN/hisabh" stop >/dev/null 2>&1 || true; fi
rm -rf "$HISABH_HOME/app.old"
[ -d "$APP" ] && mv "$APP" "$HISABH_HOME/app.old"
mv "$TMP/src" "$APP"

bold "3/4  Installing what it needs (first time: a minute or two)"
if ! (cd "$APP" && $UV sync --frozen --no-dev --quiet); then
    rm -rf "$APP"
    [ -d "$HISABH_HOME/app.old" ] && mv "$HISABH_HOME/app.old" "$APP"
    fail "installing the app's packages failed (your previous version, if any, is back in place)"
fi
rm -rf "$HISABH_HOME/app.old"

# ---------------------------------------------------------------- 4. the hisabh command and app icon
bold "4/4  Adding the hisabh command"
cp "$APP/tools/install/hisabh" "$BIN/hisabh"
chmod +x "$BIN/hisabh"

if [ "$OS" = mac ]; then
    A="$HOME/Applications/hisabh.app"
    rm -rf "$A"
    mkdir -p "$A/Contents/MacOS" "$A/Contents/Resources"
    cat >"$A/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>hisabh</string>
  <key>CFBundleDisplayName</key><string>hisabh</string>
  <key>CFBundleIdentifier</key><string>in.hisabh.launcher</string>
  <key>CFBundleExecutable</key><string>hisabh</string>
  <key>CFBundleIconFile</key><string>hisabh</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1</string>
</dict></plist>
PLIST
    printf '#!/bin/sh\nexec "%s/hisabh" start\n' "$BIN" >"$A/Contents/MacOS/hisabh"
    chmod +x "$A/Contents/MacOS/hisabh"
    cp "$APP/tools/install/hisabh.icns" "$A/Contents/Resources/hisabh.icns" 2>/dev/null || true
    echo "Added hisabh to Applications (find it with Spotlight)."
else
    D="$HOME/.local/share/applications"
    mkdir -p "$D"
    cat >"$D/hisabh.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=hisabh
Comment=Your money, read from your own statements, on this computer
Exec=$BIN/hisabh start
Icon=$APP/tools/install/hisabh.png
Terminal=false
Categories=Office;Finance;
DESKTOP
    echo "Added hisabh to your applications menu."
fi

# make `hisabh` work in new terminal windows
case ":$PATH_BEFORE:" in
*":$BIN:"*) ;;
*)
    case "${SHELL:-}" in
    */zsh) RC="$HOME/.zshrc" ;;
    */bash) if [ "$OS" = mac ]; then RC="$HOME/.bash_profile"; else RC="$HOME/.bashrc"; fi ;;
    *) RC="" ;;
    esac
    if [ -n "$RC" ] && ! grep -qs "added by hisabh" "$RC"; then
        # shellcheck disable=SC2016 # $PATH is meant to expand when the shell starts, not now
        printf '\nexport PATH="%s:$PATH"  # added by hisabh\n' "$BIN" >>"$RC"
        echo "Added $BIN to your PATH in $RC."
    elif [ -z "$RC" ]; then
        echo "Add $BIN to your PATH to use the hisabh command."
    fi
    ;;
esac

cat <<DONE

hisabh is installed.
  Open it:          hisabh          (or the hisabh app)
  Stop it:          hisabh stop
  Update it:        hisabh update
  Try it with sample statements: hisabh samples
  Local AI, optional (about 5 GB): hisabh ai
Your data stays in ~/hisabh-data on this computer.
DONE

if [ -z "${HISABH_NO_START:-}" ]; then
    echo
    "$BIN/hisabh" start
fi
