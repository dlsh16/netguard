"""Download, but do not install, CPython 3.12 offline wheels from PyPI."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from email.parser import BytesParser
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--target', choices=('windows', 'linux', 'both'), default='both')
    args = parser.parse_args()
    targets = ('windows', 'linux') if args.target == 'both' else (args.target,)
    for target in targets:
        dest = args.output / ('python312-' + target)
        dest.mkdir(parents=True, exist_ok=True)
        platforms = ['win_amd64'] if target == 'windows' else ['manylinux_2_17_x86_64', 'manylinux2014_x86_64', 'manylinux_2_28_x86_64']
        command = [sys.executable, '-m', 'pip', 'download', '--index-url', 'https://pypi.org/simple',
                   '--only-binary=:all:', '--python-version', '312', '--implementation', 'cp',
                   '--abi', 'cp312', '--dest', str(dest), '-r', str(ROOT / 'requirements.txt'),
                   'websockets==16.0']
        # pip evaluates environment markers on the download host, not the target.
        if target == 'linux':
            command.append('uvloop==0.22.1')
        for platform in platforms:
            command.extend(['--platform', platform])
        subprocess.run(command, check=True)
        wheels = sorted(dest.glob('*.whl'))
        if not wheels:
            raise RuntimeError('No wheels downloaded.')
        checksums = ''.join(hashlib.sha256(path.read_bytes()).hexdigest() + '  ' + path.name + '\n' for path in wheels)
        (dest / 'SHA256SUMS.txt').write_text(checksums, encoding='ascii')
        versions = {}
        for path in wheels:
            with ZipFile(path) as archive:
                names = [name for name in archive.namelist() if name.endswith('.dist-info/METADATA')]
                if len(names) != 1:
                    raise RuntimeError('Invalid wheel metadata: ' + path.name)
                info = BytesParser().parsebytes(archive.read(names[0]))
                name, version = info['Name'], info['Version']
                if name in versions and versions[name] != version:
                    raise RuntimeError('Mixed versions in output directory; use a new directory: ' + name)
                versions[name] = version
        (dest / 'requirements-lock.txt').write_text(''.join(name + '==' + version + '\n' for name, version in sorted(versions.items())), encoding='ascii')
        (dest / 'bundle-info.json').write_text(json.dumps({
            'python': '3.12', 'target': target, 'architecture': 'x86_64', 'source': 'https://pypi.org/simple',
            'requirements_sha256': hashlib.sha256((ROOT / 'requirements.txt').read_bytes()).hexdigest(),
            'note': 'Downloaded only. Installation and runtime tests not performed. OS runtimes are separate.',
        }, indent=2), encoding='utf-8')
        print('Prepared: ' + str(dest))


if __name__ == '__main__':
    main()
