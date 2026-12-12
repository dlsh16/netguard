#!/usr/bin/env bash
# Fresh host only. No remote repositories or signature-check bypass.
set -Eeuo pipefail
[[ $EUID == 0 ]] || { echo '[STOP] Run with sudo/root.'; exit 1; }
bundle=${1:?Usage: sudo bash install_prerequisites_rocky.sh /path/to/offline-bundle}
source /etc/os-release
[[ ! -e /opt/netguard && ! -e /var/lib/pgsql/18/data/PG_VERSION && ! -e /var/lib/pgsql/data/PG_VERSION ]] || { echo '[STOP] Existing installation/data found.'; exit 1; }
if rpm -qa --qf '%{NAME}\n' | grep -Eq '^postgresql([0-9]+)?(-server|-libs|-private-libs)?$'; then
    echo '[STOP] PostgreSQL packages already installed. Review provider consistency manually.'; exit 1
fi
py=$(command -v python3 || true)
[[ -n $py ]] || py=/usr/libexec/platform-python
"$py" - "$bundle/platform.json" "$ID" "$VERSION_ID" "$(uname -m)" <<'PY'
import json, sys
with open(sys.argv[1]) as stream:
    item = json.load(stream)
if (item.get('os'), item.get('version'), item.get('architecture'), item.get('postgresql_provider')) != tuple(sys.argv[2:]) + ('PGDG',):
    raise SystemExit('STOP: bundle does not match this exact OS release/architecture/provider')
PY
cd "$bundle/rpm"
sha256sum -c SHA256SUMS.txt
shopt -s nullglob
rpms=( *.rpm )
(( ${#rpms[@]} > 0 )) || { echo '[STOP] No RPMs.'; exit 1; }
rpm -Kv "${rpms[@]}"
dnf --disablerepo='*' --setopt=localpkg_gpgcheck=1 install "${rpms[@]}"
echo '[OK] OS prerequisites installed. Run install_rocky.sh next; no DB was initialized here.'
