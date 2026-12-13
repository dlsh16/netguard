"""Build update or offline installation ZIPs without live settings or runtime data."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
ROCKY = 'rocky-10.2-x86_64'


def rocky_payload(root):
    """Allow only the staged RPM repository and matching Linux wheels."""
    allowed = set()
    for folder in (ROCKY, 'python312-linux'):
        sums = root / folder / 'SHA256SUMS.txt'
        allowed.add(sums)
        for line in sums.read_text(encoding='ascii').splitlines():
            digest, name = line.split('  ', 1)
            pattern = (r'(?:platform\.json|PGDG-RPM-GPG-KEY-RHEL|repo/(?:Packages/[a-z0-9]/)?[\w.+~-]+\.rpm|'
                       r'repo/repodata/(?:repomd\.xml|[0-9a-f]{64}-(?:primary|filelists)\.xml\.gz))'
                       if folder == ROCKY else r'[\w.+-]+\.whl')
            if not re.fullmatch(pattern, name):
                raise ValueError('Unexpected dependency name: ' + name)
            path = root / folder / name
            if root not in path.resolve().parents or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError('Invalid dependency: ' + name)
            allowed.add(path)
    info = json.loads((root / ROCKY / 'platform.json').read_text(encoding='utf-8'))
    required = {'postgresql18', 'postgresql18-libs', 'postgresql18-server', 'postgresql18-contrib',
                'python3', 'python3-libs', 'python3-pip', 'python3-pip-wheel'}
    rpms = {path.name for path in allowed if path.suffix == '.rpm'}
    if (info['os'], info['version'], info['architecture'], info['postgresql_provider'], info['postgresql']) != (
            'rocky', '10.2', 'x86_64', 'PGDG', '18.7'):
        raise ValueError('Unexpected RPM platform')
    if not required.issubset({pkg['name'] for pkg in info['packages']}) or rpms != {
            pkg['url'].split('/')[-1] for pkg in info['packages']}:
        raise ValueError('Incomplete RPM selection')
    wheels = root / 'python312-linux'
    allowed.update([wheels / 'bundle-info.json', wheels / 'requirements-lock.txt'])
    required_files = {root / ROCKY / name for name in ('repo/repodata/repomd.xml', 'PGDG-RPM-GPG-KEY-RHEL', 'platform.json')}
    if not required_files.issubset(allowed) or not any(p.suffix == '.whl' for p in allowed):
        raise ValueError('Incomplete Rocky repository or wheel bundle')
    if allowed != {p for p in root.rglob('*') if p.is_file()}:
        raise ValueError('Missing or unlisted dependency files in ' + str(root))
    return sorted(allowed)


def files():
    raw = subprocess.check_output(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], cwd=ROOT)
    return sorted(set(raw.decode('utf-8').strip('\0').split('\0')))


def included(name, kind):
    if name.endswith(('.pyc', '.log')) or '__pycache__' in name:
        return False
    if name in ('config/config.yaml', 'agent/agent_config.json') or 'snmp_collector_0529' in name:
        return False
    if name.startswith('docs/'):
        return True
    if kind == 'server':
        return name == 'requirements.txt' or name == 'config/config.example.yaml' or name.startswith(
            ('backend/', 'frontend/', 'agent/', 'scripts/', 'deploy/', 'tests/'))
    if kind == 'windows':
        return name.startswith('agent/') and not name.endswith('.sh')
    return (name.startswith('agent/') and name.endswith(('.py', '.sh'))) or name in (
        'scripts/install_agent_linux.sh', 'scripts/uninstall_agent_linux.sh','scripts/linux_agent_setup.py',
        'scripts/enable_remote_checks_linux.sh', 'scripts/netguard-run-check')


def source_bytes(name):
    path = ROOT / name
    if path.is_symlink() or ROOT not in path.resolve().parents:
        raise ValueError('Unsafe source path: ' + name)
    data = path.read_bytes()
    # Preserve PowerShell BOM while standardizing line endings for the target OS.
    if path.suffix in ('.ps1', '.bat'):
        data = data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
    elif path.suffix in ('.sh', '.py', '.service', '.timer') or path.name == 'netguard-run-check':
        data = data.replace(b'\r\n', b'\n')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True)
    parser.add_argument('--kind', choices=('all','server','windows','linux'), default='all')
    parser.add_argument('--output-dir', type=Path, default=ROOT.parent)
    parser.add_argument('--date', help='Release filename prefix: YYYYMMDD')
    parser.add_argument('--offline-dir', type=Path, help='Explicit dependency directory, no live configurations')
    parser.add_argument('--rocky102', action='store_true', help='Bundle the Rocky 10.2 x86_64 repository')
    args = parser.parse_args()
    if not re.fullmatch(r'\d+\.\d+\.\d+', args.version):
        parser.error('Use a numeric version, such as 1.2.68')
    if args.date and not re.fullmatch(r'\d{8}', args.date):
        parser.error('Date must be YYYYMMDD')
    if args.rocky102 and (not args.offline_dir or args.kind != 'server'):
        parser.error('--rocky102 requires --offline-dir and --kind server')
    payload = rocky_payload(args.offline_dir.resolve()) if args.rocky102 else None
    args.output_dir.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip()
    dirty = bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT))
    paths = files()
    checksums = []
    for kind, label in (('server', 'NetGuard'), ('windows', 'NetGuard-Agent-Windows'), ('linux', 'NetGuard-Agent-Linux')):
        if args.kind not in ('all',kind):
            continue
        base = '{}-v{}'.format(label, args.version)
        if args.date:
            base = '{}_{}_v{}'.format(args.date, label, args.version)
        archive = args.output_dir / (base + '.zip')
        selected = [name for name in paths if included(name, kind)]
        if args.rocky102:
            selected = [name for name in selected if name not in {
                'scripts/recover_postgresql_pgdg.sh', 'scripts/install_windows.ps1', 'scripts/setup_db.py'}]
        manifest = {'version': args.version, 'revision': revision, 'dirty_source': dirty,
                    'validation': 'Source review only; runtime/installation tests skipped by request.',
                    'os_prerequisites_included': args.rocky102, 'files': {}}
        if args.rocky102:
            manifest['target'] = ROCKY
            manifest['postgresql'] = '18.7 PGDG'
        with ZipFile(archive, 'x', ZIP_DEFLATED) as target:
            for name in selected:
                data = source_bytes(name)
                entry = ZipInfo(base + '/' + name)
                entry.compress_type = ZIP_DEFLATED
                entry.create_system = 3
                executable = name.endswith('.sh') or name == 'scripts/netguard-run-check'
                entry.external_attr = (0o100755 if executable else 0o100644) << 16
                target.writestr(entry, data)
                manifest['files'][name] = hashlib.sha256(data).hexdigest()
            if args.offline_dir and kind == 'server':
                root = args.offline_dir.resolve()
                dependencies = payload if args.rocky102 else sorted(root.rglob('*'))
                for path in dependencies:
                    if not path.is_file():
                        continue
                    if path.is_symlink() or root not in path.resolve().parents:
                        raise ValueError('Unsafe dependency path: ' + str(path))
                    if not args.rocky102 and path.suffix not in ('.whl', '.json', '.txt'):
                        raise ValueError('Unexpected dependency file: ' + str(path))
                    name = 'offline/' + path.relative_to(root).as_posix()
                    data = path.read_bytes()
                    if path.name == 'SHA256SUMS.txt':
                        data = data.replace(b'\r\n', b'\n')
                    target.writestr(base + '/' + name, data)
                    manifest['files'][name] = hashlib.sha256(data).hexdigest()
            target.writestr(base + '/release-manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        with ZipFile(archive) as check:
            if check.testzip():
                raise RuntimeError('Archive verification failed: ' + str(archive))
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        checksums.append(digest + '  ' + archive.name)
        print('{} ({} files, {} bytes)'.format(archive, len(manifest['files']), archive.stat().st_size))
    summary = base if args.rocky102 else (args.date + '_' if args.date else '') + 'NetGuard-v' + args.version
    checksum = args.output_dir / (summary + '-SHA256.txt')
    with checksum.open('x', encoding='ascii', newline='\n') as file:
        file.write('\n'.join(checksums) + '\n')
    print(checksum)


if __name__ == '__main__':
    main()
