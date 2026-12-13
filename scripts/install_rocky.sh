#!/usr/bin/env bash
# Fresh server only. Existing production recovery uses recover_postgresql_pgdg.sh.
set -Eeuo pipefail
umask 027
fail() { echo "[STOP] $*" >&2; exit 1; }
[[ $EUID == 0 ]] || fail 'Run with sudo/root.'
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
install_dir=/opt/netguard
wheels=${1:-$source_dir/offline/python312-linux}
python=${NETGUARD_INSTALL_PYTHON:-/usr/bin/python3.12}
pg=/usr/pgsql-18/bin
data=/var/lib/pgsql/18/data
phase=prerequisites
trap 'echo "[FAILED] $phase. No automatic rollback or deletion. Review the error before retrying." >&2' ERR
source /etc/os-release
[[ ${ID:-} == rocky && ${VERSION_ID%%.*} =~ ^(9|10)$ && $(uname -m) == x86_64 ]] || fail 'Supported target: Rocky Linux 9/10 x86_64 with approved matching packages.'
bundle="$source_dir/offline/rocky-10.2-x86_64"
[[ -s $wheels/SHA256SUMS.txt ]] || fail "Missing offline wheel manifest: $wheels"
[[ -f $wheels/requirements-lock.txt ]] || fail 'Missing wheel version lock.'
(cd "$wheels" && sha256sum --strict --quiet -c SHA256SUMS.txt)
for command in runuser systemctl useradd curl rpm; do command -v "$command" >/dev/null || fail "Missing $command"; done
if [[ -n ${!NETGUARD_DB_*} ]]; then fail 'Unset NETGUARD_DB_* overrides before a fresh installation.'; fi
unset PGHOST PGPORT PGHOSTADDR PGDATABASE PGUSER PGSERVICE PGSERVICEFILE PGOPTIONS PGPASSWORD
[[ ! -e $install_dir && ! -L $install_dir ]] || fail "$install_dir already exists. Fresh installation refuses to overwrite it."
[[ $(systemctl show netguard -p LoadState --value) == not-found ]] || fail 'NetGuard service already exists.'
if systemctl is-active --quiet postgresql.service; then fail 'AppStream PostgreSQL service is active.'; fi
[[ ! -L $data && ! -L /var/lib/pgsql && ! -L /var/lib/pgsql/18 ]] || fail 'Nonstandard PGDATA symlink. Manual review required.'
if [[ -e $data && -n $(ls -A "$data") ]]; then fail 'Existing PGDATA. Fresh installation only.'; fi
if [[ -e /var/lib/pgsql/data/PG_VERSION ]] || systemctl is-active --quiet postgresql-18.service; then fail 'Existing PostgreSQL cluster.'; fi
if [[ -d $bundle ]]; then
    [[ $VERSION_ID == 10.2 && -s $bundle/repo/repodata/repomd.xml ]] || fail 'Expected the complete Rocky 10.2 x86_64 bundle.'
    command -v ss >/dev/null || fail 'The standard Rocky iproute package (ss) is required.'
    listeners=$(ss -H -lnt 'sport = :5432 or sport = :8000')
    [[ -z $listeners ]] || fail 'TCP 5432 or 8000 is in use. No existing service will be stopped.'
    if rpm -q --quiet postgresql18-private-libs; then fail 'PostgreSQL AppStream private libraries detected.'; fi
    if [[ -d /var/lib/pgsql ]]; then
        existing=$(find /var/lib/pgsql -name PG_VERSION -print -quit)
        [[ -z $existing ]] || fail 'Existing PostgreSQL data. Use a fresh host.'
    fi
    if [[ ! -x $pg/postgres ]]; then
        bash "$source_dir/scripts/install_prerequisites_rocky.sh" "$bundle"
        systemctl daemon-reload
    fi
fi
[[ -x $python ]] || fail 'Install approved Python 3.12 OS packages first; online fallback is disabled.'
"$python" -I -c 'import sys, venv, ssl; sys.exit(sys.version_info[:2] != (3,12))' || fail 'Python 3.12 with venv/SSL is required.'
[[ -x $pg/postgres ]] || fail 'Install approved PostgreSQL 18 PGDG RPMs first. AppStream binaries are not interchangeable.'
release=$(rpm -q --qf '%{VERSION}-%{RELEASE}.%{ARCH}' postgresql18-server)
[[ $release == *PGDG* ]] || fail 'PostgreSQL server provider must be PGDG.'
if [[ -d $bundle && $release != 18.7-1PGDG.rhel10.2.x86_64 ]]; then fail 'PostgreSQL version differs from the 10.2 bundle.'; fi
for package in postgresql18 postgresql18-libs postgresql18-contrib; do
    [[ $(rpm -q --qf '%{VERSION}-%{RELEASE}.%{ARCH}' "$package") == "$release" ]] || fail "Mixed or missing PostgreSQL package: $package"
done
[[ $(systemctl show postgresql-18.service -p LoadState --value) == loaded ]] || fail 'PGDG postgresql-18.service is missing.'
db_env=" $(systemctl show postgresql-18.service -p Environment --value) "
case "$db_env" in
    *' PGDATA=/var/lib/pgsql/18/data/ '*|*' PGDATA=/var/lib/pgsql/18/data '*) ;;
    *) fail 'PGDG service is configured for another data directory.' ;;
esac
read -r -s -p 'Initial NetGuard admin password (12+ characters): ' NETGUARD_SETUP_ADMIN_PASSWORD
echo
read -r -s -p 'Repeat admin password: ' repeated
echo
[[ ${#NETGUARD_SETUP_ADMIN_PASSWORD} -ge 12 && $NETGUARD_SETUP_ADMIN_PASSWORD == "$repeated" ]] || fail 'Password confirmation failed.'
unset repeated
phase=offline-python-and-source
"$python" -I "$source_dir/scripts/bootstrap_server.py" stage "$install_dir"
"$python" -I -m venv "$install_dir/venv"
"$install_dir/venv/bin/python" -I -m pip --isolated install --no-index --only-binary=:all: --find-links "$wheels" -c "$wheels/requirements-lock.txt" -r "$install_dir/requirements.txt"
"$install_dir/venv/bin/python" -I "$install_dir/scripts/bootstrap_server.py" config
chown -R root:postgres "$install_dir"
chmod -R g+rX "$install_dir"
phase=database-service
cd /var/lib/pgsql
[[ ! -e $data/PG_VERSION ]] || fail 'Existing PGDATA. Aborting before initdb.'
install -d -o postgres -g postgres -m 700 "$data"
runuser -u postgres -- "$pg/initdb" -D "$data" --encoding=UTF8 --auth-local=peer --auth-host=scram-sha-256
[[ $(cat "$data/PG_VERSION") == 18 ]] || fail 'PGDATA is not PostgreSQL 18.'
systemctl enable --now postgresql-18.service
psql=(runuser -u postgres -- "$pg/psql" -X -At -p 5432 -d postgres -v ON_ERROR_STOP=1)
actual=$("${psql[@]}" -c 'SHOW data_directory;')
[[ $actual == "$data" ]] || fail 'Running PGDATA differs from approved path.'
socket_dir=$("${psql[@]}" -c "SELECT trim(split_part(current_setting('unix_socket_directories'), ',', 1));")
[[ -S $socket_dir/.s.PGSQL.5432 ]] || fail 'PostgreSQL socket not available.'
phase=create-new-database
runuser -u postgres -- "$install_dir/venv/bin/python" -I "$install_dir/scripts/bootstrap_server.py" database --host "$socket_dir"
NETGUARD_SETUP_ADMIN_PASSWORD="$NETGUARD_SETUP_ADMIN_PASSWORD" "$install_dir/venv/bin/python" -I "$install_dir/scripts/bootstrap_server.py" schema
unset NETGUARD_SETUP_ADMIN_PASSWORD
phase=service-registration
if ! id netguard >/dev/null 2>&1; then useradd --system --home-dir "$install_dir" --shell /sbin/nologin netguard; fi
chown -R root:netguard "$install_dir"
chmod -R g+rX "$install_dir"
chown -R netguard:netguard "$install_dir/config" "$install_dir/data" "$install_dir/logs"
chmod 750 "$install_dir/config" "$install_dir/data" "$install_dir/logs"
chmod 640 "$install_dir/config/config.yaml"
install -m 644 "$install_dir/deploy/systemd/netguard.service" /etc/systemd/system/netguard.service
systemctl daemon-reload
systemctl enable --now netguard
phase=startup-readiness
ready=false
for ((n=0; n<60; n++)); do
    if curl --noproxy '*' --fail --silent --max-time 3 http://127.0.0.1:8000/health |
        "$python" -I -c 'import json,sys; data=json.load(sys.stdin); sys.exit(data.get("status")!="ok" or not data.get("version"))' 2>/dev/null; then
        ready=true
        break
    fi
    if systemctl is-failed --quiet netguard; then break; fi
    sleep 2
done
if [[ $ready != true ]]; then
    systemctl show netguard -p ActiveState -p SubState -p Result -p ExecMainStatus -p NRestarts >&2 || true
    if journalctl -b -u netguard -n 100 --no-pager -o cat |
        grep -E 'PermissionError: .*/home/[^/]+/\.postgresql/postgresql\.key' >/dev/null; then
        echo '[HINT] Check service HOME=/opt/netguard and drop-ins. Keep ProtectHome=true. See docs/OPERATIONS_ROCKY.md.' >&2
    fi
    fail 'NetGuard HTTP startup failed. DB already initialized; do not rerun installation. Run journalctl -u netguard -n 100 --no-pager.'
fi
systemctl is-active --quiet netguard
echo '[OK] NetGuard installed; PostgreSQL and NetGuard are enabled at boot.'
echo 'Open approved management/Agent sources to TCP 8000 separately. DB remains local.'
echo 'Login: admin / the password entered above. RSS sync is off for offline deployment.'
echo 'Plain PostgreSQL is the fresh-install baseline. Existing Timescale clusters must not use this installer.'
