#!/usr/bin/env bash
# Fresh host only. No remote repositories or signature-check bypass.
set -Eeuo pipefail
[[ $EUID == 0 ]] || { echo '[STOP] Run with sudo/root.'; exit 1; }
bundle=${1:?Usage: sudo bash install_prerequisites_rocky.sh /path/to/offline-bundle}
source /etc/os-release
if [[ -f $bundle/repo/repodata/repomd.xml ]]; then
    [[ $ID == rocky && $VERSION_ID == 10.2 && $(uname -m) == x86_64 ]] || { echo '[STOP] Requires Rocky Linux 10.2 x86_64.'; exit 1; }
    bundle=$(realpath -e -- "$bundle")
    [[ $bundle =~ ^/[A-Za-z0-9_./-]+$ ]] || { echo '[STOP] Extract under a simple path without spaces.'; exit 1; }
    cd "$bundle"
    sha256sum --strict --quiet -c SHA256SUMS.txt
    printf '%s  %s\n' a70c9527426017d00fa4e6f9d2941d515357a27a7be82e155248ece53bbe5453 PGDG-RPM-GPG-KEY-RHEL | sha256sum -c -
    [[ ! -e /opt/netguard && ! -L /opt/netguard && ! -e /etc/systemd/system/netguard.service ]] || { echo '[STOP] Existing NetGuard installation.'; exit 1; }
    if [[ -e /var/lib/pgsql ]] && [[ -n $(find /var/lib/pgsql -name PG_VERSION -print -quit) ]]; then
        echo '[STOP] Existing PostgreSQL data. This package is only for a fresh host.'; exit 1
    fi
    installed=$(rpm -qa --qf '%{NAME}\n')
    if grep -Eq '^(postgresql([0-9]+)?(-server|-libs|-private-libs|-contrib)?|timescaledb.*)$' <<<"$installed"; then
        echo '[STOP] Existing PostgreSQL or TimescaleDB packages. Do not replace an existing installation.'; exit 1
    fi
    # Use only the embedded repository. Do not install the whole dependencies
    # directory as explicit packages or swap the OS-provided curl-minimal.
    oskey=/etc/pki/rpm-gpg/RPM-GPG-KEY-Rocky-10
    [[ -s $oskey ]] || { echo "[STOP] OS signing key missing: $oskey"; exit 1; }
    echo 'Check the PGDG key fingerprint before accepting the DNF prompt:'
    echo 'D4BF 08AE 67A0 B4C7 A1DB  CCD2 40BC A2B4 08B4 0D20'
    pg=()
    for name in postgresql18 postgresql18-server postgresql18-libs postgresql18-contrib; do
        pg+=("$name-18.7-1PGDG.rhel10.2.x86_64")
    done
    for name in python3 python3-pip python3-pip-wheel; do
        rpm -q --quiet "$name" || pg+=("$name")
    done
    dnf --noplugins --repofrompath="ng102,file://$bundle/repo" --repo=ng102 \
        --setopt=ng102.gpgcheck=1 --setopt=ng102.skip_if_unavailable=0 \
        --setopt="ng102.gpgkey=file://$oskey file://$bundle/PGDG-RPM-GPG-KEY-RHEL" \
        --setopt=install_weak_deps=False --setopt=ng102.metadata_expire=0 \
        install "${pg[@]}"
    echo '[OK] Local DNF transaction complete.'
    exit 0
fi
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
