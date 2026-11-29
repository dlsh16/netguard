// Synthetic, loopback-only UI inspection. Never starts a remote check or sends mail.
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const base = process.argv[2] || 'http://127.0.0.1:8774';
if (!['127.0.0.1','localhost'].includes(new URL(base).hostname)) throw new Error('Loopback preview only');
const out = path.resolve('data/ui-audit-1.2.74');
fs.mkdirSync(out,{recursive:true});
const screens = ['dashboard','servers','switches','environment','security','processes','security-checks','events','thresholds','alerts','devices','users','changelog'];
(async()=>{
  const browser = await chromium.launch({channel:'chrome',headless:true});
  const evidence = [], errors = [];
  try {
    for(const viewport of [{width:1440,height:1000},{width:390,height:844}]) {
      const page=await browser.newPage({viewport,acceptDownloads:true});
      page.on('pageerror',e=>errors.push(e.message));
      await page.route('**/api/**',async route=>{
        const u=new URL(route.request().url());let data;
        if(u.pathname==='/api/software')data={items:[{device_id:1,server_name:'서버 A',ip_address:'192.0.2.1',software_name:'PHP',software_version:'8.2.1',installations:[],last_seen:new Date().toISOString()}],page:1,pages:1,total:1,servers:1,products:1};
        if(u.pathname==='/api/software/coverage')data={reported:2,total:3,attention:1,items:[]};
        if(u.pathname==='/api/users')data=[{id:1,username:'preview-admin',full_name:'미리보기 관리자',role:'admin',email:'preview@example.invalid',is_active:true}];
        if(u.pathname==='/api/changelog')data=[{id:1,version:'1.2.74',title:'로컬 미리보기',changes:'RSS / 점검 HTML',date:'2026-11-30'}];
        if(u.pathname==='/api/alert-config')data={smtp_host:'smtp.example.invalid',smtp_port:25,smtp_from:'preview@example.invalid',alert_emails:[],smtp_starttls:false,alert_notify_critical:true};
        if(/^\/api\/metrics\/\d+$/.test(u.pathname))data=Array.from({length:24},(_,i)=>({time:new Date(Date.now()-(23-i)*900000).toISOString(),avg:20+i%8*3}));
        if(data!==undefined)return route.fulfill({json:data});
        return route.continue();
      });
      await page.goto(base+'/?view=dashboard');
      await page.waitForFunction(()=>state.devices.length>0);
      await page.evaluate(()=>{
        for(const d of state.devices)indexLiveResult({device_id:d.id,device:d.name,ip:d.ip_address,type:d.type,status:'online',metrics:{cpu_pct:28,mem_pct:43,disk_pct:51,net_in_mb:22,net_out_mb:18,interfaces:Array.from({length:28},(_,i)=>({index:i+1,name:'GigabitEthernet1/0/'+(i+1),alias:i===25?'서버 연결':'',status:i%5?'up':'down',speed_mbps:1000,in_octets:(i+2)*1048576,out_octets:(i+1)*1048576}))}});
        state.devices.push({id:80,name:'환경 센서 샘플',type:'env',ip_address:'192.0.2.80'},{id:81,name:'UPS 샘플',type:'ups',ip_address:'192.0.2.81'});
        indexLiveResult({device_id:80,device:'환경 센서 샘플',type:'env',status:'online',metrics:{temp_c:25.6,humidity_pct:45}});
        indexLiveResult({device_id:81,device:'UPS 샘플',type:'ups',status:'online',metrics:{battery_pct:97,input_voltage:220}});
      });
      for(const screen of screens){
        await page.evaluate(s=>navigateTo(s),screen);
        await page.waitForTimeout(450);
        if(screen==='security-checks'){
          await page.waitForSelector('#ops-check-jobs [data-html]');
          const invalid=page.locator('#ops-check-servers tr').filter({hasText:'169.254.200.184'});
          assert.match(await invalid.innerText(),/관리 IP 확인 필요/);
          assert.equal(await invalid.locator('[data-check]').first().isDisabled(),true);
          if(viewport.width===1440){
            const downloadEvent=page.waitForEvent('download');
            await page.locator('#ops-check-jobs [data-html]').first().click();
            const download=await downloadEvent;await download.saveAs(path.join(out,'download-check.html'));
            assert.ok(fs.readFileSync(path.join(out,'download-check.html'),'utf8').startsWith('<!DOCTYPE html>'));
            await page.locator('#ops-check-jobs [data-run]').first().click();
            await page.waitForSelector('#ops-check-html:not([hidden])');
            await page.route('**/api/security/checks/runs/*/html',r=>r.fulfill({status:429,json:{detail:'다른 보고서를 생성 중입니다. 잠시 후 다시 시도하세요.'}}));
            await page.locator('#ops-check-html').click();
            await page.waitForFunction(()=>document.getElementById('ops-html-status').textContent.includes('다른 보고서'));
            assert.equal(await page.locator('#ops-check-html').isDisabled(),false);
            await page.unroute('**/api/security/checks/runs/*/html');
            await page.evaluate(()=>{document.getElementById('ops-check-error').hidden=true;document.getElementById('ops-html-status').textContent='';document.querySelector('.page-container').scrollTop=0;});
          }
        }
        evidence.push(await page.evaluate(({screen,width})=>{
          const el=document.querySelector('.page.active');
          const rect=el.getBoundingClientRect();
          const nav=[...document.querySelectorAll('.nav-item')].filter(x=>x.getClientRects().length).map(x=>({text:x.innerText,tabIndex:x.tabIndex,role:x.getAttribute('role')}));
          const small=[...el.querySelectorAll('button,input,select')].filter(x=>x.getClientRects().length&&!x.disabled).map(x=>({name:x.getAttribute('aria-label')||x.title||x.textContent.trim(),width:x.getBoundingClientRect().width,height:x.getBoundingClientRect().height})).filter(x=>x.width<24||x.height<24);
          return {screen,width,pageWidth:rect.width,scrollWidth:el.scrollWidth,clientWidth:el.clientWidth,nav,small};
        },{screen,width:viewport.width}));
        await page.screenshot({path:path.join(out,`${viewport.width}-${screen}.png`)});
      }
      await page.close();
    }
    const op=await browser.newPage({viewport:{width:1440,height:1000}});
    await op.goto(base+'/?role=operator');
    await op.evaluate(()=>navigateTo('security-checks'));
    await op.waitForSelector('#ops-check-jobs [data-html]');
    assert.equal(await op.locator('#ops-check-servers [data-check]').count(),0);
    assert.equal(await op.locator('[data-page="devices"]').isVisible(),false);
    const opDownload=op.waitForEvent('download');
    await op.locator('[data-html]').first().click();await opDownload;
    await op.close();
    const report=await browser.newPage({viewport:{width:1440,height:1000}});
    const external=[];
    report.on('pageerror',e=>errors.push(e.message));
    await report.route('**/*',route=>{
      if(!route.request().url().startsWith('file:')){external.push(route.request().url());return route.abort();}
      return route.continue();
    });
    const reportFile=process.argv[3]||'E:/SNMP/output/html/NetGuard-maintenance-v1.2.74.html';
    await report.goto(pathToFileURL(path.resolve(reportFile)).href);
    assert.equal(await report.locator('#mainTable tbody tr').count(),55);
    await report.screenshot({path:path.join(out,'report-desktop.png')});
    await report.locator('#status-filter').selectOption('normal');
    await report.waitForFunction(()=>document.getElementById('result-count').textContent==='23 / 55건');
    assert.equal(await report.locator('#mainTable tbody tr:visible').count(),23);
    await report.emulateMedia({media:'print'});
    assert.equal(await report.locator('#mainTable tbody tr:visible').count(),55);
    await report.emulateMedia({media:'screen'});
    await report.locator('#status-filter').selectOption('critical');
    assert.equal(await report.locator('#mainTable tbody tr:visible').count(),7);
    await report.locator('#report-search').fill('no-such-item');
    await report.locator('#no-results').waitFor();
    await report.locator('button[type=reset]').click();
    await report.waitForFunction(()=>document.getElementById('result-count').textContent==='55 / 55건');
    await report.locator('#detail-title').evaluate(el=>el.scrollIntoView({block:'start'}));
    await report.screenshot({path:path.join(out,'report-details.png')});
    await report.setViewportSize({width:390,height:844});
    await report.evaluate(()=>scrollTo(0,0));
    assert.equal(await report.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    await report.screenshot({path:path.join(out,'report-mobile.png')});
    assert.deepEqual(external,[]);
    await report.close();
    const login=await browser.newPage({viewport:{width:390,height:844}});
    await login.route('**/login',r=>r.fulfill({contentType:'text/html; charset=utf-8',body:fs.readFileSync(path.resolve('frontend/login.html'))}));
    await login.goto(base+'/login');
    await login.screenshot({path:path.join(out,'390-login.png')});
    await login.close();
    fs.writeFileSync(path.join(out,'evidence.json'),JSON.stringify({evidence,errors},null,2));
    console.log(JSON.stringify({screenshots:evidence.length,errors,output:out,overflow:evidence.filter(x=>x.scrollWidth>x.clientWidth+2).map(x=>({screen:x.screen,width:x.width,scrollWidth:x.scrollWidth}))},null,2));
    assert.deepEqual(errors,[]);
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
