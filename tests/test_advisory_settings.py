"""RSS settings use temporary files; never connect to a real feed or database."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import httpx
import yaml
from fastapi import FastAPI, Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import config
from api import advisory_routes
from security import advisories


class SettingsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / 'config' / 'config.yaml'
        self.path.parent.mkdir()
        self.original = 'smtp_host: keep.local\ndb_password: test-only-secret\nadvisory_sync_enabled: false\nadvisory_sync_interval: 900\n'
        self.path.write_text(self.original, encoding='utf-8')
        self.runtime = SimpleNamespace(ADVISORY_SYNC_ENABLED=False, ADVISORY_SYNC_INTERVAL=900)
        self.wake = asyncio.Event()
        self.patches = [patch.object(advisory_routes, '_config_yaml_path', return_value=self.path),
                        patch.object(advisory_routes, 'settings', self.runtime),
                        patch.object(advisory_routes, 'sync_changed', self.wake),
                        patch.dict(os.environ, {}, clear=True)]
        for p in self.patches:
            p.start()
        app = FastAPI()
        @app.middleware('http')
        async def identity(request: Request, call_next):
            request.state.user = {'role': request.headers.get('X-Test-Role', 'admin')}
            return await call_next(request)
        app.include_router(advisory_routes.router)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test')

    async def asyncTearDown(self):
        await self.client.aclose()
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    async def test_persist_apply_reload_preserve_other_keys_and_no_credentials_in_response(self):
        result = await self.client.post('/api/security/advisories/settings', json={'enabled': True, 'interval_seconds': 300})
        self.assertEqual(result.status_code, 200, result.text)
        saved = yaml.safe_load(self.path.read_text(encoding='utf-8'))
        self.assertEqual(saved['db_password'], 'test-only-secret')
        self.assertEqual(saved['smtp_host'], 'keep.local')
        self.assertNotIn('test-only-secret', result.text)
        self.assertTrue(self.runtime.ADVISORY_SYNC_ENABLED)
        self.assertTrue(self.wake.is_set())
        with patch.object(config, '__file__', str(self.root / 'backend' / 'config.py')):
            restored = config.load_settings()
        self.assertTrue(restored.ADVISORY_SYNC_ENABLED)
        self.assertEqual(restored.ADVISORY_SYNC_INTERVAL, 300)

    async def test_failed_atomic_replace_preserves_disk_runtime_and_no_temp_residue(self):
        with patch.object(advisory_routes.os, 'replace', side_effect=PermissionError('fixture denied')):
            result = await self.client.post('/api/security/advisories/settings', json={'enabled': True, 'interval_seconds': 300})
        self.assertEqual(result.status_code, 500)
        self.assertEqual(self.path.read_text(encoding='utf-8'), self.original)
        self.assertFalse(self.runtime.ADVISORY_SYNC_ENABLED)
        self.assertFalse(self.wake.is_set())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    async def test_operator_invalid_payload_and_environment_override_do_not_write(self):
        url = '/api/security/advisories/settings'
        body = {'enabled': True, 'interval_seconds': 300}
        self.assertEqual((await self.client.post(url, json=body, headers={'X-Test-Role': 'operator'})).status_code, 403)
        for bad in ({**body, 'interval_seconds': 299}, {**body, 'interval_seconds': 86401},
                    {**body, 'interval_seconds': True}, {**body, 'enabled': 'true'}, {**body, 'url': 'http://localhost'}):
            self.assertEqual((await self.client.post(url, json=bad)).status_code, 422)
        with patch.dict(os.environ, {'NETGUARD_ADVISORY_SYNC_ENABLED': 'false'}):
            self.assertTrue(advisory_routes.settings_locked())
            self.assertEqual((await self.client.post(url, json=body)).status_code, 409)
        self.assertEqual(self.path.read_text(encoding='utf-8'), self.original)

    async def test_malformed_yaml_cannot_be_overwritten(self):
        self.path.write_text('- list is not config\n', encoding='utf-8')
        result = await self.client.post('/api/security/advisories/settings', json={'enabled': True, 'interval_seconds': 300})
        self.assertEqual(result.status_code, 500)
        self.assertEqual(self.path.read_text(encoding='utf-8'), '- list is not config\n')
        self.assertFalse(self.runtime.ADVISORY_SYNC_ENABLED)

    async def test_default_polling_and_explicit_offline_override(self):
        self.assertTrue(config.Settings().ADVISORY_SYNC_ENABLED)
        self.assertEqual(config.Settings().ADVISORY_SYNC_INTERVAL, 300)
        with patch.object(config, '__file__', str(self.root / 'backend' / 'config.py')):
            self.assertFalse(config.load_settings().ADVISORY_SYNC_ENABLED)


class LoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_setting_change_wakes_idle_loop_without_restart(self):
        wake, fetched = asyncio.Event(), asyncio.Event()
        settings = SimpleNamespace(ADVISORY_SYNC_ENABLED=False, ADVISORY_SYNC_INTERVAL=300, ADVISORY_PROVIDER='kisa-rss')
        async def fetch(*args):
            fetched.set()
        action = AsyncMock(side_effect=fetch)
        with patch.object(advisories, 'sync_changed', wake), patch.object(advisories, 'sync_advisories', action):
            task = asyncio.create_task(advisories.advisory_loop(None, settings))
            try:
                await asyncio.sleep(0)
                action.assert_not_called()
                settings.ADVISORY_SYNC_ENABLED = True
                wake.set()
                await asyncio.wait_for(fetched.wait(), 1)
                action.assert_awaited_once()
                settings.ADVISORY_SYNC_ENABLED = False
                wake.set()
                await asyncio.sleep(.01)
                action.assert_awaited_once()
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

    async def test_startup_does_not_construct_nvd_checker(self):
        import app
        def discard(coroutine):
            coroutine.close()
            return Mock()
        with patch.object(app, 'init_db', AsyncMock()), patch.object(app, 'get_db_pool', AsyncMock()), \
             patch.object(app, 'SNMPCollector'), patch.object(app, 'EnvCollector'), patch.object(app, 'AlertManager'), \
             patch('security.cve_checker.CVEChecker') as checker, patch.object(app.asyncio, 'create_task', side_effect=discard):
            await app.startup()
            checker.assert_not_called()


if __name__ == '__main__':
    unittest.main()
