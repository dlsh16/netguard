"""Local PDF layout verification. Never uploads the reference or executes its HTML/scripts."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from security import check_reports
from security.check_pdf import build_pdf, KST


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    source = args.reference.resolve()
    data = source.read_bytes()
    parsed = check_reports.parse_report(source.name, data)
    if not parsed['rows']:
        raise SystemExit('No report rows found')
    rows = [dict(code=r['code'], item_name=r['name'], category=r['category'], result_status=r['status'],
                 result_value=r['value'], evidence=r['evidence'], recommendation=r['recommendation']) for r in parsed['rows']]
    stamp = check_reports._extract_info(check_reports._decode_bytes(data), '점검 일시')
    run = dict(id=1, run_type=parsed['info']['run_type'], source_tool=parsed['info']['source_tool'],
               notes=json.dumps(parsed['info']), started_at=datetime.fromisoformat(stamp).replace(tzinfo=KST) if stamp else None,
               completed_at=None)
    with patch.object(check_reports, 'REPORT_STORAGE_DIR', source.parent):
        pdf = build_pdf(run, rows, dict(storage_path=str(source), original_name=source.name))
    target = args.output / 'NetGuard-maintenance-reference.pdf'
    target.write_bytes(pdf)
    import pymupdf as fitz
    doc = fitz.open(target)
    for i,page in enumerate(doc):
        page.get_pixmap(matrix=fitz.Matrix(1.25,1.25)).save(args.output / ('maintenance-page-{:02d}.png'.format(i+1)))
    print(json.dumps({'pdf':str(target), 'pages':len(doc), 'rows':len(rows)}, ensure_ascii=False))
    security_run=dict(run,id=2,run_type='security',source_tool='Security check (sample)',notes=json.dumps(dict(hostname='샘플 보안 서버',ip_address='192.0.2.20',os_type='Linux')))
    security_pdf=build_pdf(security_run,[dict(rows[0],code='U-01',item_name='계정 정책 확인',result_status='fail',
                        result_value='샘플 결과: 검토 필요',evidence='조직의 계정 정책 기준',recommendation='계정 설정 검토')])
    sample=args.output/'NetGuard-security-sample.pdf'
    sample.write_bytes(security_pdf)
    sample_doc=fitz.open(sample)
    for i,page in enumerate(sample_doc):
        page.get_pixmap(matrix=fitz.Matrix(1.25,1.25)).save(args.output/('security-page-{:02d}.png'.format(i+1)))


if __name__=='__main__':main()
