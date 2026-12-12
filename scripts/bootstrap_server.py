"""Fresh installation helpers; never reset an existing NetGuard database."""
import argparse
import asyncio
import os
from pathlib import Path
import secrets
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]


def write_config():
    import yaml
    path = ROOT / 'config' / 'config.yaml'
    template = yaml.safe_load((ROOT / 'config' / 'config.example.yaml').read_text(encoding='utf-8-sig'))
    template.update(db_host='127.0.0.1', db_port=5432, db_name='netguard', db_user='netguard',
                    db_password=secrets.token_urlsafe(36), jwt_secret=secrets.token_hex(48),
                    advisory_sync_enabled=False, alert_emails=[])
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        yaml.safe_dump(template, stream, allow_unicode=True, sort_keys=False)
    if os.name != 'nt':
        path.chmod(0o640)


def create_database(args):
    import psycopg2
    from psycopg2 import sql
    import yaml
    cfg = yaml.safe_load((ROOT / 'config' / 'config.yaml').read_text(encoding='utf-8'))
    conn = psycopg2.connect(host=args.host, port=5432, user='postgres', dbname='postgres',
                            connect_timeout=10, password=os.environ.get('NETGUARD_SETUP_PG_PASSWORD'))
    try:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname='netguard' UNION ALL SELECT 1 FROM pg_roles WHERE rolname='netguard'")
            if cur.fetchone():
                raise RuntimeError('Existing netguard DB/role: fresh installer cannot continue. No existing credentials were changed.')
            cur.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(
                sql.Identifier('netguard'), sql.Literal(cfg['db_password'])))
            cur.execute(sql.SQL('CREATE DATABASE {} OWNER {} ENCODING {} TEMPLATE template0').format(
                sql.Identifier('netguard'), sql.Identifier('netguard'), sql.Literal('UTF8')))
    finally:
        conn.close()


async def initialize_schema():
    password = os.environ.get('NETGUARD_SETUP_ADMIN_PASSWORD', '')
    if len(password) < 12:
        raise RuntimeError('Set an initial administrator password of at least 12 characters.')
    sys.path.insert(0, str(ROOT / 'backend'))
    from database import init_db, close_db_pool, get_db_pool
    from auth.jwt_handler import hash_password
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            if await conn.fetchval("SELECT to_regclass('public.users') IS NOT NULL"):
                raise RuntimeError('Existing users table: schema bootstrap refused.')
        await init_db()
        async with pool.acquire() as conn:
            result = await conn.execute("UPDATE users SET password_hash=$1 WHERE username='admin'", hash_password(password))
            if result != 'UPDATE 1':
                raise RuntimeError('Initial admin password was not assigned.')
    finally:
        await close_db_pool()


def stage_source(args):
    dest = Path(args.destination).resolve()
    if dest == ROOT or ROOT in dest.parents or dest in ROOT.parents:
        raise RuntimeError('Source and install directories must be separate.')
    if dest.exists() and any(dest.iterdir()):
        raise RuntimeError('Install directory must be new or empty.')
    dest.mkdir(parents=True, exist_ok=True)
    excluded = {'__pycache__', '.git', 'venv', '.venv', 'data', 'logs', 'config.yaml',
                'agent_config.json', 'remote_check_pending.json', 'check_output', 'output'}
    def ignore(folder, names):
        return [name for name in names if name in excluded or name.endswith(('.log', '.pyc', '.zip', '_config.json'))]
    for name in ('backend', 'frontend', 'scripts', 'agent', 'docs', 'deploy'):
        source = ROOT / name
        if source.exists():
            shutil.copytree(source, dest / name, ignore=ignore)
    (dest / 'config').mkdir()
    shutil.copy2(ROOT / 'config' / 'config.example.yaml', dest / 'config' / 'config.example.yaml')
    shutil.copy2(ROOT / 'requirements.txt', dest / 'requirements.txt')
    for name in ('logs', 'data'):
        (dest / name).mkdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('config')
    sub.add_parser('schema')
    db = sub.add_parser('database')
    db.add_argument('--host', default='127.0.0.1')
    stage = sub.add_parser('stage')
    stage.add_argument('destination')
    args = parser.parse_args()
    if args.command == 'config':
        write_config()
    elif args.command == 'database':
        create_database(args)
    elif args.command == 'schema':
        asyncio.run(initialize_schema())
    else:
        stage_source(args)


if __name__ == '__main__':
    main()
