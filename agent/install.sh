#!/usr/bin/env bash
# Installiert den Hilfsdienst. Aufruf auf dem Server:
#   sudo bash /home/serveradmin/docker/homeserver/agent/install.sh
set -euo pipefail

HIER="$(cd "$(dirname "$0")" && pwd)"

# Die Kopie gehört root: ein "git pull" ändert nicht unbemerkt, was als root läuft
install -D -o root -g root -m 755 "$HIER/homeserver_agent.py" /usr/local/lib/homeserver-agent/homeserver_agent.py

cat > /etc/systemd/system/homeserver-agent.service <<'UNIT'
[Unit]
Description=Homeserver-Hilfsdienst (Festplatten und Ausschalten)
After=docker.service local-fs.target
Requires=docker.service

[Service]
ExecStart=/usr/bin/python3 /usr/local/lib/homeserver-agent/homeserver_agent.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable homeserver-agent
systemctl restart homeserver-agent
sleep 2
systemctl --no-pager status homeserver-agent
