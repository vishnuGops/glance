#!/usr/bin/env bash
# Set up Glance on the Raspberry Pi and (re)start it. Run on the Pi from the Glance folder; safe to re-run
# (deploy.sh runs it on every deploy). It installs any missing apt packages and fonts, creates
# config.toml from the example on the first run, then writes and restarts a systemd service that runs
# dashboard.py as the current user. SERVICE overrides the service name (default glance).
set -euo pipefail
cd "$(dirname "$0")"
SERVICE=${SERVICE:-glance}
DIR=$(pwd)

python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
  { echo "Glance needs Python 3.11 or newer (Raspberry Pi OS Bookworm or later)." >&2; exit 1; }

pkgs=(python3-numpy python3-pil python3-requests python3-feedparser python3-evdev fonts-inter)
missing=()
for p in "${pkgs[@]}"; do
  dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "ok installed" || missing+=("$p")
done
if ((${#missing[@]})); then
  echo "Installing ${missing[*]}"
  sudo apt-get update -qq
  sudo apt-get install -y -qq "${missing[@]}"
fi

if [[ ! -f config.toml ]]; then
  cp config.example.toml config.toml
  echo "Created config.toml from config.example.toml. Edit it to pick your teams, cities, stocks and news."
fi

# Iosevka is not packaged in Debian: fetch the four weights Glance uses when the config asks for it.
IOSEVKA=/usr/local/share/fonts/iosevka
if grep -Eq '^\s*font\s*=\s*"iosevka"' config.toml && [[ ! -f $IOSEVKA/Iosevka-Bold.ttf ]]; then
  echo "Downloading Iosevka"
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/iosevka.zip" \
    https://github.com/be5invis/Iosevka/releases/download/v34.9.0/PkgTTF-Iosevka-34.9.0.zip
  sudo mkdir -p "$IOSEVKA"
  sudo python3 - "$tmp/iosevka.zip" "$IOSEVKA" <<'EOF'
import os, sys, zipfile
zf, out = zipfile.ZipFile(sys.argv[1]), sys.argv[2]
for weight in ("Regular", "Medium", "SemiBold", "Bold"):
    name = next(n for n in zf.namelist() if os.path.basename(n) == f"Iosevka-{weight}.ttf")
    with open(os.path.join(out, f"Iosevka-{weight}.ttf"), "wb") as f:
        f.write(zf.read(name))
EOF
  rm -rf "$tmp"
fi

# The framebuffer and the touch panel belong to the video and input groups.
for g in video input; do
  id -nG "$USER" | grep -qw "$g" || sudo usermod -aG "$g" "$USER"
done

sudo tee "/etc/systemd/system/$SERVICE.service" >/dev/null <<EOF
[Unit]
Description=Glance dashboard on the 3.5in SPI LCD
Wants=network-online.target
After=network-online.target

[Service]
User=$USER
WorkingDirectory=$DIR
ExecStart=/usr/bin/python3 -u $DIR/dashboard.py
Restart=always
RestartSec=5
Nice=5

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --quiet "$SERVICE"
sudo systemctl restart "$SERVICE"
sleep 3
if systemctl is-active --quiet "$SERVICE"; then
  echo "$SERVICE is running. Logs: journalctl -u $SERVICE -f"
else
  echo "$SERVICE did not start. Logs:" >&2
  journalctl -u "$SERVICE" -n 20 --no-pager >&2
  exit 1
fi
