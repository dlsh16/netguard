"""Prepare the Rocky 10.2 x86_64 offline repository on an online build PC.

Requires zstandard on the build PC only. RPM trust is checked by DNF on the
destination, not inferred from the transport hashes in our inventory.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

import zstandard

ROCKY = 'https://dl.rockylinux.org/vault/rocky/10.2/{}/x86_64/os/'
PG = 'https://download.postgresql.org/pub/repos/yum/18/redhat/rhel-10.2-x86_64/'
KEY = 'PGDG-RPM-GPG-KEY-RHEL'
KEY_HASH = 'a70c9527426017d00fa4e6f9d2941d515357a27a7be82e155248ece53bbe5453'
PG_NAMES = ('postgresql18', 'postgresql18-server', 'postgresql18-contrib', 'postgresql18-libs')
RPM = '{http://linux.duke.edu/metadata/rpm}'
COMMON = '{http://linux.duke.edu/metadata/common}'
REPO = '{http://linux.duke.edu/metadata/repo}'
FILES = '{http://linux.duke.edu/metadata/filelists}'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fetch(url, path, expected=None):
    if expected and path.is_file() and sha(path.read_bytes()) == expected:
        return path.read_bytes()
    tmp = path.with_suffix(path.suffix + '.part')
    subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location',
                    '--proto', '=https', '--retry', '3', '--max-time', '180',
                    '--output', str(tmp), url], check=True)
    data = tmp.read_bytes()
    if expected and sha(data) != expected:
        raise RuntimeError('SHA256 mismatch: ' + url)
    tmp.replace(path)
    return data


def read_xml(cache, label, url, kind):
    index = ET.fromstring(fetch(url + 'repodata/repomd.xml', cache / (label + '.xml')))
    primary = index.find(REPO + f"data[@type='{kind}']")
    href = primary.find(REPO + 'location').get('href')
    digest = primary.find(REPO + 'checksum')
    if digest.get('type') != 'sha256' or not re.fullmatch(r'repodata/[\w.-]+', href):
        raise RuntimeError('Unexpected repository metadata: ' + url)
    data = fetch(url + href, cache / Path(href).name, digest.text)
    if href.endswith('.zst'):
        data = zstandard.ZstdDecompressor().decompress(data, max_output_size=256*1024*1024)
    else:
        data = gzip.decompress(data)
    return ET.fromstring(data)


def metadata(cache, label, url):
    packages = {}
    for pkg in read_xml(cache, label, url, 'primary'):
        name = pkg.findtext(COMMON + 'name')
        if pkg.findtext(COMMON + 'arch') not in ('noarch', 'x86_64'):
            continue
        if label == 'pgdg':
            if name not in PG_NAMES or pkg.find(COMMON + 'version').get('rel') != '1PGDG.rhel10.2':
                continue
            if pkg.find(COMMON + 'version').get('ver') != '18.7':
                continue
        elif name.startswith(('postgresql', 'timescaledb')):
            continue
        # This fixed archive contains several errata for some package names.
        if name not in packages or build_time(pkg) > build_time(packages[name]):
            packages[name] = pkg
    return packages


def build_time(pkg):
    return int(pkg.find(COMMON + 'time').get('build'))


def entries(pkg, field):
    return [el.get('name') for el in pkg.findall(COMMON + 'format/' + RPM + field + '/' + RPM + 'entry')]


def select_packages(roots, packages, provides):
    # A running Rocky host already supplies the OS itself. Don't offer replacement
    # kernels, init, crypto policy or a second libpq/curl provider in this repo.
    base = {'bash', 'glibc', 'filesystem', 'setup', 'systemd', 'systemd-libs',
            'coreutils', 'coreutils-single', 'util-linux', 'util-linux-core',
            'pam', 'pam-libs', 'ca-certificates', 'openssl-libs', 'libgcc',
            'rpm', 'shadow-utils', 'libselinux', 'libcap', 'libuuid', 'libxcrypt',
            'gawk', 'grep', 'sed', 'findutils', 'tzdata', 'crypto-policies'}
    todo = list(roots)
    selected = set()
    while todo:
        name = todo.pop()
        if name in selected or name in base:
            continue
        selected.add(name)
        for cap in entries(packages[name], 'requires'):
            options = set(provides[cap])
            if not options or options & (base | selected):
                continue
            if 'postgresql18-libs' in options:
                todo.append('postgresql18-libs')
            elif cap in options:
                todo.append(cap)
            elif 'python3' in options:
                todo.append('python3')
            else:
                todo.append(min(options, key=lambda item: (len(item), item)))
    return sorted(selected)


def add_index_entry(index, dest, kind, root, namespace, stamp):
    ET.register_namespace('', namespace[1:-1])
    raw = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    packed = gzip.compress(raw, mtime=0)
    filename = sha(packed) + '-' + kind + '.xml.gz'
    (dest / filename).write_bytes(packed)
    entry = ET.SubElement(index, REPO + 'data', type=kind)
    ET.SubElement(entry, REPO + 'checksum', type='sha256').text = sha(packed)
    ET.SubElement(entry, REPO + 'open-checksum', type='sha256').text = sha(raw)
    ET.SubElement(entry, REPO + 'location', href='repodata/' + filename)
    ET.SubElement(entry, REPO + 'timestamp').text = stamp
    ET.SubElement(entry, REPO + 'size').text = str(len(packed))
    ET.SubElement(entry, REPO + 'open-size').text = str(len(raw))


def write_index(repo, selected, packages, cache, repos):
    # Preserve the publisher's dependency entries, checksums and relative paths.
    # DNF resolves the transaction on the destination, using only these RPMs.
    dest = repo / 'repodata'
    dest.mkdir(exist_ok=True)
    primary = ET.Element(COMMON + 'metadata', packages=str(len(selected)))
    for name in selected:
        primary.append(packages[name])
    wanted = {pkg.findtext(COMMON + 'checksum') for pkg in primary}
    files = ET.Element(FILES + 'filelists', packages=str(len(selected)))
    for label, url in repos:
        for pkg in read_xml(cache, label, url, 'filelists'):
            if pkg.get('pkgid') in wanted:
                files.append(pkg)
                wanted.remove(pkg.get('pkgid'))
    if wanted:
        raise RuntimeError('Incomplete upstream file lists. Refresh the repository cache.')
    stamp = str(max(build_time(packages[name]) for name in selected))
    index = ET.Element(REPO + 'repomd')
    ET.SubElement(index, REPO + 'revision').text = stamp
    ET.register_namespace('rpm', RPM[1:-1])
    add_index_entry(index, dest, 'primary', primary, COMMON, stamp)
    add_index_entry(index, dest, 'filelists', files, FILES, stamp)
    ET.register_namespace('', REPO[1:-1])
    ET.ElementTree(index).write(dest / 'repomd.xml', encoding='utf-8', xml_declaration=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path)
    parser.add_argument('--inventory-only', action='store_true')
    args = parser.parse_args()
    cache = args.work / 'cache'
    cache.mkdir(parents=True, exist_ok=True)
    packages = {}
    sources = {}
    repos = [('pgdg', PG), ('BaseOS', ROCKY.format('BaseOS')), ('AppStream', ROCKY.format('AppStream'))]
    for label, url in repos:
        items = metadata(cache, label, url)
        print(label, len(items), flush=True)
        for name, pkg in items.items():
            if name not in packages:
                packages[name] = pkg
                sources[name] = url
    provides = defaultdict(list)
    for name, pkg in packages.items():
        for cap in entries(pkg, 'provides'):
            provides[cap].append(name)
        for file in pkg.findall(COMMON + 'format/' + COMMON + 'file'):
            provides[file.text].append(name)
    roots = [*PG_NAMES, 'python3', 'python3-libs', 'python3-pip', 'python3-pip-wheel']
    selected = select_packages(roots, packages, provides)
    print('RPMs:', len(selected), ', '.join(selected), flush=True)
    if args.inventory_only:
        return
    out = args.work / 'offline' / 'rocky-10.2-x86_64'
    repo = out / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    fetch('https://download.postgresql.org/pub/repos/yum/keys/' + KEY, out / KEY, KEY_HASH)

    def download(name):
        pkg = packages[name]
        href = pkg.find(COMMON + 'location').get('href')
        checksum = pkg.find(COMMON + 'checksum')
        if checksum.get('type') != 'sha256' or not re.fullmatch(r'(?:Packages/[a-z0-9]/)?[\w.+~-]+\.rpm', href):
            raise ValueError('Unexpected RPM metadata: ' + href)
        path = repo / href
        path.parent.mkdir(exist_ok=True, parents=True)
        url = sources[name] + href
        fetch(url, path, checksum.text)
        return {'name': name, 'url': url, 'sha256': checksum.text}

    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(download, selected))
    write_index(repo, selected, packages, cache, repos)
    info = dict(os='rocky', version='10.2', architecture='x86_64', python='3.12',
                postgresql_provider='PGDG', postgresql='18.7', packages=records)
    (out / 'platform.json').write_text(json.dumps(info, indent=2), encoding='utf-8')
    sums = ''.join(sha(path.read_bytes()) + '  ' + path.relative_to(out).as_posix() + '\n'
                   for path in sorted(out.rglob('*')) if path.is_file() and path.name != 'SHA256SUMS.txt')
    (out / 'SHA256SUMS.txt').write_bytes(sums.encode('ascii'))
    print('Prepared:', out)


if __name__ == '__main__':
    main()
