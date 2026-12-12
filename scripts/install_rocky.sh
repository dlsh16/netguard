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
[[ -x $python ]] || fail 'Install approved Python 3.12 OS packages first; online fallback is disabled.'
"$python" -c 'import sys; assert sys.version_info[:2] == (3,12); import venv, ssl' || fail 'Python 3.12 with venv/SSL is required.'
[[ -x $pg/postgres ]] || fail 'Install approved PostgreSQL 18 PGDG RPMs first. AppStream binaries are not interchangeable.'
for package in postgresql18-server postgresql18 postgresql18-libs postgresql18-contrib; do
    [[ $(rpm -q --qf '%{RELEASE}' "$package") == *PGDG* ]] || fail "Non-PGDG or missing package: $package"
done
[[ -f $wheels/SHA256SUMS.txt ]] || fail "Missing offline wheel manifest: $wheels"
[[ -f $wheels/requirements-lock.txt ]] || fail 'Missing wheel version lock.'
(cd "$wheels" && sha256sum -c SHA256SUMS.txt)
for command in runuser systemctl useradd curl; do command -v "$command" >/dev/null || fail "Missing $command"; done
[[ ! -e $install_dir ]] || fail "$install_dir already exists. Fresh installation refuses to overwrite it."
[[ $(systemctl show netguard -p LoadState --value) == not-found ]] || fail 'NetGuard service already exists.'
[[ $(systemctl show postgresql-18.service -p LoadState --value) == loaded ]] || fail 'PGDG postgresql-18.service is missing.'
if systemctl is-active --quiet postgresql.service; then fail 'AppStream PostgreSQL service is active.'; fi
if [[ -e $data && ! -f $data/PG_VERSION && -n $(ls -A "$data") ]]; then fail 'Nonempty unknown PGDATA; refusing initdb.'; fi
read -r -s -p 'Initial NetGuard admin password (12+ characters): ' NETGUARD_SETUP_ADMIN_PASSWORD
echo
read -r -s -p 'Repeat admin password: ' repeated
echo
[[ ${#NETGUARD_SETUP_ADMIN_PASSWORD} -ge 12 && $NETGUARD_SETUP_ADMIN_PASSWORD == "$repeated" ]] || fail 'Password confirmation failed.'
unset repeated
export NETGUARD_SETUP_ADMIN_PASSWORD
phase=database-service
if [[ ! -f $data/PG_VERSION ]]; then
    if systemctl is-active --quiet postgresql-18.service; then fail 'DB is running with an unexpected data path.'; fi
    install -d -o postgres -g postgres -m 700 "$data"
    runuser -u postgres -- "$pg/initdb" -D "$data" --encoding=UTF8 --auth-local=peer --auth-host=scram-sha-256
fi
[[ $(cat "$data/PG_VERSION") == 18 ]] || fail 'PGDATA is not PostgreSQL 18.'
db_env=" $(systemctl show postgresql-18.service -p Environment --value) "
case "$db_env" in
    *' PGDATA=/var/lib/pgsql/18/data/ '*|*' PGDATA=/var/lib/pgsql/18/data '*) ;;
    *) fail 'PGDG service is configured for another data directory.' ;;
esac
systemctl enable --now postgresql-18.service
actual=$(runuser -u postgres -- "$pg/psql" -X -At -d postgres -v ON_ERROR_STOP=1 -c 'SHOW data_directory;')
[[ $actual == "$data" ]] || fail 'Running PGDATA differs from approved path.'
present=$(runuser -u postgres -- "$pg/psql" -X -At -d postgres -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM (SELECT 1 FROM pg_database WHERE datname='netguard' UNION ALL SELECT 1 FROM pg_roles WHERE rolname='netguard') x;")
[[ $present == 0 ]] || fail 'NetGuard DB/role already exists. No credentials or DB contents changed.'
phase=offline-python-and-source
"$python" "$source_dir/scripts/bootstrap_server.py" stage "$install_dir"
"$python" -m venv "$install_dir/venv"
"$install_dir/venv/bin/python" -m pip install --no-index --only-binary=:all: --find-links "$wheels" -c "$wheels/requirements-lock.txt" -r "$install_dir/requirements.txt"
"$install_dir/venv/bin/python" "$install_dir/scripts/bootstrap_server.py" config
chown -R root:postgres "$install_dir"
chmod -R g+rX "$install_dir"
phase=create-new-database
runuser -u postgres -- "$install_dir/venv/bin/python" "$install_dir/scripts/bootstrap_server.py" database --host /var/run/postgresql
"$install_dir/venv/bin/python" "$install_dir/scripts/bootstrap_server.py" schema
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
    if curl --fail --silent --max-time 3 http://127.0.0.1:8000/health >/dev/null; then ready=true; break; fi
    sleep 2
done
[[ $ready == true ]] || fail 'NetGuard HTTP startup failed. Run journalctl -u netguard -n 100.'
systemctl is-active --quiet netguard
echo '[OK] NetGuard installed; PostgreSQL and NetGuard are enabled at boot.'
echo 'Open approved management/Agent sources to TCP 8000 separately. DB remains local.'
echo 'Login: admin / the password entered above. RSS sync is off for offline deployment.'
echo 'Plain PostgreSQL is the fresh-install baseline. Existing Timescale clusters must not use this installer.'
