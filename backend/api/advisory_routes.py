import asyncio
import re
import os
import stat
import tempfile
import logging
import yaml
from fastapi import APIRouter, HTTPException, Query, Request, Response, UploadFile, File
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from config import settings
from database import get_db_pool
from api.routes import _require_admin, _config_yaml_path
from security.advisories import families, match_reason, parse_rss, save_advisories, sync_advisories, sync_interval, sync_changed, MAX_FEED

router = APIRouter(prefix='/api/security/advisories',tags=['advisories'])
logger = logging.getLogger('netguard.advisories')


def settings_locked():
    return any(key in os.environ for key in ('NETGUARD_ADVISORY_SYNC_ENABLED', 'NETGUARD_ADVISORY_SYNC_INTERVAL'))


class SyncSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: StrictBool
    interval_seconds: int = Field(ge=300, le=86400, strict=True)


@router.post('/settings')
async def update_sync_settings(payload: SyncSettings, request: Request):
    _require_admin(request)
    if settings_locked():
        raise HTTPException(409, '서비스 환경변수에서 RSS 동기화 설정을 관리하고 있습니다.')
    path, temporary = _config_yaml_path(), None
    try:
        if path.exists():
            with path.open(encoding='utf-8-sig') as source:
                data = yaml.safe_load(source) or {}
        else:
            data = {}
        if not isinstance(data, dict):
            raise ValueError('Configuration must be a mapping')
        data.update(advisory_sync_enabled=payload.enabled, advisory_sync_interval=payload.interval_seconds)
        path.parent.mkdir(parents=True, exist_ok=True)
        mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as target:
            temporary = target.name
            os.chmod(temporary, mode)
            yaml.safe_dump(data, target, allow_unicode=True, sort_keys=False)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
        temporary = None
    except (OSError, ValueError, yaml.YAMLError) as exc:
        logger.error('RSS settings persistence failed: %s', type(exc).__name__)
        raise HTTPException(500, 'RSS 설정을 저장하지 못했습니다. config 폴더의 서비스 계정 쓰기 권한과 YAML을 확인하세요. 기존 설정은 유지됩니다.') from None
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
            except OSError:
                logger.error('Could not remove temporary RSS configuration file; check config directory permissions')
    settings.ADVISORY_SYNC_ENABLED = payload.enabled
    settings.ADVISORY_SYNC_INTERVAL = payload.interval_seconds
    sync_changed.set()
    logger.info('RSS settings saved: automatic=%s interval_seconds=%s', payload.enabled, payload.interval_seconds)
    return {'automatic': payload.enabled, 'interval_seconds': payload.interval_seconds, 'settings_locked': False}


@router.get('')
async def search_advisories(response: Response, q: str = Query('',max_length=200), page: int = Query(1,ge=1),
                            page_size: int = Query(20,ge=1,le=100)):
    response.headers['Cache-Control']='no-store'
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        term = '%' + q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_') + '%'
        rows = await conn.fetch('''SELECT * FROM security_advisories WHERE title ILIKE $1 OR summary ILIKE $1
            ORDER BY published_at DESC NULLS LAST,id LIMIT $2 OFFSET $3''',term,page_size,(page-1)*page_size)
        total = await conn.fetchval('SELECT count(*) FROM security_advisories WHERE title ILIKE $1 OR summary ILIKE $1',term)
        status = await conn.fetchrow('SELECT * FROM advisory_sync WHERE provider=$1',settings.ADVISORY_PROVIDER)
        inventory = await conn.fetch('''SELECT DISTINCT d.id AS device_id,d.name AS server_name,
            host(d.ip_address) AS ip_address,i.name AS software_name,i.version AS software_version,
            i.last_seen AS inventory_at,i.source,s.collected_at AS snapshot_at,
            s.received_at AS report_received_at,s.status AS collection_status
            FROM software_inventory i JOIN devices d ON d.id=i.device_id
            LEFT JOIN software_inventory_status s ON s.device_id=d.id
            WHERE d.enabled AND d.type='server' AND i.present
            UNION ALL SELECT d.id,d.name,host(d.ip_address),d.os_version,'',NULL::timestamptz,
                'os',NULL::timestamptz,NULL::timestamptz,NULL::varchar
            FROM devices d WHERE d.enabled AND d.type='server' AND COALESCE(d.os_version,'')<>'' ''')
    def match():
        result = []
        software_families = {r['software_name']:families(r['software_name']) for r in inventory}
        family_index, token_index = {}, {}
        for index, software in enumerate(inventory):
            for family in software_families[software['software_name']]:
                family_index.setdefault(family,set()).add(index)
            tokens = re.findall(r'\w+',software['software_name'].casefold())
            if tokens:
                token_index.setdefault(tokens[0],set()).add(index)
        for row in rows:
            item, matches = dict(row), []
            text = item['title']+' '+item['summary']
            advisory_families = families(text)
            candidates = set()
            for family in advisory_families:
                candidates.update(family_index.get(family,()))
            for token in set(re.findall(r'\w+',text.casefold())):
                candidates.update(token_index.get(token,()))
            for index in sorted(candidates):
                software=inventory[index]
                reason = match_reason(item,software,advisory_families,software_families[software['software_name']])
                if reason:
                    matches.append(dict(software,reason=reason))
            grouped = {}
            for software in matches:
                key=(software['server_name'].strip().casefold(),software['ip_address'])
                row=grouped.setdefault(key,dict(software,software=[]))
                entry=next((s for s in row['software'] if (s['name'],s['version'],s['reason']) ==
                    (software['software_name'],software['software_version'],software['reason'])),None)
                if entry is None:
                    entry=dict(name=software['software_name'],version=software['software_version'],
                               reason=software['reason'],observations=[])
                    row['software'].append(entry)
                observed=software['inventory_at']
                snapshot=software['snapshot_at']
                freshness='unknown' if not observed or not snapshot else 'observed' if observed>=snapshot else 'retained'
                observation=dict(source=software['source'],observed_at=observed,snapshot_at=snapshot,
                    received_at=software['report_received_at'],collection_status=software['collection_status'],freshness=freshness)
                if observation not in entry['observations']:
                    entry['observations'].append(observation)
            unique=[grouped[key] for key in sorted(grouped)]
            for row in unique:
                row['software'].sort(key=lambda s:(s['name'].casefold(),s['version'] or '',s['reason']))
                versions={}
                for entry in row['software']:
                    versions.setdefault(entry['name'].casefold(),set()).add(entry['version'])
                    entry['observations'].sort(key=lambda o:(o['source'],str(o['observed_at'] or '')))
                    times=[o['observed_at'] for o in entry['observations'] if o['observed_at']]
                    entry['observed_at']=max(times) if times else None
                    states={o['freshness'] for o in entry['observations']}
                    entry['freshness']='observed' if 'observed' in states else 'retained' if states=={'retained'} else 'unknown'
                for entry in row['software']:
                    entry['multiple_versions']=len(versions[entry['name'].casefold()]-{''})>1
                # Compatibility timestamp must not make older entries look newly observed.
                times=[o['observed_at'] for s in row['software'] for o in s['observations']]
                row['inventory_at']=min(times) if times and all(times) else None
                row['software_name']='\n'.join(s['name'] for s in row['software'])
                row['software_version']='\n'.join(s['version'] or '미확인' for s in row['software'])
                row['reason']=' · '.join(dict.fromkeys(s['reason'] for s in row['software']))
            item.update(matches=unique[:200],match_count=len(unique),candidate_only=True)
            result.append(item)
        return result
    items = await asyncio.to_thread(match)
    return dict(items=items,total=total,page=page,page_size=page_size,sync=dict(status) if status else None,
                automatic=settings.ADVISORY_SYNC_ENABLED,interval_seconds=sync_interval(settings),settings_locked=settings_locked())


@router.post('/sync')
async def sync_now(request: Request):
    _require_admin(request)
    try:
        return await sync_advisories(await get_db_pool(),settings.ADVISORY_PROVIDER)
    except Exception as exc:
        raise HTTPException(502,'RSS 수신 실패. 방화벽/DNS를 확인하거나 RSS 파일을 반입하세요.') from exc


@router.post('/import')
async def import_rss(request: Request,file: UploadFile = File(...)):
    _require_admin(request)
    data = await file.read(MAX_FEED+1)
    try:
        entries = await asyncio.to_thread(parse_rss,data)
    except Exception as exc:
        raise HTTPException(400,'유효한 KISA 보안공지 RSS XML 파일이 아닙니다.') from exc
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        await save_advisories(conn,entries)
    return {'status':'ok','count':len(entries)}
