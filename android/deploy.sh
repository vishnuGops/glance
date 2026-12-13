#!/usr/bin/env bash
# Build Glance, install it on the connected phone with your config.toml, and start it.
# Needs USB debugging allowed on the phone. On Windows, run it from Git Bash.
#   ./deploy.sh            build, install, push config.toml, start
#   ./deploy.sh --shot F   save a screenshot of the phone to F
#   ./deploy.sh --kiosk on    make Glance the home screen and lock the phone to it (no accounts may be signed in)
#   ./deploy.sh --kiosk off   undo that
# deploy.env (optional, git-ignored): PHONE=serial or ip:port, when more than one device is connected.
set -euo pipefail
cd "$(dirname "$0")"
export MSYS_NO_PATHCONV=1  # keep Git Bash from rewriting /sdcard paths
[[ -f deploy.env ]] && source deploy.env

SDK=${ANDROID_HOME:-}
[[ -n "$SDK" ]] || for d in "${LOCALAPPDATA:-}/Android/Sdk" "$HOME/Library/Android/sdk" "$HOME/Android/Sdk"; do
  [[ -d "$d" ]] && SDK=$d && break
done
ADB=("$SDK/platform-tools/adb")
[[ -n "${PHONE:-}" ]] && ADB+=(-s "$PHONE")
APP=io.github.vishnugops.glance

if [[ "${1:-}" == "--shot" ]]; then
  "${ADB[@]}" exec-out screencap -p >"${2:?give a file name}"
  exit
fi

if [[ "${1:-}" == "--kiosk" ]]; then
  case "${2:-}" in
    on)
      "${ADB[@]}" shell dpm set-device-owner "$APP/.AdminReceiver"
      "${ADB[@]}" shell am start -S -n "$APP/.MainActivity" ;;
    off) "${ADB[@]}" shell am broadcast -n "$APP/.KioskOffReceiver" ;;
    *) echo "usage: ./deploy.sh --kiosk on|off" >&2; exit 1 ;;
  esac
  exit
fi

ANDROID_HOME="$SDK" ./gradlew -q testDebugUnitTest assembleDebug
"${ADB[@]}" install -r app/build/outputs/apk/debug/app-debug.apk
if [[ -f config.toml ]]; then
  "${ADB[@]}" shell mkdir -p "/sdcard/Android/data/$APP/files"
  "${ADB[@]}" push config.toml "/sdcard/Android/data/$APP/files/config.toml"
else
  echo "No config.toml: using the example settings."
fi
# force-stop does nothing while Glance is the device owner, so ask it to restart itself.
"${ADB[@]}" shell am start -n "$APP/.MainActivity" --ez reload true >/dev/null
sleep 2
"${ADB[@]}" shell am start -n "$APP/.MainActivity"
