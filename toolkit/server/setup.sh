#!/bin/sh
# Online4Tech Toolkit relay - one-time setup on a Linux box that stays on 24/7 (run as root).
# The bot token is typed here and stays on this machine only.
set -e
[ "$(id -u)" = 0 ] || { echo "Run as root (sudo sh setup.sh)"; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required"; exit 1; }
DIR=/opt/o4t-relay
mkdir -p "$DIR"
cp "$(dirname "$0")/relay.py" "$DIR/relay.py"
printf "Bot token from @BotFather: "; stty -echo 2>/dev/null || true; read TOKEN; stty echo 2>/dev/null || true; echo
case "$TOKEN" in *:*) ;; *) echo "That does not look like a bot token"; exit 1;; esac
umask 077
printf 'BOT_TOKEN=%s\nPORT=8095\nSTATE_FILE=%s/relay_state.json\nTRUST_PROXY=1\n' "$TOKEN" "$DIR" > "$DIR/relay.env"
cat > /etc/systemd/system/o4t-relay.service <<EOF
[Unit]
Description=Online4Tech Toolkit relay
After=network-online.target
[Service]
EnvironmentFile=$DIR/relay.env
WorkingDirectory=$DIR
ExecStart=/usr/bin/env python3 $DIR/relay.py
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload && systemctl enable --now o4t-relay
sleep 2; systemctl --no-pager --lines=3 status o4t-relay | head -8
echo
echo "Relay is listening on http://127.0.0.1:8095 (HTTP only)."
echo "Next: expose it over HTTPS (Cloudflare Tunnel: cloudflared tunnel --url http://localhost:8095),"
echo "then send the https address and the bot username to Claude."
