"""Standalone, escaped HTML reports. Never serve executable Agent report source."""
import base64
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from string import Template

from security import check_reports

MAX_ROWS = 1000
MAX_BYTES = 4 * 1024 * 1024
ASSET_DIR = Path(__file__).resolve().parents[1] / 'assets' / 'check_report'
KST = timezone(timedelta(hours=9))
LABELS = {'normal': '정상', 'warning': '주의', 'critical': '경고 / 취약', 'manual': '확인필요', 'na': '해당없음'}


def date_label(value):
    if not value:
        return '미기록'
    if isinstance(value, datetime):
        return value.astimezone(KST).strftime('%Y-%m-%d %H:%M:%S KST')
    return str(value)


def prepare_report(run, records, source=None):
    if len(records) > MAX_ROWS:
        raise ValueError('보고서는 점검 1회당 1,000개 항목까지 지원합니다.')
    try:
        info = json.loads(run.get('notes') or '{}')
    except (ValueError, TypeError):
        info = {}
    if not isinstance(info, dict):
        info = {}
    snapshot = all(info.get(k) for k in ('hostname', 'ip_address'))
    first = records[0] if records else {}
    for key in ('hostname', 'ip_address', 'os_type'):
        info[key] = info.get(key) or first.get(key) or '미기록'
    rows = [dict(code=r['code'], name=r['item_name'], category=r['category'],
                 status=r['result_status'], value=r['result_value'], evidence=r['evidence'],
                 recommendation=r['recommendation']) for r in records]
    note = '저장된 DB 결과 기준입니다. 원본 파일이 없어 항목명·분류는 현재 등록 정보를 사용합니다.'
    if source:
        path = Path(source['storage_path']).resolve()
        root = check_reports.REPORT_STORAGE_DIR.resolve()
        if root not in path.parents:
            raise ValueError('점검 원본 파일 경로를 확인하세요.')
        if path.is_file():
            if path.stat().st_size > MAX_BYTES:
                raise ValueError('점검 원본이 보고서 처리 한도(4 MiB)를 초과했습니다.')
            data = path.read_bytes()
            if len(data) > MAX_BYTES:
                raise ValueError('점검 원본이 보고서 처리 한도를 초과했습니다.')
            parsed = check_reports.parse_report(source['original_name'], data, {'run_type': run['run_type']})
            if not parsed['rows']:
                raise ValueError('점검 원본에 읽을 수 있는 결과가 없습니다.')
            rows = parsed['rows']
            for row in rows:
                if row.get('raw_status') in ('확인필요', '수동점검', '수동 점검'):
                    row['status'] = 'na'
            note = '저장된 원본 결과 기준입니다. 자동 점검 결과와 수동 확인 항목을 구분하여 검토하세요.'
    if not rows:
        raise ValueError('다운로드할 점검 결과가 없습니다.')
    if len(rows) > MAX_ROWS or len(json.dumps(rows, ensure_ascii=False).encode('utf-8')) > MAX_BYTES:
        raise ValueError('보고서 처리 한도(1,000개 항목 / 원본 4 MiB)를 초과했습니다.')
    if not snapshot:
        note += ' 이력에 서버 정보 스냅샷이 없어 서버명·IP·OS는 현재 장비 등록 정보를 표시합니다.'
    return info, rows, note


def category(row):
    raw = str(row.get('raw_status') or '').strip().casefold()
    if raw in ('경고', '취약', '불량', '실패', '위험', 'fail', 'bad', 'critical'):
        return 'critical'
    if raw in ('확인필요', '수동점검', '수동 점검', 'review', 'manual'):
        return 'manual'
    if raw in ('해당없음', '해당 없음', 'n/a', 'na', 'not applicable'):
        return 'na'
    return {'pass': 'normal', 'warn': 'warning', 'fail': 'critical', 'na': 'manual'}.get(row.get('status'), 'manual')


def label(row):
    raw = row.get('raw_status', '')
    return raw if raw in ('정상', '양호', '주의', '경고', '취약', '확인필요', '수동점검', '수동 점검', '해당없음') else LABELS[category(row)]


def text(value):
    return escape(str('--' if value is None or value == '' else value), quote=True)


def item_code(row):
    return re.sub(r'^(MAINTENANCE|SECURITY|COMBINED)-', '', str(row['code']))


def build_html(run, records, source=None):
    info, rows, note = prepare_report(run, records, source)
    counts = Counter(category(row) for row in rows)
    title = {'security': '서버 취약점 점검 결과', 'maintenance': '서버 정기점검 결과'}.get(run['run_type'], '서버 점검 결과')
    summary = ''.join('<div class="stat {}"><strong>{}</strong><span>{}</span></div>'.format(key, counts[key], caption)
                      for key, caption in LABELS.items())
    groups = defaultdict(Counter)
    for row in rows:
        groups[row.get('category') or '미분류'][category(row)] += 1
    group_rows = []
    for name, count in sorted(groups.items()):
        total = sum(count.values())
        ratio = round(count['normal'] * 100 / total, 1)
        group_rows.append('<tr><th scope="row">{}</th><td>{}</td>{}<td><progress max="100" value="{}" aria-label="정상률"></progress> {}%</td></tr>'.format(
            text(name), total, ''.join('<td>{}</td>'.format(count[key]) for key in LABELS), ratio, ratio))
    actions = [row for row in rows if category(row) in ('critical', 'warning')]
    action_rows = ''.join('<li class="{}"><h3>{} · {} <span class="badge">{}</span></h3><p>{}</p></li>'.format(
        category(row), text(item_code(row)), text(row['name']), text(label(row)), text(row.get('recommendation'))) for row in actions)
    detail_rows = ''.join('<tr data-status="{}"><td class="code">{}</td><td>{}</td><th scope="row">{}</th><td>{}</td><td class="status {}">{}</td><td class="detail">{}</td><td class="action">{}</td></tr>'.format(
        category(row), text(item_code(row)), text(row.get('category')), text(row['name']), text(row.get('evidence')),
        category(row), text(label(row)), text(row.get('value')), text(row.get('recommendation'))) for row in rows)
    fields = [('서버명', info['hostname']), ('IP 주소', info['ip_address']), ('운영체제', info['os_type']),
              ('점검 일시', date_label(run.get('started_at'))), ('완료 일시', date_label(run.get('completed_at'))),
              ('점검 이력 / 수집 도구', '#{} / {}'.format(run['id'], run.get('source_tool') or 'Agent'))]
    metadata = ''.join('<div><dt>{}</dt><dd>{}</dd></div>'.format(text(k), text(v)) for k, v in fields)
    css = (ASSET_DIR / 'report.css').read_text(encoding='utf-8')
    script = (ASSET_DIR / 'report.js').read_text(encoding='utf-8')
    digest = base64.b64encode(hashlib.sha256(script.encode('utf-8')).digest()).decode('ascii')
    template = Template((ASSET_DIR / 'report.html').read_text(encoding='utf-8'))
    html = template.substitute(title=text(title), css=css, script=script, script_hash=digest, metadata=metadata,
        summary=summary, total=len(rows), ratio=round(counts['normal'] * 100 / len(rows), 1), note=text(note),
        groups=''.join(group_rows), actions=action_rows or '<li>주의·경고·취약 항목이 없습니다.</li>',
        action_count=len(actions), details=detail_rows, run_id=text(run['id']))
    return html.encode('utf-8')
