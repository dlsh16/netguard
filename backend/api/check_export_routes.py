"""Authenticated standalone HTML downloads from saved check results."""
import asyncio
import logging
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response
from starlette.concurrency import run_in_threadpool

from database import get_db_pool
from security.check_export import build_html, MAX_ROWS

router = APIRouter(tags=['check-reports'])
logger = logging.getLogger('netguard.check_export')
_render_slot = asyncio.Semaphore(1)


@router.get('/api/security/checks/runs/{run_id}/pdf', deprecated=True)
async def retired_pdf(run_id: int):
    raise HTTPException(410, 'PDF 다운로드는 HTML 다운로드로 변경되었습니다. 화면을 새로고침하세요.')


@router.get('/api/security/checks/runs/{run_id}/html')
async def download_html(run_id: int):
    if _render_slot.locked():
        raise HTTPException(429, '다른 보고서를 생성 중입니다. 잠시 후 다시 시도하세요.', headers={'Retry-After': '5'})
    async with _render_slot:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            run = await conn.fetchrow('SELECT * FROM check_runs WHERE id=$1', run_id)
            if not run:
                raise HTTPException(404, '점검 이력이 없습니다.')
            if run['status'] != 'completed':
                raise HTTPException(409, '완료된 점검만 다운로드할 수 있습니다.')
            records = await conn.fetch('''SELECT i.code,i.name AS item_name,i.category,r.result_status,
                r.result_value,r.evidence,r.recommendation,d.name AS hostname,host(d.ip_address) AS ip_address,
                d.os_version AS os_type FROM check_results r JOIN check_items i ON i.id=r.check_item_id
                JOIN devices d ON d.id=r.device_id WHERE r.run_id=$1 ORDER BY r.id LIMIT $2''', run_id, MAX_ROWS+1)
            source = await conn.fetchrow('SELECT original_name,storage_path FROM report_files WHERE run_id=$1 ORDER BY id LIMIT 1', run_id)
        try:
            report = await run_in_threadpool(build_html, dict(run), [dict(r) for r in records], dict(source) if source else None)
        except OSError:
            logger.exception('HTML report source or template unavailable: run_id=%s', run_id)
            raise HTTPException(503, '점검 보고서 원본/템플릿 파일과 읽기 권한을 확인하세요.') from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except Exception:
            logger.exception('HTML report rendering failed: run_id=%s', run_id)
            raise HTTPException(500, 'HTML 보고서 생성에 실패했습니다. 서버 로그를 확인하세요.') from None
    filename = 'NetGuard-{}-{}.html'.format('취약점점검' if run['run_type']=='security' else '정기점검', run_id)
    return Response(report, media_type='text/html', headers={
        'Content-Disposition': 'attachment; filename="NetGuard-check-{}.html"; filename*=UTF-8\'\'{}'.format(run_id, quote(filename)),
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "sandbox allow-scripts; default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'",
    })
