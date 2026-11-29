"""Offline, Korean check reports. Original Agent results take precedence over mutable item labels."""
import json
import re
import threading
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from html import escape
from io import BytesIO
from pathlib import Path

from security import check_reports

MAX_ROWS = 1000
MAX_BYTES = 4 * 1024 * 1024
FONT_DIR = Path(__file__).resolve().parents[1] / 'assets' / 'fonts'
_font_lock = threading.Lock()
KST = timezone(timedelta(hours=9))


def date_label(value):
    if not value:
        return '미기록'
    if isinstance(value, datetime):
        return value.astimezone(KST).strftime('%Y-%m-%d %H:%M:%S KST')
    return str(value)


def result_label(row):
    raw = row.get('raw_status', '')
    if raw in ('정상', '양호', '주의', '경고', '취약', '확인필요', '수동점검', '수동 점검', '해당없음'):
        return raw
    return {'pass': '정상', 'fail': '취약', 'warn': '주의', 'na': '수동 / 미판정'}.get(row.get('status'), '미판정')


def prepare_report(run, records, source=None):
    if len(records) > MAX_ROWS:
        raise ValueError('PDF는 점검 1회당 1,000개 항목까지 지원합니다.')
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
                raise ValueError('점검 원본이 PDF 처리 한도(4 MiB)를 초과했습니다.')
            data = path.read_bytes()
            if len(data) > MAX_BYTES:
                raise ValueError('점검 원본이 PDF 처리 한도를 초과했습니다.')
            parsed = check_reports.parse_report(source['original_name'], data, {'run_type': run['run_type']})
            if not parsed['rows']:
                raise ValueError('점검 원본에 읽을 수 있는 결과가 없습니다.')
            rows = parsed['rows']
            # These scripts use "review needed" for manual checks, not an automatic warning.
            for row in rows:
                if row.get('raw_status') in ('확인필요', '수동점검', '수동 점검'):
                    row['status'] = 'na'
            note = '저장된 원본 결과 기준입니다. 자동 점검 결과와 수동 확인 항목을 구분하여 검토하세요.'
    if not rows:
        raise ValueError('다운로드할 점검 결과가 없습니다.')
    if len(rows) > MAX_ROWS or len(json.dumps(rows, ensure_ascii=False).encode('utf-8')) > MAX_BYTES:
        raise ValueError('PDF 처리 한도(1,000개 항목 / 4 MiB)를 초과했습니다.')
    if not snapshot:
        note += ' 이력에 서버 정보 스냅샷이 없어 서버명·IP·OS는 현재 장비 등록 정보를 표시합니다.'
    return info, rows, note


def build_pdf(run, records, source=None):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    info, rows, note = prepare_report(run, records, source)
    with _font_lock:
        if 'NetGuardKorean' not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont('NetGuardKorean', str(FONT_DIR / 'NanumGothic-Regular.ttf')))
            pdfmetrics.registerFont(TTFont('NetGuardKoreanBold', str(FONT_DIR / 'NanumGothic-Bold.ttf')))
    ink = colors.HexColor('#172B39')
    muted = colors.HexColor('#475569')
    border = colors.HexColor('#CAD3DA')
    styles = {
        'body': ParagraphStyle('body', fontName='NetGuardKorean', fontSize=9, leading=13,
                               textColor=ink, wordWrap='CJK', splitLongWords=True, alignment=TA_LEFT),
        'title': ParagraphStyle('title', fontName='NetGuardKoreanBold', fontSize=20, leading=28, textColor=ink),
        'section': ParagraphStyle('section', fontName='NetGuardKoreanBold', fontSize=12, leading=18,
                                  textColor=ink, spaceBefore=14, spaceAfter=7, keepWithNext=True),
        'header': ParagraphStyle('header', fontName='NetGuardKoreanBold', fontSize=9, leading=13,
                                 textColor=colors.white, wordWrap='CJK'),
        'note': ParagraphStyle('note', fontName='NetGuardKorean', fontSize=8, leading=12,
                               textColor=muted, wordWrap='CJK'),
    }
    def p(value, style='body'):
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str('--' if value is None or value == '' else value))
        return Paragraph(escape(text).replace('\n', '<br/>'), styles[style])

    output = BytesIO()
    title = {'security': '서버 취약점 점검 결과', 'maintenance': '서버 정기점검 결과'}.get(run['run_type'], '서버 점검 결과')
    doc = SimpleDocTemplate(output, pagesize=landscape(A4), rightMargin=14*mm, leftMargin=14*mm,
                            topMargin=14*mm, bottomMargin=16*mm, title=title, author='NetGuard')
    width = doc.width
    story = [p(title, 'title'), Spacer(1, 6*mm)]

    class ReportTable(Table):
        def split(self, available_width, available_height):
            parts = super().split(available_width, available_height)
            # A continuation header belongs at the next page, not below a second fragment on the same page.
            return [parts[0], PageBreak()] + parts[1:] if len(parts) > 1 else parts

    def table(headers, data, ratios):
        values = [[p(h, 'header') for h in headers]] + [[p(c) for c in row] for row in data]
        t = ReportTable(values, colWidths=[width*r/sum(ratios) for r in ratios], repeatRows=1,
                  splitByRow=1, splitInRow=1, hAlign='LEFT')
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), ink), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F3F6F8')]),
            ('LINEBELOW', (0, 0), (-1, -1), 0.35, border),
            ('LEFTPADDING', (0, 0), (-1, -1), 7), ('RIGHTPADDING', (0, 0), (-1, -1), 7),
            ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(t)

    table(['서버명', 'IP 주소', '운영체제'], [[info['hostname'], info['ip_address'], info['os_type']]], [3, 2, 5])
    table(['실행 일시', '완료 일시', '점검 이력 / 수집 도구'],
          [[date_label(run.get('started_at')), date_label(run.get('completed_at')),
            '#{} / {}'.format(run['id'], run.get('source_tool') or 'Agent')]], [3, 3, 4])
    counts = Counter(r['status'] for r in rows)
    story += [p('결과 요약', 'section'), p('정상 {} / {}건 ({}%)'.format(counts['pass'], len(rows), round(counts['pass']*100/len(rows), 1)))]
    table(['전체', '정상 / 양호', '주의 / 경고', '취약 / 실패', '수동 / 미판정 / 해당없음'],
          [[len(rows), counts['pass'], counts['warn'], counts['fail'], counts['na']]], [1, 1, 1, 1, 2])
    story += [Spacer(1, 3*mm), p(note, 'note'), p('분류별 현황', 'section')]
    groups = defaultdict(Counter)
    for row in rows:
        groups[row.get('category') or '미분류'][row['status']] += 1
    table(['분류', '전체', '정상', '주의 / 경고', '취약', '수동 등'],
          [[name, sum(c.values()), c['pass'], c['warn'], c['fail'], c['na']] for name, c in sorted(groups.items())], [3, 1, 1, 1, 1, 1])
    actions = [r for r in rows if r['status'] in ('fail', 'warn')]
    def item_code(row):
        return re.sub(r'^(MAINTENANCE|SECURITY|COMBINED)-', '', row['code'])
    story.append(p('조치 필요 항목 · {}건'.format(len(actions)), 'section'))
    if actions:
        table(['항목 ID', '점검 항목', '결과', '조치 권고사항'],
              [[item_code(r), r['name'], result_label(r), r.get('recommendation')] for r in actions], [2, 3, 1, 6])
    else:
        story.append(p('취약·주의·경고로 분류된 항목이 없습니다. 수동 확인 항목은 상세 결과를 확인하세요.'))
    story.append(p('전체 상세 결과 · {}건'.format(len(rows)), 'section'))
    table(['항목 ID', '분류', '점검 항목', '판단 기준', '결과', '상세 내용', '조치 권고사항'],
          [[item_code(r), r.get('category'), r['name'], r.get('evidence'), result_label(r), r.get('value'), r.get('recommendation')] for r in rows],
          [1.5, 1.2, 2.1, 2.5, 1, 3.2, 3.2])

    def footer(canvas, document):
        canvas.saveState()
        canvas.setStrokeColor(border)
        canvas.line(14*mm, 12*mm, landscape(A4)[0]-14*mm, 12*mm)
        canvas.setFont('NetGuardKorean', 8)
        canvas.setFillColor(muted)
        canvas.drawString(14*mm, 8*mm, 'NetGuard | 점검 이력 #{} | 시간대 KST (UTC+09:00)'.format(run['id']))
        canvas.drawRightString(landscape(A4)[0]-14*mm, 8*mm, '{} 페이지'.format(document.page))
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
