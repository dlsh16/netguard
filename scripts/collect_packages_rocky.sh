#!/usr/bin/env bash
# Run on an Internet-connected Rocky host matching the destination OS release/arch.
set -Eeuo pipefail
source /etc/os-release
[[ ${ID:-} == rocky && ${VERSION_ID%%.*} =~ ^(9|10)$ && $(uname -m) == x86_64 ]] || { echo '[STOP] Matching Rocky 9/10 x86_64 host required.'; exit 1; }
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
out=${1:?Usage: bash collect_packages_rocky.sh /path/to/new/offline-bundle}
[[ ! -e $out ]] || { echo '[STOP] Output directory already exists. Use a new directory.'; exit 1; }
if [[ $VERSION_ID == 10.2 ]]; then
    # Do not resolve 10.2 against a moving Rocky 10 mirror or a newer PGDG release.
    python3 "$root/scripts/collect_rocky102.py" "$out"
    python3 "$root/scripts/collect_python_wheels.py" --target linux --output "$out/offline"
    echo "[DOWNLOADED] $out/offline. Keep cache/ outside the distribution."
    exit 0
fi
command -v python3 >/dev/null
command -v dnf >/dev/null
mkdir -p "$out/rpm"
pg=()
for package in postgresql18 postgresql18-libs postgresql18-server postgresql18-contrib; do
    candidate=$(dnf -q repoquery --available --arch=x86_64 --qf '%{name}-%{version}-%{release}.%{arch}' "$package" | grep 'PGDG' | sort -V | tail -n 1)
    [[ -n $candidate ]] || { echo "[STOP] Configure approved PGDG repository for $VERSION_ID first: $package"; exit 1; }
    pg+=("$candidate")
done
# --alldeps includes dependencies that happen to be installed on the download host.
python_packages=(python3.12 python3.12-pip)
if [[ ${VERSION_ID%%.*} == 10 ]]; then python_packages=(python3 python3-pip python3-pip-wheel); fi
dnf download --resolve --alldeps --destdir "$out/rpm" "${pg[@]}" "${python_packages[@]}" curl
python3 - "$out" "$ID" "$VERSION_ID" "$(uname -m)" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
rpms = sorted((root / 'rpm').glob('*.rpm'))
if not rpms:
    raise SystemExit('No RPMs downloaded')
(root / 'rpm' / 'SHA256SUMS.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.name + '\n' for p in rpms))
(root / 'platform.json').write_text(json.dumps(dict(os=sys.argv[2], version=sys.argv[3], architecture=sys.argv[4], postgresql_provider='PGDG', python='3.12'), indent=2))
PY
python3 "$root/scripts/collect_python_wheels.py" --target linux --output "$out"
echo "[DOWNLOADED] $out. Obtain/approve vendor signing keys separately; no packages were installed."
