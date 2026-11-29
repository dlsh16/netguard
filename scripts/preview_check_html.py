"""Render a local reference as escaped, offline HTML. Never execute the source."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from security import check_reports
from security.check_export import build_html, KST, MAX_BYTES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path,
                        default=Path(r'C:\Users\user\Desktop\MBCO-IT01_10.60.8.150_20260423.html'))
    parser.add_argument('--output', type=Path, help='HTML output file outside the Git worktree (default: temporary directory)')
    args = parser.parse_args()
    source = args.source.resolve()
    target = args.output.resolve() if args.output else Path(tempfile.mkdtemp(prefix='netguard-html-preview-')) / 'reference.html'
    if target == ROOT or ROOT in target.parents:
        parser.error('Reference output may contain sensitive data; choose a location outside the Git worktree')
    if target == source:
        parser.error('Output must not overwrite the reference source')
    if not source.is_file() or source.stat().st_size > MAX_BYTES:
        parser.error('Source must be a local report file no larger than 4 MiB')
    data = source.read_bytes()
    parsed = check_reports.parse_report(source.name, data)
    if not parsed['rows']:
        parser.error('No report rows found')
    rows = [dict(code=r['code'], item_name=r['name'], category=r['category'], result_status=r['status'],
                 result_value=r['value'], evidence=r['evidence'], recommendation=r['recommendation']) for r in parsed['rows']]
    stamp = check_reports._extract_info(check_reports._decode_bytes(data), '점검 일시')
    started = datetime.fromisoformat(stamp) if stamp else None
    if started and started.tzinfo is None:
        started = started.replace(tzinfo=KST)
    run = dict(id=1, run_type=parsed['info']['run_type'], source_tool=parsed['info']['source_tool'],
               notes=json.dumps(parsed['info']), started_at=started, completed_at=None)
    with patch.object(check_reports, 'REPORT_STORAGE_DIR', source.parent):
        report = build_html(run, rows, dict(storage_path=str(source), original_name=source.name))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(report)
    print(json.dumps({'html': str(target), 'rows': len(rows), 'bytes': len(report)}))


if __name__ == '__main__':
    main()
