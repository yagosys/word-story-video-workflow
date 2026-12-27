#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 || $EUID != 0 ]]; then
  echo 'Usage as root: bash install-codex-tailnet.sh TAILNET_IPV4 /absolute/socks-allowlist.json [previously-granted-cloud-ip]' >&2
  exit 2
fi

repo_dir=$(cd -- "$(dirname -- "$0")" && pwd)
config_dir=/etc/word-story-codex-access
state_dir=/var/lib/word-story-codex-access
config="$config_dir/config.json"
state="$state_dir/ownership.json"
sync=/usr/local/sbin/word-story-codex-access
install -d -m 0700 "$config_dir" "$state_dir"

python3 - "$1" "$2" "$config" <<'PY'
import ipaddress
import json
from pathlib import Path
import sys

address = ipaddress.IPv4Address(sys.argv[1])
allowlist = Path(sys.argv[2])
config = Path(sys.argv[3])
if address not in ipaddress.IPv4Network('100.64.0.0/10') or not allowlist.is_absolute() or not allowlist.is_file():
    sys.exit('Provide the server Tailnet IPv4 address and its existing SOCKS allowlist')
value = {'destination': str(address), 'allowlist': str(allowlist.resolve())}
if config.exists():
    if json.loads(config.read_text()) != value:
        sys.exit('The existing service is configured for a different destination or allowlist')
else:
    with config.open('x') as output:
        json.dump(value, output, indent=2)
        output.write('\n')
PY

install -m 0755 "$repo_dir/scripts/sync-codex-tailnet.py" "$sync"
arguments=(--config "$config" --state "$state")
if [[ $# == 3 ]]; then
  arguments+=(--adopt "$3")
fi
"$sync" "${arguments[@]}"

cat > /etc/systemd/system/word-story-codex-access.service <<'UNIT'
[Unit]
Description=Reconcile tagged Codex Cloud SOCKS5 access
Requires=tailscaled.service ufw.service
After=tailscaled.service ufw.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/word-story-codex-access --config /etc/word-story-codex-access/config.json --state /var/lib/word-story-codex-access/ownership.json
NoNewPrivileges=yes
TimeoutStartSec=60
UNIT

cat > /etc/systemd/system/word-story-codex-access.timer <<'UNIT'
[Unit]
Description=Refresh Codex Cloud SOCKS5 access as nodes join and leave

[Timer]
OnBootSec=15s
OnUnitActiveSec=15s
AccuracySec=2s

[Install]
WantedBy=timers.target
UNIT

systemctl daemon-reload
systemctl enable --now word-story-codex-access.timer
systemctl start word-story-codex-access.service
