import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest
import httpx
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from security import check_reports
from security.check_pdf import build_pdf, prepare_report
from pypdf import PdfReader


class CheckPdfTests(unittest.TestCase):
    def setUp(self):
        self.run = dict(id=7, run_type='maintenance', source_tool='Agent', notes=json.dumps({
            'hostname':'샘플 서버', 'ip_address':'192.0.2.10', 'os_type':'Windows Server'}),
            started_at=datetime(2026,11,29,1,0,tzinfo=timezone.utc), completed_at=None)
        self.row = dict(code='M-01', item_name='서비스 확인', category='시스템', result_status='pass',
                        result_value='정상', evidence='서비스 상태', recommendation='없음')

    def test_korean_font_summary_zero_and_metadata(self):
        pdf = build_pdf(self.run, [self.row])
        pages = PdfReader(BytesIO(pdf)).pages
        text = ''.join(p.extract_text() for p in pages)
        for expected in ('샘플 서버', '192.0.2.10', '정상 1 / 1건', '2026-11-29 10:00:00 KST', '서비스 확인', '0'):
            self.assertIn(expected, text)
        embedded = [font.get_object().get('/FontDescriptor', {}).get_object().get('/FontFile2')
                    for page in pages for font in page['/Resources']['/Font'].get_object().values()
                    if font.get_object().get('/FontDescriptor')]
        self.assertTrue(any(embedded))

    def test_original_preferred_no_html_execution_and_raw_warning(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(check_reports, 'REPORT_STORAGE_DIR', Path(directory)):
            source=Path(directory)/'remote.csv'
            source.write_text('항목ID,점검항목,분류,점검결과,상세내용\nM-01,원본 이름,계정,경고,검토\n', encoding='utf-8-sig')
            info,rows,note=prepare_report(self.run,[self.row],dict(storage_path=str(source),original_name='remote.csv'))
            self.assertEqual(rows[0]['raw_status'],'경고')
            self.assertEqual(rows[0]['name'],'원본 이름')
            self.assertNotIn('현재 등록',note)
            self.row['result_value']='<img src="https://untrusted.invalid/x"> & 한글'
            text=''.join(p.extract_text() for p in PdfReader(BytesIO(build_pdf(self.run,[self.row]))).pages)
            self.assertIn('<img',text)

    def test_long_rows_split_with_repeated_headings_no_omission(self):
        rows=[dict(self.row,code='ITEM-'+str(i),result_value=('매우 긴 상세 내용 '+('x'*80)+'\n')*30) for i in range(8)]
        pages=PdfReader(BytesIO(build_pdf(self.run,rows))).pages
        self.assertGreater(len(pages),8)
        text=''.join(p.extract_text() for p in pages)
        for i in range(8):self.assertIn('ITEM-'+str(i),text)
        self.assertGreater(text.count('판단 기준'),1)

    def test_missing_snapshot_fallback_and_limits(self):
        self.run['notes']='{}'
        _,_,note=prepare_report(self.run,[self.row])
        self.assertIn('현재 장비',note)
        with self.assertRaises(ValueError):prepare_report(self.run,[])
        with self.assertRaises(ValueError):prepare_report(self.run,[self.row]*1001)
        with self.assertRaises(ValueError):prepare_report(self.run,[self.row],{'storage_path':'C:/outside/secret','original_name':'x.csv'})


class PdfAuthenticationTests(unittest.IsolatedAsyncioTestCase):
    async def test_download_requires_authenticated_session(self):
        from app import app
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            for headers in ({},{'Authorization':'Bearer invalid'}):
                result=await client.get('/api/security/checks/runs/1/pdf',headers=headers)
                self.assertEqual(result.status_code,401)


if __name__=='__main__':unittest.main()
