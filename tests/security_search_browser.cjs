/* RSS UI contract tests. Feed/settings requests use an in-memory fixture. */
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const base = process.env.NETGUARD_PREVIEW_URL || 'http://127.0.0.1:8769';
if (!['127.0.0.1', 'localhost'].includes(new URL(base).hostname)) throw new Error('Loopback preview only');
const output = process.env.NETGUARD_UI_OUTPUT || path.join(os.tmpdir(), 'netguard-v1.2.74-security');
fs.mkdirSync(output, { recursive:true });

(async () => {
  const browser = await chromium.launch({ headless:true, channel:process.env.PLAYWRIGHT_CHANNEL || 'chrome' });
  const page = await browser.newPage({ viewport:{width:1440,height:1000} });
  const errors = [], forbidden = [], saves = [];
  const saved = { automatic:false, interval_seconds:900, settings_locked:false };
  let failSave = false, releaseSave, holdSave;
  const items = Array.from({ length:21 }, (_, i) => ({ id:String(i), title:`PHP 보안 업데이트 ${i + 1}`,
    url:`https://www.boho.or.kr/kr/bbs/view.do?nttId=${i + 1}`, published_at:'2026-11-27T00:00:00+09:00',
    summary:'제품 버전 확인 <img src="https://untrusted.invalid/x" onerror="window.injected=true">',
    match_count:1, matches:[{server_name:'샘플 서버',ip_address:'192.0.2.10',software_name:'PHP',software_version:'8.2.1',reason:'버전 검증 필요',inventory_at:'2026-11-27T01:00:00Z'}] }));
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== new URL(base).origin || /\/api\/security\/(search|cves)(\/|$)/.test(url.pathname)) {
      forbidden.push(url.href); return route.abort();
    }
    if (url.pathname === '/api/security/advisories/settings') {
      assert.equal(request.method(), 'POST');
      const body = request.postDataJSON(); saves.push(body);
      assert.equal(typeof body.enabled, 'boolean');
      assert.ok(Number.isInteger(body.interval_seconds) && body.interval_seconds >= 300 && body.interval_seconds <= 86400);
      if (holdSave) await holdSave;
      if (failSave) return route.fulfill({status:500,json:{detail:'Fixture settings write failed'}});
      if (saved.settings_locked) return route.fulfill({status:409,json:{detail:'Fixture environment lock'}});
      Object.assign(saved, { automatic:body.enabled, interval_seconds:body.interval_seconds });
      return route.fulfill({json:saved});
    }
    if (url.pathname === '/api/security/advisories') {
      const q = (url.searchParams.get('q') || '').toLowerCase(), current = Number(url.searchParams.get('page') || 1);
      const filtered = items.filter(item => (item.title + item.summary).toLowerCase().includes(q));
      return route.fulfill({json:{...saved,items:filtered.slice((current-1)*20,current*20),total:filtered.length,page:current,page_size:20,sync:{succeeded_at:'2026-11-27T00:00:00Z'}}});
    }
    if (url.pathname.startsWith('/api/security/advisories/')) {
      forbidden.push(url.href); return route.abort();
    }
    return route.continue();
  });
  async function ready() {
    await page.waitForFunction(() => !document.getElementById('ops-auto-enabled').disabled && document.getElementById('ops-advisory-page').textContent.includes('건'));
  }
  async function query(value) {
    const response = page.waitForResponse(r => new URL(r.url()).pathname === '/api/security/advisories' && new URL(r.url()).searchParams.get('q') === value);
    await page.locator('#ops-advisory-query').fill(value);
    await page.locator('#ops-advisory-query').press('Enter');
    await response;
  }
  try {
    await page.goto(base); await ready();
    assert.equal(await page.locator('#page-security h1').innerText(), '보안 업데이트 권고');
    assert.equal(await page.locator('.ops-advisory').count(), 20);
    assert.equal(await page.locator('.ops-advisory img').count(), 0);
    assert.equal(await page.evaluate(() => window.injected), undefined);
    assert.equal(await page.locator('#ops-settings-save').isDisabled(), true);
    await page.locator('#ops-advisory-next').click();
    await page.waitForFunction(() => document.getElementById('ops-advisory-page').textContent.startsWith('2 /'));
    assert.equal(await page.locator('.ops-advisory').count(), 1);
    await query('no-match');
    await page.locator('#ops-advisory-list').filter({hasText:'수신된 보안공지가 없습니다'}).waitFor();
    assert.equal(await page.locator('#ops-advisory-next').isDisabled(), true);
    await query('PHP'); await page.locator('.ops-advisory').first().waitFor();
    await page.locator('#ops-auto-enabled').check();
    await page.locator('#ops-auto-interval').selectOption('1800');
    await page.evaluate(() => NetGuardOperations.security(true));
    assert.equal(await page.locator('#ops-auto-interval').inputValue(), '1800', 'Refresh must preserve unsaved edits');
    holdSave = new Promise(resolve => { releaseSave = resolve; });
    await page.locator('#ops-settings-save').click();
    await page.waitForFunction(() => document.getElementById('ops-advisory-settings').getAttribute('aria-busy') === 'true');
    assert.equal(await page.locator('#ops-settings-save').isDisabled(), true);
    assert.equal(await page.locator('#ops-auto-enabled').isDisabled(), true);
    releaseSave(); holdSave = null;
    await page.locator('#ops-settings-status').filter({hasText:'저장됨'}).waitFor(); await ready();
    assert.deepEqual(saves, [{enabled:true,interval_seconds:1800}]);
    await page.reload(); await ready();
    assert.equal(await page.locator('#ops-auto-enabled').isChecked(), true);
    assert.equal(await page.locator('#ops-auto-interval').inputValue(), '1800');
    assert.match(await page.locator('#ops-sync-status').innerText(), /자동 30분/);
    failSave = true;
    await page.locator('#ops-auto-interval').selectOption('300');
    await page.locator('#ops-settings-save').click();
    await page.locator('#ops-settings-status').filter({hasText:'저장 실패'}).waitFor();
    assert.equal(await page.locator('#ops-settings-save').isDisabled(), false);
    assert.match(await page.locator('#ops-advisory-error').innerText(), /Fixture settings write failed/);
    assert.equal(saved.interval_seconds, 1800);
    failSave = false;
    await page.reload(); await ready();
    assert.equal(await page.locator('#ops-auto-interval').inputValue(), '1800');
    await page.locator('#ops-auto-enabled').uncheck();
    await page.locator('#ops-settings-save').click();
    await page.locator('#ops-settings-status').filter({hasText:'저장됨'}).waitFor();
    await page.reload(); await ready();
    assert.equal(await page.locator('#ops-auto-enabled').isChecked(), false);
    for (const width of [1440, 768, 390, 320]) {
      await page.setViewportSize({width,height:900});
      const overflow = await page.locator('#page-security').evaluate(el => ({page:el.scrollWidth-el.clientWidth,body:document.documentElement.scrollWidth-innerWidth}));
      assert.ok(Object.values(overflow).every(v => v <= 2), JSON.stringify({width,overflow}));
      await page.screenshot({path:path.join(output, `advisories-${width}.png`)});
    }
    saved.settings_locked = true; saved.interval_seconds = 600;
    await page.reload();
    await page.locator('#ops-settings-status').filter({hasText:'환경변수 고정'}).waitFor();
    for (const id of ['ops-auto-enabled', 'ops-auto-interval', 'ops-settings-save']) assert.equal(await page.locator('#'+id).isDisabled(), true);
    assert.equal(await page.locator('#ops-auto-interval').inputValue(), '600');
    await page.goto(base + '/?role=operator');
    await page.locator('.ops-advisory').first().waitFor();
    assert.equal(await page.locator('#ops-advisory-settings').isVisible(), false);
    assert.equal(await page.locator('#ops-sync').isVisible(), false);
    assert.equal(await page.locator('#ops-rss-file').isVisible(), false);
    assert.deepEqual(forbidden, [], 'No external or retired NVD requests');
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({passed:true,scenarios:['RSS search/paging','escaped text','settings save/reload','unsaved edits','pending/failed save','disable persistence','environment lock/custom interval','operator','responsive layout'],output}));
  } finally { releaseSave?.(); await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
