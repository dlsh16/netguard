/* Synthetic loopback preview only; NVD must not participate in startup. */
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const base = process.env.NETGUARD_PREVIEW_URL || 'http://127.0.0.1:8769';
if (!['127.0.0.1', 'localhost'].includes(new URL(base).hostname)) throw new Error('Loopback preview only');
const output = process.env.NETGUARD_UI_OUTPUT || path.join(os.tmpdir(), 'netguard-v1.2.74-dashboard');
fs.mkdirSync(output, { recursive: true });

(async () => {
  const browser = await chromium.launch({ headless: true, channel: process.env.PLAYWRIGHT_CHANNEL || 'chrome' });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [], forbidden = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== new URL(base).origin || /\/api\/security\/(search|cves)(\/|$)/.test(url.pathname)) {
      forbidden.push(url.href); return route.abort();
    }
    return route.continue();
  });
  try {
    await page.goto(base + '/?view=dashboard');
    await page.waitForFunction(() => ws?.readyState === WebSocket.OPEN && state.devices.length > 0 && document.querySelector('#summary-srv-count').textContent !== '--');
    assert.ok(await page.locator('#device-grid').innerText());
    assert.equal(await page.locator('#page-dashboard .summary-card').count(), 4);
    assert.deepEqual(await page.locator('#page-dashboard .summary-label').allTextContents(),
      ['전체 서버', '전체 스위치', '전산실 온도', 'UPS 배터리']);
    for (const [width, height, columns] of [[1440, 1000, 4], [768, 1024, 2], [390, 844, 1], [320, 720, 1]]) {
      await page.setViewportSize({ width, height });
      const layout = await page.locator('#page-dashboard .summary-row').evaluate(el => {
        const cards = [...el.children].map(card => {
          const r = card.getBoundingClientRect();
          return { left:r.left, right:r.right, top:r.top, bottom:r.bottom, overflow:card.scrollWidth-card.clientWidth };
        });
        return { columns:getComputedStyle(el).gridTemplateColumns.split(' ').length,
          body:document.documentElement.scrollWidth-innerWidth, cards };
      });
      assert.equal(layout.columns, columns, JSON.stringify({ width, layout }));
      assert.ok(layout.body <= 2 && layout.cards.every(c => c.overflow <= 2 && c.left >= 0 && c.right <= width + 2));
      layout.cards.forEach((a, i) => layout.cards.slice(i + 1).forEach(b =>
        assert.ok(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top, 'Summary cards overlap')));
      await page.screenshot({ path:path.join(output, `dashboard-${width}.png`) });
    }
    await page.evaluate(() => navigateTo('security'));
    await page.locator('#ops-advisory-page').filter({ hasText:'건' }).waitFor();
    assert.equal(await page.locator('#page-security h1').innerText(), '보안 업데이트 권고');
    assert.doesNotMatch(await page.locator('#page-security').innerText(), /로컬 NVD|NVD 카탈로그/);
    assert.deepEqual(forbidden, [], 'No external or retired NVD requests');
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ passed:true, scenarios:['startup and websocket without NVD', 'four summary cards', '1440/768/390/320 layouts', 'RSS navigation'], output }));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
