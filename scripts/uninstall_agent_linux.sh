#!/usr/bin/env bash
set -euo pipefail
[[ $EUID == 0 ]] || { echo 'Run with sudo/root.'; exit 1; }
command -v flock >/dev/null
exec 9>/run/lock/netguard-agent-install.lock
flock -n 9 || { echo 'Another Agent installation/uninstallation is in progress.'; exit 1; }
purge=0
case "${1:-}" in --yes) ;; --purge-data) purge=1 ;; '') read -r -p 'Type REMOVE to uninstall NetGuard Agent: ' answer; [[ $answer == REMOVE ]] || exit 1 ;; *) exit 64 ;; esac
target=/opt/netguard-agent
unit=/etc/systemd/system/netguard-agent.service
[[ ! -L $target && ! -L $unit ]] || { echo 'Refusing symlink installation.'; exit 1; }
if [[ -d $target ]]; then
    [[ $(readlink -f -- "$target") == /opt/netguard-agent ]] || exit 1
    [[ -z $(find "$target" -type l -print -quit) ]] || { echo 'Refusing symlink inside installation.'; exit 1; }
fi
helper="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/linux_agent_setup.py"
python=''
for candidate in python3 /usr/libexec/platform-python; do
    if command -v "$candidate" >/dev/null; then python=$candidate; break; fi
done
[[ -n $python && -f $helper ]] || { echo 'Python/helper missing; no files removed.'; exit 1; }
if [[ -f $unit ]]; then
    [[ $(systemctl show netguard-agent -p WorkingDirectory --value) == "$target" ]] || { echo 'Nonstandard service; manual review required.'; exit 1; }
    systemctl stop netguard-agent
    systemctl disable netguard-agent
fi
"$python" -B "$helper" stop-owned
for path in /etc/sudoers.d/netguard-checks /usr/local/sbin/netguard-run-check /usr/local/libexec/netguard-checks; do
    [[ ! -L $path ]] || { echo 'Refusing symlink runner path.'; exit 1; }
done
rm -f -- "$unit" /etc/sudoers.d/netguard-checks /usr/local/sbin/netguard-run-check
rm -f -- /usr/local/libexec/netguard-checks/cve_check_linux.sh /usr/local/libexec/netguard-checks/maintenance_linux.sh
for file in netguard_agent.py software_inventory.py remote_checks.py restart_agent.sh check_scripts/cve_check_linux.sh check_scripts/maintenance_linux.sh; do
    rm -f -- "$target/$file"
done
if [[ $purge == 1 && -d $target ]]; then
    [[ $(readlink -f -- "$target") == /opt/netguard-agent ]] || exit 1
    rm -rf -- "$target"
fi
systemctl daemon-reload
echo 'Agent uninstalled. Settings/logs remain unless --purge-data was selected. Historical check output in /var/lib/netguard-checks is retained. Delete the device in NetGuard separately.'
