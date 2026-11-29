"""Loopback-only preview using synthetic fixtures. No production DB or collectors."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'tests')]

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import uvicorn
import database
from api import routes
from security_fixtures import DEVICES

preview = FastAPI(title='NetGuard synthetic security preview')
async def preview_pool():
    raise RuntimeError('Synthetic preview cannot access a database')


database.get_db_pool = preview_pool
for route in routes.router.routes:
    if route.path == '/security/search' or route.path.startswith('/security/cves'):
        preview.router.add_api_route('/api' + route.path, route.endpoint, methods=list(route.methods))


@preview.middleware('http')
async def preview_identity(request: Request, call_next):
    request.state.user = {'role': 'admin' if request.headers.get('authorization') == 'Bearer preview-admin' else 'operator'}
    return await call_next(request)


@preview.get('/', response_class=HTMLResponse)
async def index(role: str = 'admin', view: str = 'security'):
    role = 'operator' if role == 'operator' else 'admin'
    view = 'dashboard' if view == 'dashboard' else 'security'
    user = json.dumps({'username': 'preview-' + role, 'full_name': '미리보기', 'role': role})
    boot = f"<script>localStorage.setItem('ng_token','preview-{role}');localStorage.setItem('ng_user',JSON.stringify({user}));window.addEventListener('load',()=>navigateTo('{view}'),{{once:true}});</script>"
    html = (ROOT / 'frontend' / 'index.html').read_text(encoding='utf-8')
    html = html.replace('<head>', '<head>' + boot)
    return html


@preview.get('/api/devices')
async def devices():
    return DEVICES


@preview.get('/api/events')
@preview.get('/api/metrics/latest')
@preview.get('/api/metrics/{device_id}')
async def empty_list():
    return []


@preview.get('/api/dashboard/summary')
@preview.get('/api/thresholds/effective')
async def empty_object():
    return {}


@preview.get('/api/security/checks/summary')
async def checks():
    return {'summary': {}, 'latest_runs': [], 'item_summary': [], 'server_summary': []}


@preview.get('/api/security/advisories')
async def advisories():
    return {'items': [], 'total': 0, 'page': 1, 'page_size': 20, 'sync': None,
            'automatic': False, 'interval_seconds': 900, 'settings_locked': False}


@preview.websocket('/ws')
async def socket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            await websocket.receive_text()
            await websocket.send_json({'type': 'pong'})
    except WebSocketDisconnect:
        pass


preview.mount('/css', StaticFiles(directory=str(ROOT / 'frontend' / 'css')))
preview.mount('/js', StaticFiles(directory=str(ROOT / 'frontend' / 'js')))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8769)
    args = parser.parse_args()
    uvicorn.run(preview, host='127.0.0.1', port=args.port)
