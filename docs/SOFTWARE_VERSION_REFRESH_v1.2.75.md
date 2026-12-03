# v1.2.75 보안 권고 버전 확인 및 재수집

작성일: 2026-12-04. 중앙 서버 v1.2.74에서 갱신하는 절차다. Agent 파일/수집 주기는 변경하지 않으며 기존 1.2.73 Agent를 유지한다. 운영 서버에 원격 적용한 상태가 아니다.

## 확인 결과와 수정 범위

- 사용자 재전송 결과는 MBCoTalent의 RPM 조회 결과다. `openssl`, `openssl-libs`에 `3.5.5-6.el10_2`와 `3.5.9-1.el10_3`이 함께 나온다. 최신 버전만 남기면 실제 RPM에 등록된 구버전을 숨길 수 있으므로 두 버전을 모두 표시한다. 같은 조회 결과를 반복 붙인 것은 추가 설치의 증거로 계산하지 않는다.
- MBCo_Netguard의 실제 최신 RPM/Agent 수집 로그는 별도 확인이 필요하다. 다른 서버의 결과로 업데이트 완료를 판단하지 않는다.
- 중앙 서버는 최초 탐지 버전을 고정하지 않는다. 새 전체 스냅샷의 성공 출처(`complete_sources`)만 이전 목록을 대체한다. 부분 수집/실패는 과거 데이터를 보존한다. 새 RPM 목록에 두 버전이 실제 포함되면 둘 다 현재 목록으로 남는다.
- 기존 보안 권고는 모든 항목에 서버의 가장 최근 보고 수신 시각을 표시했다. 다른 출처만 성공하거나 전체 수집이 실패해도 과거 버전이 최근 정보처럼 보일 수 있었다. v1.2.75는 `software_inventory.last_seen`을 사용하여 **버전·출처별 확인 시각**을 표시한다. 최초 탐지(`first_seen`)나 최근 전송 시각으로 대체하지 않는다.
- 제품·버전을 각각의 행으로 표시하고 서버명/IP는 묶는다. 최신 스냅샷에서 확인되지 않은 값은 `이전 수집 정보`, 같은 제품명의 여러 버전은 `복수 버전 관측`으로 구분한다. 확인 시각이 없는 OS 등록 정보는 `수집 상태 미확인`이다. API 응답은 `Cache-Control: no-store`로 반환한다.
- 표시만 개선한다. RPM 삭제, 버전 강제 덮어쓰기, DB 이력 삭제, 소프트웨어 자동 업데이트는 하지 않는다.

**주의:** RSS는 제품명 기준의 영향 후보다. `3.5.9`가 보인다고 특정 공지에 대한 조치 완료가 자동 확정되는 것은 아니다. 공식 공지의 대상/수정 버전과 배포판 권고를 별도로 확인한다. 패키지 제거 또는 서비스 재시작의 필요 여부도 운영 담당자가 검토한다.

## 세 가지 갱신 주기

| 동작 | 대상 | 기존 기본값 |
|---|---|---|
| 메트릭 전송 | CPU/Memory/Disk 등 | 60초 |
| Agent 소프트웨어 수집 | RPM/레지스트리/프로세스 등 | 6시간 |
| 중앙 서버 RSS 동기화 | 보안공지 | 5분 |

RSS 동기화/브라우저 새로고침은 Agent를 원격으로 재수집시키지 않는다. Agent 재기동 후 첫 메트릭 주기에서 소프트웨어 작업을 시작하며, 결과를 받으면 화면의 활성 주기 조회(30초) 또는 상단 새로고침으로 반영한다. 시작 후 보통 다음 수 분 내 결과가 오지만 장애/접근 제한이 있으면 로그로 확인해야 한다. CPU 전송 성공만으로 소프트웨어 수집 성공을 판단하지 않는다.

## Rocky/Linux 대상 서버에서 즉시 재수집

진행 중인 원격 취약점/정기 점검이 없을 때 **해당 대상 서버의 Agent만** 재시작한다. 중앙 `netguard` 서비스를 재시작하는 것과 다르다.

```bash
hostname
rpm -q openssl openssl-libs openssl-fips-provider
sudo systemctl restart netguard-agent
sudo systemctl status netguard-agent --no-pager -l
sudo journalctl -u netguard-agent --since '5 minutes ago' --no-pager | grep -Ei 'software|inventory|error|failed'
sudo tail -n 100 /opt/netguard-agent/agent.log | grep -Ei 'software|inventory|error|failed'
```

실제 설치 경로/서비스명이 다르면 해당 경로를 사용한다. 마지막 두 명령은 시작 직후 결과가 없으면 수 분 후 다시 조회한다. `Software inventory: status=ok items=... collection=complete` 또는 `collection=partial`을 확인한다. `partial`의 경우 `소프트웨어 검색 > 수집 현황`에서 오류 출처를 확인한다. process 권한 오류만 있고 RPM이 성공했다면 RPM은 갱신될 수 있다. RPM 조회 실패 또는 항목 제한 초과 시 과거 RPM 정보가 보존될 수 있다.

`rpm -q`가 두 버전을 반환하면 두 버전 표시가 예상 동작이다. NetGuard 표시를 없애려고 `rpm --nodeps`, 강제 삭제, DB UPDATE/DELETE로 버전을 조작하지 않는다. 승인된 패키지 정리 후 재수집한다.

## Windows 대상 서버에서 즉시 재수집

관리자 PowerShell, 원격 점검이 실행 중이지 않을 때:

```powershell
& 'C:\NetGuard-Agent\restart_agent.bat'
Get-Content 'C:\NetGuard-Agent\agent.log' -Tail 100 | Select-String 'Software inventory|failed|error'
```

서비스/예약 작업 실행만으로 전송 성공을 단정하지 않고 소프트웨어 수집 완료 로그를 확인한다. Windows 프로그램 버전은 레지스트리/파일 메타데이터 기준이며 Linux RPM 조회와 혼용하지 않는다. 연결키/설정 JSON 원문은 공유하지 않는다.

## 중앙 DB 읽기 전용 비교

Rocky 중앙 서버에서 이름을 실제 장비명으로 바꿔 조회한다. 사용자/장비/토큰은 수정하지 않는다.

```bash
sudo -u postgres psql -d netguard -c "
SELECT d.name, host(d.ip_address) AS ip, i.name AS software, i.version,
       i.source, i.present, i.first_seen, i.last_seen,
       s.collected_at AS latest_snapshot, s.received_at, s.status
FROM devices d
JOIN software_inventory i ON i.device_id=d.id
LEFT JOIN software_inventory_status s ON s.device_id=d.id
WHERE d.name='MBCo_Netguard' AND lower(i.name) LIKE '%openssl%'
ORDER BY i.name, i.present DESC, i.last_seen DESC, i.version;"
```

판독: `present=true`만 영향 후보 대상으로 표시한다. `last_seen < latest_snapshot`이면 해당 항목은 최근 스냅샷에서 관측되지 않아 보존된 값이다. `present=false`는 과거 이력이며 화면에 나타나지 않는다. 서버 시간이 크게 어긋나면 오래된 스냅샷으로 무시될 수 있으므로 양쪽 시간 동기화도 확인한다.

## 중앙 서버 설치/업데이트

이 변경에는 DB 스키마 변경·신규 Python 의존성·Agent 재설치가 없다. v1.2.74 이전 서버는 이전 마이그레이션 영향도 함께 확인하고 DB/config/점검 원본을 백업한다. 패키지에 운영 설정·키·DB·로그는 포함하지 않는다.

### Rocky Linux

ZIP을 별도 경로 `/tmp/NetGuard-v1.2.75`에 풀고 승인된 DB/설정 백업을 완료한 뒤 적용한다. 아래 기존 백업 이름이 있으면 중단하고 다른 이름을 사용한다.

```bash
set -e
sudo test ! -e /opt/netguard/backend.before-v1275
sudo test ! -e /opt/netguard/frontend.before-v1275
test -f /tmp/NetGuard-v1.2.75/backend/api/advisory_routes.py
sudo systemctl stop netguard
sudo cp -a /opt/netguard/backend /opt/netguard/backend.before-v1275
sudo cp -a /opt/netguard/frontend /opt/netguard/frontend.before-v1275
sudo cp -a /tmp/NetGuard-v1.2.75/backend/. /opt/netguard/backend/
sudo cp -a /tmp/NetGuard-v1.2.75/frontend/. /opt/netguard/frontend/
sudo systemctl start netguard
sudo systemctl status netguard --no-pager -l
```

`config`, `data`, `logs`, `venv`와 서비스 자동 시작 설정은 유지한다. 브라우저 Ctrl+F5 후 새 `버전 확인 시각 / 출처` 열을 확인한다. 장애 시 서비스 중지 후 백업 소스의 내용으로 복원하고 시작한다. DB를 초기화하지 않는다.

### Windows 중앙 서버

승인된 DB/설정 백업 후 관리자 PowerShell에서 실행한다. 실제 서비스명/설치 경로가 다르면 수정한다.

```powershell
$ErrorActionPreference='Stop'
$Install='C:\NetGuard'
$Source='C:\Temp\NetGuard-v1.2.75'
if(Test-Path "$Install\backend.before-v1275"){throw 'Use a new backup name.'}
if(Test-Path "$Install\frontend.before-v1275"){throw 'Use a new backup name.'}
Get-Item "$Source\backend\api\advisory_routes.py" | Out-Null
Stop-Service NetGuard
Copy-Item -LiteralPath "$Install\backend" -Destination "$Install\backend.before-v1275" -Recurse
Copy-Item -LiteralPath "$Install\frontend" -Destination "$Install\frontend.before-v1275" -Recurse
Copy-Item -Path "$Source\backend\*" -Destination "$Install\backend" -Recurse -Force
Copy-Item -Path "$Source\frontend\*" -Destination "$Install\frontend" -Recurse -Force
Start-Service NetGuard
Get-Service NetGuard
```

Ctrl+F5 후 동일하게 확인한다. 실패 시 서비스를 중지하고 두 소스 백업을 복원한다. 중앙 서버 업데이트만으로 대상 Agent의 6시간 수집 주기가 변경되지는 않는다.

## 검증 범위

격리된 로컬 PostgreSQL에서 구버전 단독→신버전 단독, 실제 두 버전 포함, 동일 항목 중복 제거, 부분/실패 수집, 동일 버전의 출처별 시각, 최초 탐지/최종 확인 시각을 검증했다. 전체 테스트 169개 중 158개 통과, Linux 컨테이너 전용 11개 제외다. Playwright로 버전 표시 갱신, 시간/상태 표시, HTML 이스케이프, 1440/768/390/320px 레이아웃과 기존 RSS/점검/다운로드/권한 흐름을 확인했다. 운영 장비에 접속하거나 RPM을 변경하지 않았으며 Rocky 서비스 재기동/실제 수집은 사용자 환경에서 확인해야 한다.
