"""Standalone HTML exports, using synthetic reports only."""
import base64
import hashlib
from html import escape
from html.parser import HTMLParser
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from security import check_reports
from security.check_export import ASSET_DIR, MAX_BYTES, build_html, prepare_report


class ReportDocument(HTMLParser):
    """Collect actual elements and detail cells, not tag-like escaped text."""
    def __init__(self, content):
        super().__init__(convert_charrefs=True)
        self.elements, self.rows, self.scripts = [], [], []
        self.in_details = self.in_script = False
        self.row = self.cell = None
        self.feed(content.decode('utf-8'))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.elements.append((tag, attrs))
        if tag == 'table' and attrs.get('id') == 'mainTable':
            self.in_details = True
        if self.in_details and tag == 'tr' and 'data-status' in attrs:
            self.row = {'status': attrs['data-status'], 'cells': []}
        if self.row is not None and tag in ('th', 'td'):
            self.cell = ''
        if tag == 'script':
            self.in_script = True
            self.scripts.append('')

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data
        if self.in_script:
            self.scripts[-1] += data

    def handle_endtag(self, tag):
        if tag in ('th', 'td') and self.cell is not None:
            self.row['cells'].append(self.cell)
            self.cell = None
        if tag == 'tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        if tag == 'table':
            self.in_details = False
        if tag == 'script':
            self.in_script = False


class CheckHtmlTests(unittest.TestCase):
    def setUp(self):
        self.run = dict(id=7, run_type='maintenance', source_tool='Agent', notes=json.dumps({
            'hostname': '샘플 서버', 'ip_address': '192.0.2.10', 'os_type': 'Windows Server'}),
            started_at=datetime(2026, 11, 29, 1, 0, tzinfo=timezone.utc), completed_at=None)
        self.row = dict(code='MAINTENANCE-M-01', item_name='서비스 확인', category='시스템', result_status='pass',
                        result_value='정상', evidence='서비스 상태', recommendation='없음',
                        hostname='changed-device', ip_address='192.0.2.99', os_type='changed-os')

    def test_snapshot_metadata_and_detail_structure(self):
        content = build_html(self.run, [self.row])
        self.assertEqual(content, build_html(self.run, [self.row]))
        document = ReportDocument(content)
        self.assertEqual(document.rows, [{'status': 'normal', 'cells': [
            'M-01', '시스템', '서비스 확인', '서비스 상태', '정상', '정상', '없음']}])
        for expected in ('샘플 서버', '192.0.2.10', 'Windows Server', '2026-11-29 10:00:00 KST',
                         '전체 1건', '100.0', '미기록'):
            self.assertIn(expected, content.decode())
        self.assertNotIn('changed-device', content.decode())
        self.assertNotIn('192.0.2.99', content.decode())
        for status in ('warning', 'critical', 'manual', 'na'):
            self.assertIn(f'class="stat {status}"><strong>0</strong>', content.decode())

    def test_all_untrusted_fields_are_text_not_script_or_img_elements(self):
        payload = '\"><script>window.injected=true</script><img src="https://untrusted.invalid/x" onerror="alert(1)"> & 한글'
        run = dict(self.run, id=payload, source_tool=payload,
                   notes=json.dumps(dict(hostname=payload, ip_address=payload, os_type=payload)))
        row = dict(self.row, **{key: payload for key in (
            'code', 'item_name', 'category', 'result_value', 'evidence', 'recommendation')})
        content = build_html(run, [row])
        document = ReportDocument(content)
        self.assertEqual(document.rows[0]['cells'], [payload] * 4 + ['정상', payload, payload])
        self.assertIn(escape(payload, quote=True), content.decode())
        self.assertEqual(document.scripts, [(ASSET_DIR / 'report.js').read_text(encoding='utf-8')])
        for tag, attrs in document.elements:
            self.assertNotIn(tag, ('img', 'iframe', 'object', 'embed', 'link'))
            self.assertFalse(any(key.startswith('on') for key in attrs), (tag, attrs))
            self.assertNotIn('src', attrs)

    def test_csp_offline_script_hash_and_no_external_assets(self):
        document = ReportDocument(build_html(self.run, [self.row]))
        csp = next(attrs['content'] for tag, attrs in document.elements
                   if tag == 'meta' and attrs.get('http-equiv') == 'Content-Security-Policy')
        digest = base64.b64encode(hashlib.sha256(document.scripts[0].encode()).digest()).decode()
        for directive in ("default-src 'none'", "base-uri 'none'", "form-action 'none'",
                          f"script-src 'sha256-{digest}'"):
            self.assertIn(directive, csp)
        self.assertNotIn("script-src 'unsafe-inline'", csp)
        for _, attrs in document.elements:
            self.assertFalse(any(key in attrs for key in ('src', 'href', 'srcset', 'action')))

    def test_original_source_preferred_and_raw_statuses_preserved(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(check_reports, 'REPORT_STORAGE_DIR', Path(directory)):
            source = Path(directory) / 'remote.csv'
            statuses = ['정상', '주의', '경고', '취약', '확인필요', '수동점검', '해당없음']
            source.write_text('항목ID,점검항목,분류,점검결과,상세내용\n' + ''.join(
                f'M-{i},원본 이름 {i},계정,{status},원본 상세 {i}\n' for i, status in enumerate(statuses)), encoding='utf-8-sig')
            ref = dict(storage_path=str(source), original_name=source.name)
            info, rows, note = prepare_report(self.run, [self.row], ref)
            self.assertEqual([r['raw_status'] for r in rows], statuses)
            self.assertEqual(info['hostname'], '샘플 서버')
            self.assertNotIn('현재 등록', note)
            document = ReportDocument(build_html(self.run, [self.row], ref))
            self.assertEqual([r['status'] for r in document.rows],
                             ['normal', 'warning', 'critical', 'critical', 'manual', 'manual', 'na'])
            self.assertEqual([r['cells'][4] for r in document.rows], statuses)
            self.assertEqual([r['cells'][2] for r in document.rows], [f'원본 이름 {i}' for i in range(7)])

    def test_original_html_does_not_execute_or_copy_source_assets(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(check_reports, 'REPORT_STORAGE_DIR', Path(directory)):
            source = Path(directory) / 'remote.html'
            source.write_text('<script>window.sourceExecuted=true</script><img src="https://untrusted.invalid/x">'
                '<table><thead><tr><th>항목ID</th><th>점검항목</th><th>점검결과</th><th>상세내용</th></tr></thead>'
                '<tbody><tr><td>M-01</td><td>원본 항목</td><td>정상</td><td>원본 상세</td></tr></tbody></table>', encoding='utf-8')
            content = build_html(self.run, [self.row], dict(storage_path=str(source), original_name=source.name))
            self.assertNotIn('sourceExecuted', content.decode())
            self.assertNotIn('untrusted.invalid', content.decode())
            self.assertEqual(ReportDocument(content).rows[0]['cells'][2], '원본 항목')

    def test_long_rows_and_all_1000_items_have_no_omissions(self):
        detail = ('매우 긴 상세 내용 ' + 'x' * 80 + '\n') * 30
        rows = [dict(self.row, code=f'ITEM-{i}', result_value=detail + f'END-{i}') for i in range(8)]
        document = ReportDocument(build_html(self.run, rows))
        self.assertEqual(len(document.rows), 8)
        for i, row in enumerate(document.rows):
            self.assertEqual(row['cells'][0], f'ITEM-{i}')
            self.assertEqual(row['cells'][5], detail + f'END-{i}')
        rows = [dict(self.row, code=f'ITEM-{i}') for i in range(1000)]
        self.assertEqual([r['cells'][0] for r in ReportDocument(build_html(self.run, rows)).rows],
                         [r['code'] for r in rows])

    def test_empty_1001_rows_and_oversized_content_rejected(self):
        for rows in ([], [self.row] * 1001, [dict(self.row, result_value='x' * MAX_BYTES)]):
            with self.subTest(count=len(rows)), self.assertRaises(ValueError):
                prepare_report(self.run, rows)

    def test_original_source_limits_and_path_validation(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(check_reports, 'REPORT_STORAGE_DIR', Path(directory)):
            source = Path(directory) / 'remote.csv'
            ref = dict(storage_path=str(source), original_name=source.name)
            for content in ('x' * (MAX_BYTES + 1), '항목ID,점검항목\n' + 'M-1,원본\n' * 1001, 'no rows'):
                source.write_text(content, encoding='utf-8')
                with self.subTest(length=len(content)), self.assertRaises(ValueError):
                    prepare_report(self.run, [self.row], ref)
            for path in (Path(directory), Path(directory).parent / 'outside.csv'):
                with self.assertRaises(ValueError):
                    prepare_report(self.run, [self.row], dict(ref, storage_path=str(path)))

    def test_missing_source_and_invalid_snapshot_fall_back_explicitly(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(check_reports, 'REPORT_STORAGE_DIR', Path(directory)):
            source = dict(storage_path=str(Path(directory) / 'missing.csv'), original_name='missing.csv')
            for notes in ('{}', '[]', 'null', 'invalid json', None):
                info, rows, note = prepare_report(dict(self.run, notes=notes), [self.row], source)
                self.assertEqual(info['hostname'], 'changed-device')
                self.assertEqual(info['ip_address'], '192.0.2.99')
                self.assertIn('현재 장비', note)
                self.assertIn('원본 파일이 없어', note)
                self.assertEqual(rows[0]['name'], self.row['item_name'])


class HtmlApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_download_requires_authenticated_session(self):
        from app import app
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            for suffix in ('html', 'pdf'):
                for headers in ({}, {'Authorization': 'Bearer invalid'}):
                    result = await client.get('/api/security/checks/runs/1/' + suffix, headers=headers)
                    self.assertEqual(result.status_code, 401)

    async def test_retired_pdf_and_render_error_statuses(self):
        from fastapi import FastAPI
        from api import check_export_routes as routes
        app = FastAPI()
        app.include_router(routes.router)
        conn, pool = AsyncMock(), MagicMock()
        pool.acquire.return_value.__aenter__.return_value = conn
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            with patch.object(routes, 'get_db_pool', AsyncMock(return_value=pool)) as get_pool:
                self.assertEqual((await client.get('/api/security/checks/runs/1/pdf')).status_code, 410)
                get_pool.assert_not_awaited()
                conn.fetchrow.return_value = None
                self.assertEqual((await client.get('/api/security/checks/runs/1/html')).status_code, 404)
                conn.fetchrow.return_value = {'status': 'running'}
                self.assertEqual((await client.get('/api/security/checks/runs/1/html')).status_code, 409)
                conn.fetchrow.return_value = {'status': 'completed'}
                conn.fetch.return_value = []
                for error, status in ((ValueError('invalid report'), 422), (OSError('missing asset'), 503), (RuntimeError('private traceback'), 500)):
                    with patch.object(routes, 'build_html', side_effect=error), patch.object(routes.logger, 'exception'):
                        response = await client.get('/api/security/checks/runs/1/html')
                    self.assertEqual(response.status_code, status)
                    self.assertNotIn('private traceback', response.text)
                    self.assertFalse(routes._render_slot.locked())
                self.assertEqual(conn.fetch.call_args.args[-1], 1001)


if __name__ == '__main__':
    unittest.main()
