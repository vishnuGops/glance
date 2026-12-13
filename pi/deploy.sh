#!/usr/bin/env bash
# Copy Glance from this computer to the Pi and (re)start it. Needs ssh key access to the Pi
# (on Windows, run it from Git Bash). Settings come from deploy.env (copy deploy.env.example).
#   ./deploy.sh            copy files and photos, then run install.sh on the Pi
#   ./deploy.sh --preview  render every page on the Pi and copy the PNGs to ./preview
set -euo pipefail
cd "$(dirname "$0")"

[[ -f deploy.env ]] && source deploy.env
: "${PI_HOST:?set PI_HOST in deploy.env (copy deploy.env.example)}"
REMOTE_DIR=${REMOTE_DIR:-glance}
SERVICE=${SERVICE:-glance}
[[ -f config.toml ]] || { echo "No config.toml: copy config.example.toml to config.toml and edit it." >&2; exit 1; }

SSH=(ssh -o BatchMode=yes -o ConnectTimeout=8)
SCP=(scp -q -o BatchMode=yes)
if [[ -n "${PI_IP:-}" ]]; then  # mDNS (*.local) can be flaky, especially from Windows
  SSH+=(-o "HostName=$PI_IP")
  SCP+=(-o "HostName=$PI_IP")
fi

"${SSH[@]}" "$PI_HOST" "mkdir -p ~/$REMOTE_DIR"
"${SCP[@]}" dashboard.py sources.py render.py panel.py icons.py fb.py photoframe.py install.sh \
  config.toml config.example.toml "$PI_HOST:$REMOTE_DIR/"
"${SCP[@]}" -r fonts "$PI_HOST:$REMOTE_DIR/"
# Photos for the away screen: replace the Pi's copy so deleted photos go too.
"${SSH[@]}" "$PI_HOST" "rm -rf ~/$REMOTE_DIR/photos && mkdir -p ~/$REMOTE_DIR/photos"
if compgen -G "photos/*.*" >/dev/null; then
  "${SCP[@]}" photos/*.* "$PI_HOST:$REMOTE_DIR/photos/"
fi

if [[ "${1:-}" == "--preview" ]]; then
  "${SSH[@]}" "$PI_HOST" "cd ~/$REMOTE_DIR && rm -rf /tmp/glance-preview && python3 dashboard.py --preview /tmp/glance-preview"
  rm -rf preview && mkdir -p preview
  "${SCP[@]}" "$PI_HOST:/tmp/glance-preview/*.png" preview/
  exit
fi

"${SSH[@]}" "$PI_HOST" "SERVICE=$SERVICE bash ~/$REMOTE_DIR/install.sh"
