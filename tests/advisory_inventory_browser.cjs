// Loopback fixtures only. No RSS download, Agent invocation or production mutation.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const base=process.env.NETGUARD_PREVIEW_URL||'http://127.0.0.1:8776';
if(!['127.0.0.1','localhost'].includes(new URL(base).hostname))throw new Error('Loopback preview only');
const out=path.resolve('data/ui-advisory-inventory-1.2.75');
fs.mkdirSync(out,{recursive:true});
const observation=(freshness,observed_at)=>({source:'rpm',freshness,observed_at,snapshot_at:'2026-12-04T00:00:00Z'});
const software=(version,freshness,when)=>({name:'openssl',version,reason:'OpenSSL 제품군 일치 · 버전 검증 필요',
 multiple_versions:true,observations:[observation(freshness,when)]});
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1440,height:1000}});
 const errors=[],unexpected=[];
 page.on('pageerror',e=>errors.push(e.message));
 const entries=[software('3.5.5-6.el10_2','retained','2026-12-03T18:00:00Z'),software('3.5.9-1.el10_3','observed','2026-12-04T00:00:00Z')];
 let matches=[{server_name:'수집 상태 샘플',ip_address:'192.0.2.10',software:entries},
  {server_name:'복수 설치 샘플',ip_address:'192.0.2.11',software:entries.map(e=>({...e,observations:[observation('observed','2026-12-04T00:00:00Z')]}))}];
 await page.route('**/*',route=>{
  const u=new URL(route.request().url());
  if(u.origin!==new URL(base).origin){unexpected.push(u.href);return route.abort();}
  if(u.pathname==='/api/security/advisories')return route.fulfill({json:{automatic:false,interval_seconds:300,
   total:1,page:1,items:[{id:'fixture',title:'OpenSSL 제품 보안 업데이트 권고',url:'#',summary:'제품 버전 확인',
    match_count:matches.length,matches}],sync:null}});
  if(route.request().method()!=='GET'){unexpected.push(u.pathname);return route.abort();}
  return route.continue();
 });
 try{
  await page.goto(base);
  await page.locator('.ops-inventory-table').waitFor();
  assert.equal(await page.locator('[data-asset-group]').count(),2);
  assert.equal(await page.locator('.ops-inventory-table tbody tr').count(),4);
  assert.equal(await page.locator('[rowspan="2"]').count(),4);
  assert.equal(await page.getByText('이전 수집 정보',{exact:true}).count(),1);
  assert.equal(await page.getByText('복수 버전 관측',{exact:true}).count(),4);
  assert.match(await page.locator('.ops-inventory-table thead').innerText(),/버전 확인 시각/);
  const times=await page.locator('.ops-inventory-table time').allTextContents();
  assert.notEqual(times[0],times[1]);
  for(const width of [1440,768,390,320]){
   await page.setViewportSize({width,height:1000});
   assert.ok(await page.locator('#page-security').evaluate(el=>el.scrollWidth<=el.clientWidth+2));
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));
   await page.screenshot({path:path.join(out,`advisory-versions-${width}.png`)});
  }
  // A later complete snapshot removes the retired version without changing RSS.
  matches=[{server_name:'수집 상태 샘플',ip_address:'192.0.2.10',software:[{...entries[1],multiple_versions:false}]}];
  await page.evaluate(()=>NetGuardOperations.security(true));
  assert.equal(await page.locator('.ops-inventory-table tbody tr').count(),1);
  assert.doesNotMatch(await page.locator('.ops-inventory-table').innerText(),/3\.5\.5|이전 수집 정보|복수 버전 관측/);
  matches[0].software[0].name='<img src=x onerror=alert(1)>';
  await page.evaluate(()=>NetGuardOperations.security(true));
  assert.equal(await page.locator('.ops-inventory-table img').count(),0);
  assert.match(await page.locator('.ops-inventory-table').innerText(),/<img src=x/);
  assert.deepEqual(unexpected,[]);assert.deepEqual(errors,[]);
  console.log('PASS: version refresh, retained data, side-by-side versions, per-source times, escaping, four viewports');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
