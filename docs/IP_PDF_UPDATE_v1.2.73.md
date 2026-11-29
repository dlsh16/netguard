# v1.2.73: Agent 관리 IP 및 점검 PDF

작성일: 2026-11-30. 중앙 서버와 Windows/Linux Agent 소스를 갱신하는 배포다. 운영 서버에 자동 적용한 상태가 아니다. 기존 장비 ID, 사용자, 연결키, Agent ID를 유지하며 신규 DB 초기화/삭제 작업은 없다. v1.2.69 미적용 서버는 그 버전의 수동 업로드 보고서 삭제 마이그레이션이 실행될 수 있으므로 먼저 DB와 보고서를 백업한다.

## 변경 내용

- Windows/Python Agent가 선택한 IPv4를 전송 전에 검사한다. `169.254.*`(APIPA), unspecified, multicast 등 관리 주소로 부적합한 주소이면 등록을 중단한다. 잘못된 NIC를 임의의 다른 IP로 치환하지 않는다.
- 서버의 등록·메트릭·소프트웨어 API도 부적합한 IPv4/IPv6를 HTTP 422로 거절한다. 새 점검 요청은 부적합한 등록 주소이면 409로 거절한다. 서버 점검 목록에는 `관리 IP 확인 필요`를 표시한다.
- 같은 `agent_id`가 올바른 새 IP를 전송하면 기존 장비 ID를 유지한다. 다른 장비가 그 IP를 사용하거나 Agent ID가 없는 기존 이름과 충돌하면 자동 병합하지 않고 409를 반환한다. 삭제 장비의 410 차단도 유지한다.
- Windows `manage_agent_config.ps1 -ShowStatus`는 비밀값 없이 설정/선택 IP와 어댑터를 조회한다. `-ReportIP`는 로컬에 할당되어 바인딩 가능한 IPv4만 저장한다. 백업 후 기존 ID·키·다른 설정을 보존한다.
- 서버 점검 실행 이력의 `PDF` 및 상세 결과의 `PDF 다운로드`를 추가했다. 서버 정보, 시간, 결과 요약, 분류별 집계, 조치 필요 항목, 전체 상세 결과를 A4 가로 문서로 생성한다.
- 한글 글꼴을 서버 패키지에 포함했다. 새 PDF 런타임은 `reportlab==4.4.9`이며 Agent에 설치할 필요는 없다. 브라우저/운영 서버의 인터넷 연결이나 외부 PDF 변환 서비스가 필요 없다.
- 관리 IP의 실주소는 사용자 확인을 거친다. `MBCo_License`는 사용자가 Windows / `10.60.8.199`로 확인했다. 두 MES 서버의 정상 IP/OS는 아직 확인되지 않았으며 임의로 변경하지 않는다.

## Windows Agent: MBCo_License 확인 및 교정

해당 서버의 **관리자 PowerShell**에서 진행한다. 패키지를 압축 해제한 `agent` 폴더에서 아래 명령을 실행한다. 표준 설치 위치는 `C:\NetGuard-Agent`이다. 일반 사용자에게 설정/로그 접근 권한을 열지 않는다.

```powershell
.\manage_agent_config.ps1 -ShowStatus
Get-NetIPAddress -AddressFamily IPv4 | Select-Object IPAddress,InterfaceAlias,AddressState
Get-Content 'C:\NetGuard-Agent\agent.log' -Tail 60 |
    Select-String 'Hostname:|report IP:|Register failed|Send failed|OK  '
```

`ConfiguredHostname`가 `MBCo_License`인지, NIC에 `10.60.8.199`가 실제로 할당되어 있는지 확인한다. `ConfiguredIP`가 공란이면 자동 선택이며 `SelectedIP`가 이번 실행에서 선택할 주소다. 이는 실제 서버 수신을 증명하지 않는다. `RouteError`가 있으면 네트워크/주소부터 확인한다. 토큰 원문, 전체 JSON, 다른 서버의 설정은 공유하지 않는다.

```powershell
# MBCo_License 한 대에서만 실행한다. 다른 서버에 그대로 복사하지 않는다.
.\manage_agent_config.ps1 -ReportIP '10.60.8.199'
.\update_agent.bat
& 'C:\NetGuard-Agent\manage_agent_config.ps1' -ShowStatus
Get-Content 'C:\NetGuard-Agent\agent.log' -Tail 30
```

도구는 설정 변경만으로 서비스를 재시작하지 않는다. 위 `update_agent.bat`가 최신 파일을 적용하고 Agent를 다시 시작한다. 새 로그의 report IP, 등록/전송 성공, 중앙 서버 수신 시간을 함께 확인한다. 기존 잘못된 `report_ip`를 그대로 보존한 채 업데이트하면 검증에서 차단될 수 있으므로 교정 후 업데이트한다. `10.60.8.199`가 NIC에 없다면 OS IP를 임의 추가하거나 스크립트를 우회하지 말고 중단한다.

### 중앙 서버에 실제 수신됐는지 확인

Rocky의 DB 관리자 계정에서 **읽기 전용**으로 실행한다. IP와 최근 CPU 메트릭 시간만 출력하며 토큰/해시는 출력하지 않는다.

```bash
sudo -u postgres psql -d netguard -c "
SELECT d.id,d.name,host(d.ip_address) AS ip,d.enabled,
       (d.agent_id IS NOT NULL) AS has_agent_identity,
       (SELECT max(m.time) FROM metrics m WHERE m.device_id=d.id AND m.metric_name='cpu_pct') AS last_metric,
       a.last_seen AS check_agent_last_seen
FROM devices d LEFT JOIN agent_check_access a ON a.device_id=d.id
WHERE d.name IN ('MBCo_License','MBCo_MES2.0_AP','MBCo_MES2.0_DB')
ORDER BY d.name;"
```

정상 기준: License의 IP=`10.60.8.199`, 기존 장비 ID 유지, `last_metric`이 Agent 주기에 따라 증가, `check_agent_last_seen`이 최근이고 서버 점검의 `연결됨` 표시. 로그 한 줄의 `OK`만으로 원격 점검 연결까지 정상이라고 판단하지 않는다.

기존 데이터에 Agent ID가 없거나 409 충돌이면 장비관리에서 **확인된 기존 License 한 건**의 IP를 수정하고 다시 전송한다. 이름만 보고 다른 기록을 삭제/병합하지 않는다. 410은 삭제 차단으로, 의도한 복원인 경우에만 관리자의 `재등록 허용`을 사용한다. 연결키 미등록은 IP 오류와 별개이며 정상 등록 후 자동 키 등록/연결 상태를 다시 확인한다.

## Linux Agent

표준 설치는 `/opt/netguard-agent`, 서비스는 `netguard-agent`이다. 다른 경로이면 기존 운영 메뉴얼의 실제 경로를 사용한다. 정상 IP가 확인되지 않은 MES 서버에 License의 IP를 적용하지 않는다.

```bash
ip -4 address show
ip -4 route get 10.60.8.186
sudo journalctl -u netguard-agent -n 60 --no-pager
# 새 Linux Agent 패키지의 scripts 폴더에서
sudo bash ./install_agent_linux.sh --check
sudo bash ./install_agent_linux.sh --update
```

기존 `report_ip`가 APIPA이면 해당 서버의 승인된 관리 IP로 설정을 교정한 뒤 실행한다. 설정·키·agent_id를 삭제하거나 다른 장비 설정을 복제하지 않는다. Python 3.6+ 호환 코드를 유지한다. 중앙 서버의 PDF 런타임과 Linux Agent의 Python 요구 조건은 별개다.

## 폐쇄망 PDF 의존성 준비

소스 ZIP에는 ReportLab/Pillow wheel이 포함되지 않는다. 인터넷이 가능한 **운영 중앙 서버와 동일한 OS·CPU·Python 버전의 준비 환경**에서 wheel을 수집한다. 이 과정에 운영 설정/키는 필요 없다. 기존 수집 스크립트에는 Python 3.13 고정 예시가 있으므로 운영 venv의 실제 버전을 먼저 확인한다. 이번 변경 때문에 Python/DB를 업그레이드하지 않는다.

```bash
# 동일 환경의 준비 PC. Windows도 해당 Python으로 같은 pip 명령을 사용한다.
python -m pip download --only-binary=:all: --dest pdf-wheels reportlab==4.4.9
```

`reportlab`과 그 전이 의존성(Pillow, charset-normalizer)을 모두 반입한다. 조직의 반입 검사/해시 검증 후 설치한다. 전체 신규 설치는 최신 `requirements.txt` 전체를 같은 환경에서 수집한다. Windows wheel을 Rocky에 설치하지 않는다. 배포에 포함된 `backend/assets/fonts`의 두 TTF와 OFL 라이선스도 함께 반입한다.

## Rocky 중앙 서버 업데이트

아래 예시는 설치 `/opt/netguard`, 반입 소스 `/tmp/NetGuard-v1.2.73`, wheel `/tmp/pdf-wheels`이다. 먼저 PostgreSQL 백업 및 기존 `backend`, `frontend`, `requirements.txt`, `config`, 보고서 데이터의 승인된 백업을 확보한다. 설정 파일에는 비밀값이 있으므로 백업 접근 권한도 제한한다. 기존 백업 폴더를 덮어쓰지 않는다.

```bash
sudo -u postgres pg_dump -Fc netguard > netguard-before-v1273.dump
sudo systemctl stop netguard
sudo cp -a /opt/netguard/backend /opt/netguard/backend.before-v1273
sudo cp -a /opt/netguard/frontend /opt/netguard/frontend.before-v1273
sudo cp -a /opt/netguard/requirements.txt /opt/netguard/requirements.before-v1273.txt
sudo /opt/netguard/venv/bin/python -m pip install --no-index --find-links=/tmp/pdf-wheels reportlab==4.4.9
# pip 오류가 있으면 여기서 중단. 부분 적용 상태로 기동하지 않는다.
sudo cp -a /tmp/NetGuard-v1.2.73/backend/. /opt/netguard/backend/
sudo cp -a /tmp/NetGuard-v1.2.73/frontend/. /opt/netguard/frontend/
sudo cp /tmp/NetGuard-v1.2.73/requirements.txt /opt/netguard/requirements.txt
sudo -u netguard /opt/netguard/venv/bin/python -c 'import reportlab; print(reportlab.Version)'
sudo -u netguard test -r /opt/netguard/backend/assets/fonts/NanumGothic-Regular.ttf
sudo -u netguard test -r /opt/netguard/backend/assets/fonts/NanumGothic-Bold.ttf
sudo systemctl restart netguard
sudo systemctl status netguard --no-pager
```

글꼴/소스는 서비스 계정에서 읽을 수 있어야 한다. PDF는 메모리에서 생성하며 폰트 폴더에 쓰기 권한을 줄 필요가 없다. `config`, `data`, `logs`, `venv`를 소스 ZIP으로 덮어쓰거나 `setup_db.py`를 재실행하지 않는다. 설정/자동 실행 unit은 변경하지 않는다.

## Windows 중앙 서버 업데이트

관리자 PowerShell에서 실제 설치 폴더·서비스명을 확인한다. 예시는 `C:\NetGuard`, 서비스 `NetGuard`이다. DB/설정/보고서 및 기존 소스 백업을 먼저 확보한다. 기존 `apply_update.ps1`은 일부 파일만 복사하므로 이번 배포에 사용하지 않는다.

```powershell
$ErrorActionPreference='Stop'
$Install='C:\NetGuard'
$Source='C:\Temp\NetGuard-v1.2.73'
Stop-Service NetGuard
Copy-Item -LiteralPath "$Install\backend" -Destination "$Install\backend.before-v1273" -Recurse
Copy-Item -LiteralPath "$Install\frontend" -Destination "$Install\frontend.before-v1273" -Recurse
Copy-Item -LiteralPath "$Install\requirements.txt" -Destination "$Install\requirements.before-v1273.txt"
& "$Install\venv\Scripts\python.exe" -m pip install --no-index --find-links=C:\Temp\pdf-wheels reportlab==4.4.9
if($LASTEXITCODE -ne 0){throw 'PDF dependency installation failed; do not continue.'}
Copy-Item -Path "$Source\backend\*" -Destination "$Install\backend" -Recurse -Force
Copy-Item -Path "$Source\frontend\*" -Destination "$Install\frontend" -Recurse -Force
Copy-Item -LiteralPath "$Source\requirements.txt" -Destination "$Install\requirements.txt" -Force
& "$Install\venv\Scripts\python.exe" -c 'import reportlab; print(reportlab.Version)'
if($LASTEXITCODE -ne 0){throw 'PDF runtime check failed.'}
Start-Service NetGuard
Get-Service NetGuard
```

## PDF 운영 및 검증

1. 브라우저 강력 새로고침 후 `보안 > 서버 점검`을 연다.
2. 완료된 실행 이력의 `PDF`를 선택한다. 관리자·운영자 모두 읽기 다운로드가 가능하며 점검 실행/연결키 변경 권한은 확대하지 않았다.
3. PDF의 서버명/IP·실행 시각·항목 수·한글·마지막 페이지를 확인한다. 원격 점검 자체를 다시 실행해야 다운로드되는 구조는 아니다.
4. 새 결과에는 서버 정보 스냅샷을 저장한다. 과거 결과에 스냅샷이 없으면 현재 장비 정보를 사용하며 PDF에 그 사실을 표시한다. 원본이 없으면 DB 결과로 만들고 항목명/분류가 현재 정보임을 명시한다.
5. 원본의 `확인필요`는 PDF에서 수동 확인 항목으로 구분한다. `주의/경고`와 `취약/실패`를 별도 집계하며 해당없음은 수동 등 집계에 포함한다. DB의 과거 정규화 상태를 일괄 수정하지 않는다.
6. 생성은 별도 작업 스레드에서 한 번에 하나씩 처리한다. 동시 요청은 429 및 재시도 안내, 원본/한도 문제는 422, 라이브러리/글꼴 문제는 503이다. 한 번의 보고서는 1,000개 항목 / 원본 4 MiB까지이며 초과 항목을 조용히 생략하지 않는다.

Rocky 오류 로그:

```bash
sudo journalctl -u netguard -n 200 --no-pager | grep -Ei 'check_pdf|check_jobs|reportlab|PDF|error|failed' | tail -n 30
```

Windows는 서비스에서 사용하는 애플리케이션 로그의 `netguard.check_pdf`를 확인한다. 보고서에는 민감한 서버 정보가 포함되므로 다운로드 후 조직의 문서 보관·접근 정책을 적용한다.

## 되돌리기 및 검증 범위

서비스를 중지하고 배포 전 `backend`, `frontend`, `requirements.txt` 백업으로 복원한 뒤 기동한다. 이번 변경에는 파괴적 DB 마이그레이션이 없다. 새 Python 의존성을 임의로 일괄 제거하지 않는다. Agent는 보호된 설정 백업과 동일 서버의 ID를 보존한다.

개발 환경에서 Windows Agent 테스트, 격리 PostgreSQL API 테스트, PDF 렌더링, 로컬 합성 데이터 UI를 검증했다. 전체 회귀 테스트 150개 중 139개 통과, Docker가 없어 Linux 컨테이너 전용 11개는 제외했다. 중간 실행에서 기존 NVD 백업 테스트의 짧은 시간 간격에 따른 파일명 충돌이 한 차례 발생했으며, 해당 테스트 별도 재실행과 최종 전체 실행은 통과했다. NVD 백업 로직은 이번 작업에서 변경하지 않았다.

고객 운영 장비의 실제 NIC/라우팅/Agent 수신, Rocky 실제 설치·재부팅, 실제 사용자 데이터 부하는 별도 확인이 필요하다. 디자인 검토 결과는 [Impeccable 검토](DESIGN_AUDIT_v1.2.73.md)에 기록한다.
