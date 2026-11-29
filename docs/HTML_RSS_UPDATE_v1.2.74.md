# v1.2.74 설치 및 운영: HTML 점검 보고서 / RSS 보안 업데이트 권고

작성일: 2026-11-30. 중앙 NetGuard 서버만 업데이트한다. Windows/Linux Agent는 기존 1.2.73을 유지하며 재설치·연결키 재발급이 필요 없다. 고객 운영 서버에 원격 배포한 상태가 아니다.

## 변경 사항

1. `점검` 실행 이력과 상세 결과에서 HTML 파일을 다운로드한다. 이전 PDF 다운로드는 종료한다.
2. `취약점 (CVE/CWE)` 메뉴를 `보안 업데이트 권고`로 변경하고 로컬 NVD 탭과 런타임 검색을 제거한다. 기존 NVD JSON·캐시·완료 이력은 삭제하지 않는다.
3. `서버 점검` 메뉴명을 `점검`으로 변경한다. 실제 작업 종류인 취약점 점검/정기 점검은 유지한다.
4. 상단 CVE 요약 카드와 관련 메뉴 숫자를 제거한다. 서버·스위치·온습도·UPS 4개 요약을 화면 폭에 맞춰 재배치한다.
5. RSS 기본값은 자동 동기화 켜짐, 300초(5분)다. 기존 YAML의 false 또는 기존 주기는 보존한다. 화면에서 관리자만 자동 동기화·주기를 저장할 수 있고 재기동 없이 반영한다.

장비/사용자/Agent ID/토큰/기존 점검 결과를 초기화하지 않는다. 다만 v1.2.69 미적용 서버에는 이전 버전의 수동 업로드 보고서 정리 작업이 처음 실행될 수 있으므로 DB와 보고서 저장소를 먼저 백업한다. 소스 ZIP은 운영 config.yaml, DB, 로그, 고객 HTML 원본을 포함하지 않는다.

## 보고서 형식

첨부 HTML 구성에 맞춰 서버 정보, 정상 비율, 결과 집계, 분류별 현황, 조치 필요 항목, 전체 상세 표를 제공한다. 상세 표의 결과 선택/검색/초기화 및 인쇄가 가능하다. 인쇄는 검색 필터와 관계없이 전체 결과를 출력한다.

- 외부 JS/CSS/CDN/폰트/변환 서비스 없이 동작하는 UTF-8 단일 HTML이다. 인터넷이 없는 PC에서도 파일을 열 수 있다. ReportLab/Pillow 등 PDF용 의존성의 신규 설치는 필요 없다. 이미 설치된 패키지는 임의로 일괄 제거하지 않는다.
- Agent 원본 HTML을 그대로 재실행하지 않는다. 저장된 결과를 파싱하여 보고서 템플릿으로 재생성하고 데이터의 HTML을 이스케이프한다. 자체 검색 스크립트만 CSP 해시로 허용하며 외부 통신은 차단한다.
- 원본 파일이 있으면 원본 항목명/결과를 사용하고, 없으면 DB 결과로 생성한다. 이력에 서버 정보 스냅샷이 없는 경우 현재 등록 서버 정보 사용 사실을 표시한다.
- `주의`, `경고/취약`, `확인필요`, `해당없음`을 구분한다. 전체 합계는 실제 항목 행을 기준으로 계산하며, 원본의 요약 숫자에 오류가 있어도 그대로 복제하지 않는다.
- 최대 1,000개 항목 / 원본 4 MiB. 초과는 422 오류로 알리고 조용히 일부 행을 누락하지 않는다. 동시 생성은 한 번에 하나이며 429일 때 잠시 후 재시도한다.
- 관리자와 운영자는 다운로드할 수 있다. 점검 실행/연결키 변경의 관리자 권한은 확대하지 않았다.

## RSS 실제 동작과 네트워크

[KISA 공식 RSS 안내](https://www.boho.or.kr/kr/subPage.do?menuNo=205121)의 보안공지 주소를 사용한다.

```text
https://www.boho.or.kr/kr/rss.do?bbsId=B0000133
```

개발 PC 확인 시 HTTP 200, 최근 10건, 상세 description 없음이었다. 공급자가 제공하는 피드 범위는 바뀔 수 있다. 최초 동기화가 과거 전체 공지나 C-TAS 인증 콘텐츠를 가져오는 것은 아니다. 이후 같은 공지를 중복 생성하지 않고 누적 갱신한다. RSS 제목/본문에 나타난 제품과 설치 소프트웨어/OS를 비교한 `영향 후보`이며, 해당 버전이 실제 취약하다는 확정 판정은 아니다.

`실시간`은 지속적인 주기 폴링이다. 새 공지가 RSS에 반영된 뒤 다음 주기에 수신하며 즉시 푸시/초 단위 보장을 의미하지 않는다. 브라우저 화면은 활성 상태에서 30초마다 수신 현황을 조회한다. 중앙 서버가 수집하며 사용자 브라우저가 RSS 서버에 자산 정보를 보내지 않는다. 서버명/IP/설치 소프트웨어 목록은 외부 RSS 요청에 포함하지 않는다.

- 허용 대상: 중앙 서버에서 `www.boho.or.kr`로 TCP 443, 조직에서 사용하는 DNS 서버 접근.
- IP를 추정해 고정하지 않는다. FQDN 정책이 불가능하면 네트워크 담당자가 실제 DNS와 변경 정책을 확인한다.
- 인증키는 필요 없다. 향후 승인된 C-TAS API는 기존 Provider 경계를 통해 추가하며 이번 버전에서 미확인 API URL을 사용하지 않는다.
- 외부 통신 불가 환경은 자동 동기화를 끄고 승인된 별도 PC에서 받은 RSS XML을 `RSS 파일 반입`으로 갱신한다. 실패 시 기존 공지는 보존하고 마지막 성공 수신과 오류를 표시한다.

### 화면 설정

관리자 로그인 → `보안 업데이트 권고` → 자동 동기화 켜기 → 주기 선택 → 설정 저장. 기본 5분이며 화면에서 15분/30분/1시간도 선택할 수 있다. 기존 다른 주기는 현재 값으로 유지하며 API 허용 범위는 300~86400초다.

저장에 성공해야 실행 중 값도 변경된다. 저장 실패 시 디스크와 실행 중 설정을 보존한다. config 폴더의 서비스 계정 쓰기 권한이 필요하며 Rocky에서는 systemd `ReadWritePaths`에 config 경로도 포함해야 한다. 기존 SMTP/DB/Agent 비밀값을 응답에 출력하거나 덮어쓰지 않는다.

`NETGUARD_ADVISORY_SYNC_ENABLED` 또는 `NETGUARD_ADVISORY_SYNC_INTERVAL` 환경변수가 있으면 화면 설정은 잠긴다. 환경변수를 수정하는 경우에는 서비스 재시작이 필요하다. YAML을 직접 수정하는 경우도 재시작한다.

```yaml
advisory_sync_enabled: true
advisory_sync_interval: 300
advisory_provider: kisa-rss
```

`RSS 동기화`는 수동 1회 수집이며 자동 설정을 변경하지 않는다. 외부 접속이 막힌 환경에서 반복 클릭하지 말고 DNS/방화벽/프록시 정책 또는 XML 반입을 확인한다.

## Rocky Linux 중앙 서버 업데이트

예시 경로: 설치 `/opt/netguard`, 압축 해제 `/tmp/NetGuard-v1.2.74`. 실제 경로가 다르면 변경한다. 설치 스크립트 재실행 대신 아래처럼 소스만 갱신한다. 기존 계정/서비스/DB를 새로 만들지 않는다. 기존 서비스의 enable 설정은 변경하지 않는다.

1. PostgreSQL, config, 보고서 저장소의 승인된 백업을 확보한다. 아래 소스 백업만으로 DB 백업을 대체하지 않는다.
2. 서비스 중지 후 backend/frontend/requirements를 갱신한다. config/data/logs/venv는 복사하지 않는다.

```bash
set -e
sudo test ! -e /opt/netguard/backend.before-v1274
sudo test ! -e /opt/netguard/frontend.before-v1274
sudo test ! -e /opt/netguard/requirements.before-v1274.txt
test ! -e netguard-before-v1274.dump
sudo -u postgres pg_dump -Fc netguard > netguard-before-v1274.dump
sudo systemctl stop netguard
sudo cp -a /opt/netguard/backend /opt/netguard/backend.before-v1274
sudo cp -a /opt/netguard/frontend /opt/netguard/frontend.before-v1274
sudo cp -a /opt/netguard/requirements.txt /opt/netguard/requirements.before-v1274.txt
sudo cp -a /tmp/NetGuard-v1.2.74/backend/. /opt/netguard/backend/
sudo cp -a /tmp/NetGuard-v1.2.74/frontend/. /opt/netguard/frontend/
sudo cp /tmp/NetGuard-v1.2.74/requirements.txt /opt/netguard/requirements.txt
sudo -u netguard test -r /opt/netguard/backend/assets/check_report/report.html
sudo -u netguard test -r /opt/netguard/backend/assets/check_report/report.css
sudo -u netguard test -r /opt/netguard/backend/assets/check_report/report.js
sudo systemctl restart netguard
sudo systemctl status netguard --no-pager
sudo systemctl is-enabled netguard
```

백업 대상 이름이 이미 있으면 새 백업명을 사용한다. 이 버전은 신규 Python 패키지가 없으며 기존 정상 venv를 유지한다. 처음 설치하는 경우 최신 requirements 전체의 승인된 오프라인 wheel이 필요하다. 이전 파일 복사 방식으로 남은 check_pdf.py/fonts는 더 이상 로딩되지 않으므로 이를 지우기 위해 운영 경로를 일괄 삭제하지 않는다.

RSS 설정 저장 권한 확인:

```bash
sudo systemctl show netguard -p ReadWritePaths
sudo -u netguard test -w /opt/netguard/config
sudo -u netguard test -w /opt/netguard/config/config.yaml
sudo journalctl -u netguard -n 200 --no-pager | grep -Ei 'advisories|check_export|RSS|error|failed' | tail -n 30
```

별도로 등록한 NVD 자동 갱신이 있으면 확인 후 중지한다. **유닛이 존재하는 경우에만** 실행한다. NetGuard 본체는 중지하지 않는다.

```bash
systemctl list-unit-files 'netguard-nvd-update*'
sudo systemctl disable --now netguard-nvd-update.timer
sudo systemctl stop netguard-nvd-update.service
```

사용자 정의 cron으로 NVD를 갱신했다면 담당자가 해당 항목만 중지한다. DB/캐시 파일은 롤백용으로 보존한다.

## Windows 중앙 서버 업데이트

관리자 PowerShell. 설치 `C:\NetGuard`, 서비스 `NetGuard`, 반입 `C:\Temp\NetGuard-v1.2.74` 예시다. DB/config/보고서 백업을 먼저 확보하고 기존 백업명을 재사용하지 않는다.

```powershell
$ErrorActionPreference='Stop'
$Install='C:\NetGuard'
$Source='C:\Temp\NetGuard-v1.2.74'
if(Test-Path "$Install\backend.before-v1274"){throw 'Use a new backup name.'}
if(Test-Path "$Install\frontend.before-v1274"){throw 'Use a new backup name.'}
if(Test-Path "$Install\requirements.before-v1274.txt"){throw 'Use a new backup name.'}
Stop-Service NetGuard
Copy-Item -LiteralPath "$Install\backend" -Destination "$Install\backend.before-v1274" -Recurse
Copy-Item -LiteralPath "$Install\frontend" -Destination "$Install\frontend.before-v1274" -Recurse
Copy-Item -LiteralPath "$Install\requirements.txt" -Destination "$Install\requirements.before-v1274.txt"
Copy-Item -Path "$Source\backend\*" -Destination "$Install\backend" -Recurse -Force
Copy-Item -Path "$Source\frontend\*" -Destination "$Install\frontend" -Recurse -Force
Copy-Item -LiteralPath "$Source\requirements.txt" -Destination "$Install\requirements.txt" -Force
Get-Item "$Install\backend\assets\check_report\report.html","$Install\backend\assets\check_report\report.css","$Install\backend\assets\check_report\report.js"
Start-Service NetGuard
Get-Service NetGuard
Get-Content "$Install\logs\netguard.log" -Tail 100
```

서비스 계정이 템플릿을 읽고 config 폴더에 설정을 저장할 수 있어야 한다. 일반 사용자에게 config 전체 쓰기 권한을 부여하지 않는다. NVD 전용 예약 작업을 사용했다면 작업 스케줄러에서 **실행 명령이 update_nvd_cache.py/download_nvd_feeds.py인 해당 작업만** 확인 후 사용 안 함으로 변경한다. `NetGuardAgent` 작업은 중지하지 않는다.

## 적용 후 확인 / 되돌리기

1. 브라우저 Ctrl+F5 후 메뉴가 `보안 업데이트 권고`, `점검`인지 확인한다. 상단 요약은 서버·스위치·온습도·UPS 4개이며 CVE 숫자가 없다.
2. 관리자 RSS 설정을 저장한 뒤 새로고침한다. 설정과 마지막 성공 수신 시각이 유지되는지 확인한다. 자동 설정이 꺼져 있던 서버는 승인된 환경에서 직접 켜야 한다.
3. `점검`의 완료 이력에서 HTML을 다운로드하여 오프라인 브라우저로 연다. 서버명/IP/날짜, 항목 수, 검색/상태 필터, 한글을 확인한다. 기존 결과를 다운로드하기 위해 점검을 다시 실행할 필요는 없다.
4. 운영자는 설정 저장/원격 실행 권한 없이 조회와 HTML 다운로드만 가능한지 확인한다.
5. 이전 NVD/PDF 주소의 410은 의도된 종료 안내다. 화면에서 이 요청이 계속 보이면 오래된 정적 파일/브라우저 캐시를 확인한다.

장애 시 서비스를 중지하고 기존 backend/frontend/requirements 백업으로 복원한다. 이전 PDF 버전으로 되돌릴 때는 해당 버전의 ReportLab 환경이 필요하다. v1.2.74에서 기존 패키지나 캐시를 강제 삭제하지 않으므로 복원 판단에 활용할 수 있다. RSS 설정을 바꿨다면 승인된 이전 설정으로 함께 되돌리고 시작한다.

운영 서버의 실제 RSS 방화벽/서비스 계정과 고객 점검 결과에 대한 적용 확인은 배포 후 수행한다. 개발 테스트는 합성 데이터와 격리 로컬 DB를 사용한다.

## 개발 검증 결과

- 회귀 테스트 165개 중 154개 통과, Linux 컨테이너 전용 11개 제외. Windows/Rocky 운영 서비스 설치·재부팅 검증은 수행하지 않았다.
- RSS 설정 저장/재로딩/실패 시 보존/환경변수 잠금/주기 변경, 네트워크 실패 시 공지·마지막 성공 시각 유지, NVD 런타임 미사용을 검증했다.
- Playwright에서 대시보드 4개 요약과 RSS 화면을 1440/768/390/320px로 확인했다. 실제 HTML 다운로드, 429 오류 표시·버튼 복구, 운영자 조회/다운로드 권한을 확인했다.
- 첨부 HTML을 변환한 55개 항목(정상 23, 주의 8, 경고 7, 확인필요 16, 해당없음 1)을 오프라인 파일로 확인했다. 외부 요청 없이 검색/필터/초기화가 동작하며 인쇄에는 필터와 관계없이 전체 55개가 포함된다.
- 전체 13개 메뉴의 데스크톱/모바일 캡처에서 JavaScript 예외는 없었다. 이번 변경 화면과 별개로 기존 서버·이벤트·장비·사용자 표의 390px 가로 넘침은 남아 있다. 전체 모바일 재설계를 완료한 것으로 보지 않는다.
