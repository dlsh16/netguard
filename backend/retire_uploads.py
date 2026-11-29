"""One-time, user-requested retirement of manual reports; remote job results survive."""
import asyncio
import logging
from pathlib import Path
from security.check_reports import REPORT_STORAGE_DIR

logger=logging.getLogger('netguard.checks')
ROOT=Path(__file__).resolve().parents[1]


async def retire_manual_reports(conn):
    await conn.execute('''CREATE TABLE IF NOT EXISTS maintenance_migrations(name TEXT PRIMARY KEY,completed_at TIMESTAMPTZ DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS retired_report_files(path TEXT PRIMARY KEY);''')
    async with conn.transaction():
        if not await conn.fetchval("SELECT 1 FROM maintenance_migrations WHERE name='v1.2.69-retire-manual-reports'"):
            ids=await conn.fetch('SELECT id FROM check_runs r WHERE NOT EXISTS(SELECT 1 FROM agent_check_jobs j WHERE j.run_id=r.id)')
            values=[r['id'] for r in ids]
            await conn.execute('INSERT INTO retired_report_files(path) SELECT storage_path FROM report_files WHERE run_id=ANY($1::int[]) ON CONFLICT DO NOTHING',values)
            await conn.execute('DELETE FROM check_results WHERE run_id=ANY($1::int[])',values)
            await conn.execute('DELETE FROM report_files WHERE run_id=ANY($1::int[])',values)
            await conn.execute('DELETE FROM check_runs WHERE id=ANY($1::int[])',values)
            await conn.execute("INSERT INTO maintenance_migrations(name) VALUES('v1.2.69-retire-manual-reports')")
            logger.info('Retired manual check reports: %s runs; remote job results preserved',len(values))
    roots=[Path(REPORT_STORAGE_DIR).resolve(),(ROOT/'backend/data/security_reports').resolve()]
    for row in await conn.fetch('SELECT path FROM retired_report_files'):
        path=Path(row['path'])
        resolved=path.resolve()
        if not path.is_absolute() or path.is_symlink() or not any(root in resolved.parents for root in roots):
            logger.warning('Manual report file outside managed storage; administrator review required: %s',path)
            continue
        try:
            await asyncio.to_thread(path.unlink,missing_ok=True)
        except OSError:
            logger.warning('Manual report file deletion pending: %s',path)
            continue
        await conn.execute('DELETE FROM retired_report_files WHERE path=$1',str(path))
