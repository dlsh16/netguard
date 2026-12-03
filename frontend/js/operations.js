/* RSS advisories, outbound agent checks and asset exports. No remote assets. */
(() => {
  const $ = id => document.getElementById(id);
  const esc = value => escapeHtml(String(value ?? ''));
  const date = value => value ? new Date(value).toLocaleString('ko-KR') : '--';
  const intervalLabel = seconds => seconds%60 ? `${seconds}초` : `${seconds/60}분`;
  const statusNames = {queued:'대기',running:'실행 중',completed:'완료',failed:'실패',expired:'대기 만료',unknown:'결과 미확인',cancelled:'취소'};
  let advisoryPage=1, jobPage=1, lastAdvisory=0, lastChecks=0, busyChecks=false, advisoryRequest=0;
  let settingsReady=false, settingsDirty=false, settingsSaving=false, settingsLocked=false;
  const icons=()=>window.lucide?.createIcons();
  const htmlBusy=new Set();
  function updateDownloadButtons() {
    document.querySelectorAll('[data-html]').forEach(button=>{
      const busy=htmlBusy.has(button.dataset.html);
      button.disabled=busy;
      if(busy)button.setAttribute('aria-busy','true');else button.removeAttribute('aria-busy');
    });
  }
  async function downloadHtml(button) {
    const id=button.dataset.html;
    if(htmlBusy.has(id))return;
    htmlBusy.add(id);updateDownloadButtons();
    const status=$('ops-html-status');status.textContent='HTML을 다운로드하고 있습니다.';
    error('ops-check-error');
    try {
      const response=await fetch(`/api/security/checks/runs/${encodeURIComponent(id)}/html`,{headers:{Authorization:'Bearer '+localStorage.getItem('ng_token')}});
      if(!response.ok){const problem=await response.json().catch(()=>({}));throw new Error(problem.detail||`HTML 다운로드 실패 (${response.status})`);}
      const url=URL.createObjectURL(await response.blob());
      const a=document.createElement('a');a.href=url;a.download=`NetGuard-점검결과-${id}.html`;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
      status.textContent='HTML 다운로드를 시작했습니다.';
    }catch(e){status.textContent=e.message;error('ops-check-error',e.message);}
    finally{htmlBusy.delete(id);updateDownloadButtons();}
  }
  document.querySelectorAll('[data-page]').forEach(link=>link.addEventListener('click',()=>$('sidebar').classList.remove('mobile-open')));
  function error(id, value='') { $(id).textContent=value; $(id).hidden=!value; }
  function updateSettingsControls() {
    const disabled=!settingsReady||settingsLocked||settingsSaving;
    $('ops-auto-enabled').disabled=disabled;
    $('ops-auto-interval').disabled=disabled;
    $('ops-settings-save').disabled=disabled||!settingsDirty;
    $('ops-advisory-settings').setAttribute('aria-busy',String(settingsSaving));
  }
  function renderSettings(data, saved=false) {
    settingsLocked=!!data.settings_locked;
    if(!settingsDirty&&(!settingsSaving||saved)){
      $('ops-auto-enabled').checked=!!data.automatic;
      const interval=String(data.interval_seconds);
      // Explicit environment intervals may differ from the editable presets.
      $('ops-auto-interval').querySelector('[data-custom-interval]')?.remove();
      if(!Array.from($('ops-auto-interval').options).some(option=>option.value===interval)){
        const option=new Option(`${intervalLabel(data.interval_seconds)} (현재)`,interval);
        option.dataset.customInterval='';$('ops-auto-interval').add(option);
      }
      $('ops-auto-interval').value=interval;
      settingsReady=true;
    }
    if(settingsLocked)$('ops-settings-status').textContent='환경변수 고정';
    else if($('ops-settings-status').textContent==='환경변수 고정')$('ops-settings-status').textContent='';
    updateSettingsControls();
  }
  function advisoryMatches(matches) {
    const sources={rpm:'RPM',dpkg:'DPKG',registry:'레지스트리',process:'프로세스',tomcat:'Tomcat',configured:'수동 등록',os:'OS 등록 정보'};
    return matches.map(m=>{
      const software=m.software?.length?m.software:[{name:m.software_name,version:m.software_version,reason:m.reason,observations:[]}];
      return software.map((s,index)=>{
        const observations=s.observations||[];
        const seen=observations.map(o=>`<div class="ops-observation"><span>${esc(sources[o.source]||o.source)}</span> <time>${date(o.observed_at)}</time>${o.freshness==='retained'?'<span class="ops-inventory-warning" title="최신 Agent 보고에서 확인되지 않아 이전 값을 보존했습니다.">이전 수집 정보</span>':o.freshness==='unknown'?'<span class="ops-inventory-muted">수집 상태 미확인</span>':''}</div>`).join('');
        return `<tr ${index===0?'data-asset-group':''}>${index===0?`<td rowspan="${software.length}">${esc(m.server_name)}</td><td rowspan="${software.length}">${esc(m.ip_address)}</td>`:''}<td>${esc(s.name)}</td><td>${esc(s.version||'미확인')}${s.multiple_versions?'<span class="ops-inventory-warning" title="같은 제품명의 복수 버전이 목록에 있습니다. 실제 설치와 수집 시각을 확인하세요.">복수 버전 관측</span>':''}</td><td>${esc(s.reason||m.reason)}</td><td>${seen||'<span class="ops-inventory-muted">수집 상태 미확인</span>'}</td></tr>`;
      }).join('');
    }).join('');
  }
  async function advisories(force=false) {
    if (!force && Date.now()-lastAdvisory<15000) return;
    const request=++advisoryRequest;
    document.querySelectorAll('[data-ops-admin]').forEach(el=>el.hidden=!isAdminUser());
    try {
      const data=await api(`/security/advisories?q=${encodeURIComponent($('ops-advisory-query').value)}&page=${advisoryPage}`);
      if(request!==advisoryRequest)return;
      lastAdvisory=Date.now(); error('ops-advisory-error',data.sync?.error || '');
      renderSettings(data);
      $('ops-sync-status').textContent=`마지막 수신: ${date(data.sync?.succeeded_at)} · ${data.automatic ? `자동 ${intervalLabel(data.interval_seconds)}` : '수동 / 파일 반입'}`;
      $('ops-advisory-list').innerHTML=data.items.map(item=>`<article class="ops-advisory"><time>${date(item.published_at)}</time><h2><a href="${esc(item.url)}" target="_blank" rel="noopener noreferrer">${esc(item.title)}</a></h2><p>${esc(item.summary || '본문은 공식 공지에서 확인하세요.')}</p><details ${item.match_count?'open':''}><summary>영향 후보 ${item.match_count}건 · 제품·버전 확인 필요</summary>${item.match_count?`<div class="ops-table-scroll" tabindex="0" role="region" aria-label="영향 후보 소프트웨어"><table class="data-table ops-inventory-table"><thead><tr><th>서버명</th><th>IP</th><th>소프트웨어 / OS</th><th>버전</th><th>판단 근거</th><th>버전 확인 시각 / 출처</th></tr></thead><tbody>${advisoryMatches(item.matches)}</tbody></table></div>${item.match_count>200?'<p>상위 200건 표시</p>':''}`:'<p>수집된 자산 정보에서 일치 후보가 없습니다. 미수집 소프트웨어는 판정 대상에서 제외됩니다.</p>'}</details></article>`).join('') || '<p class="ops-note">수신된 보안공지가 없습니다.</p>';
      $('ops-advisory-page').textContent=`${advisoryPage} / ${Math.max(1,Math.ceil(data.total/20))} · ${data.total}건`;
      $('ops-advisory-prev').disabled=advisoryPage<=1; $('ops-advisory-next').disabled=advisoryPage*20>=data.total;
    }catch(e){error('ops-advisory-error',e.message);}
  }
  async function security(force=false){await advisories(force);}
  async function jobs(){
    const params=new URLSearchParams({page:jobPage});
    if($('ops-check-device').value)params.set('device_id',$('ops-check-device').value);
    const from=$('ops-check-from').value,to=$('ops-check-to').value;
    if(from)params.set('since',new Date(from+'T00:00:00').toISOString());
    if(to){const end=new Date(to+'T00:00:00');end.setDate(end.getDate()+1);params.set('until',end.toISOString());}
    const data=await api('/security/checks/jobs?'+params);
    $('ops-check-jobs').innerHTML=data.items.map(j=>`<tr><td>${esc(j.name)}<br>${esc(j.ip_address)}</td><td>${j.run_type==='security'?'취약점 점검':'정기 점검'}</td><td>${date(j.requested_at)}</td><td>${date(j.started_at)}</td><td>${date(j.completed_at)}</td><td>${esc(statusNames[j.status]||j.status)} <div class="ops-result-actions">${j.run_id?`<button class="btn-sm" data-run="${j.run_id}" title="점검 상세 결과"><i data-lucide="list-checks"></i>결과</button><button class="btn-sm" data-html="${j.run_id}" title="점검 결과 HTML 다운로드"><i data-lucide="download"></i>HTML</button>`:''}${j.status==='queued'&&isAdminUser()?`<button class="btn-sm" data-cancel="${j.id}">취소</button>`:''}</div><div>${esc(j.detail)}</div></td></tr>`).join('') || '<tr><td colspan="6">조회 기간에 실행 이력이 없습니다.</td></tr>';
    $('ops-job-page').textContent=`${jobPage} 페이지`;$('ops-job-prev').disabled=jobPage===1;$('ops-job-next').disabled=!data.has_more;
    updateDownloadButtons();icons();
  }
  async function checks(force=false){
    if(busyChecks||(!force&&Date.now()-lastChecks<15000))return;
    busyChecks=true;
    try{
      const rows=await api('/security/checks/agents');
      const selected=$('ops-check-device').value;
      $('ops-check-device').innerHTML='<option value="">전체 서버</option>'+rows.map(d=>`<option value="${d.id}">${esc(d.name)}</option>`).join('');
      $('ops-check-device').value=selected;
      $('ops-check-servers').innerHTML=rows.map(d=>{
        const online=d.last_seen&&Date.now()-new Date(d.last_seen).getTime()<300000;
        const active=['queued','running'].includes(d.status);
        const invalid=d.address_valid===false;
        const blocked=invalid||!online||active;
        const reason=invalid?'관리 IP 교정 필요':active?'기존 점검 진행 중':!online?'Agent 연결 필요':'';
        return `<tr><td>${esc(d.name)}</td><td>${esc(d.ip_address)}${invalid?'<strong class="ops-ip-warning">관리 IP 확인 필요</strong>':''}</td><td>${d.snmp_version!=='agent'?'Agent 미설치':online?'연결됨':d.enrolled?'연결 대기':'연결키 미등록'}<br>${date(d.last_seen)}</td><td>${esc(statusNames[d.status]||'--')}</td><td><div class="ops-actions">${isAdminUser()&&d.snmp_version==='agent'?`<button class="btn-sm" data-check="security" data-device="${d.id}" ${blocked?'disabled':''} title="${reason||'취약점 점검 실행'}"><i data-lucide="shield-check"></i>취약점 점검</button><button class="btn-sm" data-check="maintenance" data-device="${d.id}" ${blocked?'disabled':''} title="${reason||'정기 점검 실행'}"><i data-lucide="clipboard-check"></i>정기 점검</button><button class="btn-sm" data-enroll="${d.id}" ${active?'disabled':''} title="서버별 연결키 발급"><i data-lucide="key-round"></i>연결키</button>`:'--'}</div></td></tr>`;
      }).join('')||'<tr><td colspan="5">등록 서버가 없습니다.</td></tr>';
      await jobs();lastChecks=Date.now();error('ops-check-error');icons();
    }catch(e){error('ops-check-error',e.message);}finally{busyChecks=false;}
  }
  $('ops-advisory-settings').onchange=()=>{settingsDirty=true;$('ops-settings-status').textContent='저장 전';updateSettingsControls();};
  $('ops-advisory-settings').onsubmit=async e=>{
    e.preventDefault();
    if(!isAdminUser()||!settingsReady||settingsLocked||settingsSaving||!settingsDirty)return;
    settingsSaving=true;advisoryRequest++;updateSettingsControls();
    $('ops-settings-status').textContent='저장 중';
    try{
      const data=await api('/security/advisories/settings','POST',{enabled:$('ops-auto-enabled').checked,interval_seconds:Number($('ops-auto-interval').value)});
      advisoryRequest++;settingsDirty=false;
      renderSettings({...data,settings_locked:data.settings_locked??settingsLocked},true);
      $('ops-settings-status').textContent=settingsLocked?'환경변수 고정':'저장됨';
      await advisories(true);
    }catch(err){error('ops-advisory-error',err.message);$('ops-settings-status').textContent='저장 실패';}
    finally{settingsSaving=false;updateSettingsControls();}
  };
  $('ops-advisory-form').onsubmit=e=>{e.preventDefault();advisoryPage=1;advisories(true);};
  $('ops-advisory-prev').onclick=()=>{advisoryPage--;advisories(true);};$('ops-advisory-next').onclick=()=>{advisoryPage++;advisories(true);};
  $('ops-sync').onclick=async e=>{e.currentTarget.disabled=true;try{await api('/security/advisories/sync','POST');await advisories(true);}catch(err){error('ops-advisory-error',err.message);}finally{$('ops-sync').disabled=false;}};
  $('ops-rss-file').onchange=async e=>{
    const file=e.target.files[0];if(!file)return;
    try{if(file.size>5242880)throw new Error('RSS 파일은 5 MiB 이하여야 합니다.');const body=new FormData();body.append('file',file);const r=await fetch('/api/security/advisories/import',{method:'POST',headers:{Authorization:'Bearer '+localStorage.getItem('ng_token')},body});if(!r.ok)throw new Error((await r.json()).detail||'반입 실패');advisoryPage=1;await advisories(true);}catch(err){error('ops-advisory-error',err.message);}finally{e.target.value='';}
  };
  $('ops-check-refresh').onclick=()=>checks(true);
  $('ops-check-filter').onsubmit=e=>{e.preventDefault();jobPage=1;jobs().catch(e=>error('ops-check-error',e.message));};
  $('ops-job-prev').onclick=()=>{jobPage--;jobs().catch(e=>error('ops-check-error',e.message));};$('ops-job-next').onclick=()=>{jobPage++;jobs().catch(e=>error('ops-check-error',e.message));};
  $('ops-token-close').onclick=()=>{$('ops-token-value').textContent='';$('ops-token-dialog').close();};
  $('ops-token-dialog').addEventListener('close',()=>{$('ops-token-value').textContent='';});
  $('page-security-checks').addEventListener('click',async e=>{
    const button=e.target.closest('button');if(!button)return;
    try{
      if(button.dataset.html){await downloadHtml(button);return;}
      if(button.dataset.run){await showCheckRunResults(Number(button.dataset.run),'원격 점검');updateDownloadButtons();$('check-detail-title').scrollIntoView({block:'start',behavior:'smooth'});return;}
      if(button.dataset.check){if(!confirm('이 서버에서 '+(button.dataset.check==='security'?'취약점 점검':'정기 점검')+'을 실행하시겠습니까? 점검 중 CPU/디스크 부하가 발생할 수 있습니다.'))return;button.disabled=true;await api(`/security/checks/agents/${button.dataset.device}/jobs`,'POST',{run_type:button.dataset.check});await checks(true);}
      if(button.dataset.enroll){if(!confirm('새 연결키를 발급하면 기존 연결키는 폐기됩니다. 계속하시겠습니까?'))return;button.disabled=true;const cfg=await api(`/security/checks/agents/${button.dataset.enroll}/enroll`,'POST');$('ops-token-value').textContent=JSON.stringify(cfg,null,2);$('ops-token-dialog').showModal();await checks(true);}
      if(button.dataset.cancel){button.disabled=true;await api(`/security/checks/jobs/${button.dataset.cancel}/cancel`,'POST');await checks(true);}
    }catch(err){button.disabled=false;error('ops-check-error',err.message);}
  });
  $('ops-export-assets').onclick=async e=>{const btn=e.currentTarget;btn.disabled=true;try{const r=await fetch('/api/assets/export.xlsx',{headers:{Authorization:'Bearer '+localStorage.getItem('ng_token')}});if(!r.ok)throw new Error('엑셀 다운로드 실패: '+r.status);const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download='NetGuard-정보자산목록.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(err){showToast(err.message);}finally{btn.disabled=false;}};
  setInterval(()=>{if(document.hidden)return;if($('page-security-checks').classList.contains('active'))checks(true);if($('page-security').classList.contains('active'))advisories(true);},30000);
  async function deletedAgents(){
    $('ops-deleted-agents').hidden=!isAdminUser();
    if(!isAdminUser())return;
    try{
      const rows=await api('/devices/deleted-agents');
      $('ops-deleted-agent-rows').innerHTML=rows.map(d=>`<tr><td>${esc(d.name)}</td><td>${esc(d.ip_address)}</td><td><button class="btn-sm" data-restore-agent="${d.id}"><i data-lucide="rotate-ccw"></i>재등록 허용</button></td></tr>`).join('')||'<tr><td colspan="3">삭제된 Agent 없음</td></tr>';
      icons();
    }catch(e){$('ops-deleted-agent-rows').textContent=e.message;}
  }
  $('ops-deleted-agents').onclick=async e=>{
    const button=e.target.closest('[data-restore-agent]');if(!button)return;
    if(!confirm('이 Agent의 재등록을 다시 허용하시겠습니까?'))return;
    button.disabled=true;
    try{await api(`/devices/${button.dataset.restoreAgent}/restore-agent`,'POST');await loadAll();await renderDevices();}
    catch(err){showToast(err.message);button.disabled=false;}
  };
  window.NetGuardOperations={security,checks,deletedAgents};icons();
})();
