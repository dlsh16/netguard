#!/usr/bin/env bash
# Incident-specific recovery. Never use this to initialize a new server.
set -Eeuo pipefail
umask 077
fail() { printf '[STOP] %s\n' "$*" >&2; exit 1; }
[[ $EUID == 0 ]] || fail 'Run with sudo/root.'
[[ ${1:-} == --apply ]] || fail 'Usage: sudo bash recover_postgresql_pgdg.sh --apply [RPM directory]'
dir=${2:-/opt/netguard-recovery/check.xNNDgF/PostgreSQL-18.4-2PGDG-rhel10.2-review}
backup=/var/tmp/netguard-db-backup.oaWs9G
data=/var/lib/pgsql/18/data
phase=preflight
trap 'printf "[FAILED] Phase: %s. Do not reboot, initdb, or retry package changes blindly.\n" "$phase" >&2' ERR
for command in rpm psql pg_dump pg_dumpall pg_restore runuser systemctl sha256sum curl; do
    command -v "$command" >/dev/null || fail "Missing command: $command"
done
for file in netguard.dump globals.sql db-info.txt; do
    [[ -s $backup/$file ]] || fail "Missing existing backup: $backup/$file"
done
pg_restore --list "$backup/netguard.dump" >/dev/null
pg=( "$dir/postgresql18-18.4-2PGDG.rhel10.2.x86_64.rpm"
     "$dir/postgresql18-libs-18.4-2PGDG.rhel10.2.x86_64.rpm"
     "$dir/postgresql18-server-18.4-2PGDG.rhel10.2.x86_64.rpm"
     "$dir/postgresql18-contrib-18.4-2PGDG.rhel10.2.x86_64.rpm" )
ts=( /opt/offline_packages/rpm/timescaledb-2-postgresql-18-2.27.0-0.el10.x86_64.rpm
     /opt/offline_packages/rpm/timescaledb-2-loader-postgresql-18-2.27.0-0.el10.x86_64.rpm )
printf '%s  %s\n' \
 d7edd138dbeec15d0c3620b543359bcfdb4b897cd9393295597ac01cc3eebff4 "${pg[0]}" \
 b21d952f04f8bea08f038bd87f727eb73aac36d2d98cd027b0e44788e7be8022 "${pg[1]}" \
 917c1eb7589d24138044a7e15aa6a3d0850e8027b65a532d6fd7f1614dfe51e7 "${pg[2]}" \
 5193c1e31441291275d52250d78a65c0734109db7b3bed6d0a5e859d892de636 "${pg[3]}" \
 5be19c958da8e34d77958365451b83b214cbcebae7351f1c098d7b513f23bd23 "${ts[0]}" \
 7c8a0f913b16f4b878d0529db37bf9c24ffc37b1cbcd4a2ec6b79d1bba666509 "${ts[1]}" | sha256sum -c -
# These two Timescale RPMs have vendor-published digests, not verified signatures.
# Do not disable normal RPM signature/digest checks or dependency checking.
LC_ALL=C rpm -Kv "${pg[@]}" "${ts[@]}"
sql() { runuser -u postgres -- env PGCONNECT_TIMEOUT=10 PGOPTIONS='-c statement_timeout=30000' \
    "$psql" -X -At -p 5432 -d netguard -v ON_ERROR_STOP=1 -c "$1"; }
psql=$(command -v psql)
[[ $(sql 'SHOW data_directory;') == "$data" ]] || fail 'Unexpected PGDATA.'
[[ $(sql 'SHOW server_version_num;') == 180004 ]] || fail 'Not the confirmed running PostgreSQL 18.4. Do not downgrade another server.'
[[ $(sql "SELECT extversion FROM pg_extension WHERE extname='timescaledb';") == 2.27.0 ]] || fail 'Timescale catalog changed; stop.'
[[ $(systemctl show postgresql-18.service -p ActiveState --value) == active ]] || fail 'Expected original DB service is not active.'
[[ -z $(systemctl show postgresql-18.service -p DropInPaths --value) ]] || fail 'Custom PostgreSQL drop-ins need review before this incident-specific recovery.'
if systemctl is-active --quiet postgresql.service; then fail 'Another PostgreSQL service is active.'; fi
[[ -f /etc/systemd/system/netguard.service ]] || fail 'Missing NetGuard service.'
[[ -f $data/PG_VERSION && $(cat "$data/PG_VERSION") == 18 ]] || fail 'Unexpected data directory version.'
bytes=$(sql "SELECT pg_database_size('netguard');")
avail=$(df -B1 --output=avail /var/tmp | tail -n 1)
[[ $bytes =~ ^[0-9]+$ && $avail =~ ^[[:space:]]*[0-9]+[[:space:]]*$ ]] || fail 'Cannot determine backup space.'
(( avail >= bytes * 2 + 1073741824 )) || fail 'Insufficient free space for a fresh backup.'
work=$(mktemp -d /var/tmp/netguard-recovery.XXXXXX)
printf '[RECOVERY RECORD] %s\n' "$work"
cp -a /opt/netguard/config "$work/"
cp -a /etc/systemd/system/netguard.service "$work/"
if [[ -d /etc/systemd/system/netguard.service.d ]]; then cp -a /etc/systemd/system/netguard.service.d "$work/"; fi
cp -a "$data/postgresql.conf" "$data/pg_hba.conf" "$work/"
if [[ -f $data/postgresql.auto.conf ]]; then cp -a "$data/postgresql.auto.conf" "$work/"; fi
if [[ -f /var/lib/pgsql/.bash_profile ]]; then cp -a /var/lib/pgsql/.bash_profile "$work/postgres-bash-profile"; fi
rpm -qa > "$work/packages-before.txt"
phase=stop-netguard-and-backup
systemctl stop netguard
[[ $(systemctl show netguard -p MainPID --value) == 0 ]] || fail 'NetGuard did not stop.'
sql 'SELECT (SELECT count(*) FROM devices), (SELECT count(*) FROM users);' > "$work/counts-before.txt"
runuser -u postgres -- env PGCONNECT_TIMEOUT=10 pg_dump -p 5432 -Fc --lock-wait-timeout=10s -d netguard > "$work/netguard.dump.incomplete"
pg_restore --list "$work/netguard.dump.incomplete" > "$work/netguard-toc.txt"
mv "$work/netguard.dump.incomplete" "$work/netguard.dump"
runuser -u postgres -- env PGCONNECT_TIMEOUT=10 pg_dumpall -p 5432 --globals-only > "$work/globals.sql.incomplete"
mv "$work/globals.sql.incomplete" "$work/globals.sql"
phase=stop-database
systemctl stop --no-block postgresql-18.service
for ((n=0; n<300; n++)); do
    state=$(systemctl show postgresql-18.service -p ActiveState --value)
    pid=$(systemctl show postgresql-18.service -p MainPID --value)
    [[ $pid == 0 && $state != active && $state != deactivating && ! -e $data/postmaster.pid ]] && break
    sleep 1
done
[[ ${pid:-1} == 0 && ! -e $data/postmaster.pid ]] || fail 'DB has not stopped cleanly. No package changes applied; do not force-kill.'
phase=restore-packages
# This exact six-package transaction passed the operator's earlier rpm --test.
rpm --upgrade --oldpackage --verbose "${pg[@]}" "${ts[@]}" 2>&1 | tee "$work/rpm-apply.log"
phase=verify-installed-files
for file in /usr/pgsql-18/bin/postgres /usr/pgsql-18/bin/psql \
    /usr/pgsql-18/lib/plpgsql.so /usr/pgsql-18/lib/timescaledb.so \
    /usr/pgsql-18/lib/timescaledb-2.27.0.so /usr/pgsql-18/lib/timescaledb-tsl-2.27.0.so \
    /usr/pgsql-18/share/extension/timescaledb.control /usr/lib/systemd/system/postgresql-18.service; do
    [[ -s $file ]] || fail "Package/scriptlet did not restore: $file"
done
[[ $(/usr/pgsql-18/bin/postgres --version) == 'postgres (PostgreSQL) 18.4' ]] || fail 'Unexpected installed PostgreSQL version.'
phase=start-database
systemctl daemon-reload
db_env=" $(systemctl show postgresql-18.service -p Environment --value) "
case "$db_env" in
    *' PGDATA=/var/lib/pgsql/18/data/ '*|*' PGDATA=/var/lib/pgsql/18/data '*) ;;
    *) fail 'Restored unit PGDATA differs from the existing cluster. DB remains stopped.' ;;
esac
systemctl enable postgresql-18.service
systemctl start postgresql-18.service
psql=/usr/pgsql-18/bin/psql
[[ $(sql 'SHOW data_directory;') == "$data" ]] || fail 'Wrong data directory after startup.'
[[ $(sql "SELECT extversion FROM pg_extension WHERE extname='timescaledb';") == 2.27.0 ]] || fail 'Unexpected extension catalog.'
# Operational readiness checks only; no schema migration or extension upgrade.
sql 'DO $$ BEGIN PERFORM 1; END $$;' > "$work/plpgsql-readiness.txt"
sql 'SELECT count(*) FROM timescaledb_information.hypertables;' > "$work/timescale-readiness.txt"
sql 'SELECT (SELECT count(*) FROM devices), (SELECT count(*) FROM users);' > "$work/counts-after.txt"
cmp "$work/counts-before.txt" "$work/counts-after.txt" || fail 'Device/user counts changed. NetGuard remains stopped.'
phase=start-netguard
systemctl reset-failed netguard
systemctl enable netguard
systemctl start netguard
ready=false
for ((n=0; n<60; n++)); do
    if curl --fail --silent --max-time 3 http://127.0.0.1:8000/health > "$work/http-health.json"; then ready=true; break; fi
    sleep 2
done
[[ $ready == true ]] || fail 'HTTP readiness failed. Review journalctl; do not rerun package downgrade.'
systemctl is-active --quiet postgresql-18.service
systemctl is-active --quiet netguard
printf '[RECOVERY STARTED OK] PostgreSQL 18.4 / TimescaleDB catalog 2.27.0. Record: %s\n' "$work"
echo 'Next: confirm new Agent measurements arrive and preserve the backups off-host.'
echo 'This is temporary original-state recovery, not a completed upgrade to 18.7/2.32.x.'
