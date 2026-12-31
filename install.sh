#!/bin/sh
# Linux: run keepwarm as a systemd user service that starts at boot.
#   ./install.sh [port]        remove: systemctl --user disable --now keepwarm
set -eu
port="${1:-8787}"
case "$port" in *[!0-9]*|'') echo "port must be a number" >&2; exit 1;; esac
command -v systemctl >/dev/null || { echo "systemd not found. Run: python3 keepwarm.py" >&2; exit 1; }
command -v claude >/dev/null || { echo "claude is not on PATH" >&2; exit 1; }
dir="$(cd "$(dirname "$0")" && pwd)"
unit="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/keepwarm.service"
mkdir -p "$(dirname "$unit")"
# PATH is copied on purpose: MCP servers and hooks must start the way they do in your terminal,
# or the tool list changes and the ping misses the cache.
cat > "$unit" <<UNIT
[Unit]
Description=keepwarm: keep Claude Code prompt caches warm (http://127.0.0.1:$port)

[Service]
WorkingDirectory=$dir
Environment="PATH=$PATH"
ExecStart=$(command -v python3) -u -B "$dir/keepwarm.py" --port $port
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable keepwarm
systemctl --user restart keepwarm
echo "Open this private link once in your browser:"
python3 -B "$dir/keepwarm.py" --url --port "$port"
echo "To start at boot without logging in: loginctl enable-linger"
