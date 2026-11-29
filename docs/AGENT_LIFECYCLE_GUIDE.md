# Agent 자동 연결·교체·삭제 및 서버 점검

v1.2.69 기능 + v1.2.70 Windows 삭제 + v1.2.71 설정 복구 / 2026-11-29

> v1.2.71은 Windows 설치 전 설정 검증 및 선택적 복구 도구 추가입니다. 이번 오류 수정만 적용할 때 중앙 서버·DB·Linux Agent를 갱신할 필요는 없습니다. 설치 도구 버전은 1.2.71, 변경하지 않은 수집 엔진은 1.2.69로 표시됩니다.

> v1.2.70은 Windows 삭제 도구의 관리자 권한 요청만 수정했습니다. 아래 중앙 서버 갱신/보고서 정리는 v1.2.69 기능 배포 때의 절차이며, 이번 삭제 오류만 해결할 때는 중앙 서버·DB·Linux Agent를 변경하지 않습니다. 수집 엔진 버전 표시는 1.2.69가 유지됩니다.

## 적용 전 확인

중앙 서버를 먼저 갱신한 후 각 Windows/Linux Agent를 갱신한다. 기존 DB, `config/config.yaml`, Agent 설정, 수집 로그를 새 설치 기본값으로 덮어쓰지 않는다. 이 릴리스는 신규 Python 패키지를 추가하지 않는다. ZIP은 소스 갱신용이며 OS·Python·PostgreSQL 설치 파일은 포함하지 않는다.

**중요: 중앙 서버 첫 기동 시 기존 수동 업로드 보고서의 DB 데이터와 관리 경로 안의 원본 파일을 삭제한다.** 사용자가 요청한 영구 삭제이며, 파일만 이전 버전으로 되돌려도 복구되지 않는다. 적용 전 DB와 보고서 저장소를 함께 백업한다. Agent 원격 작업(`agent_check_jobs.run_id`)에 연결된 점검 결과는 보존한다. Agent의 구형 자동 업로드 결과처럼 원격 작업에 연결되지 않은 보고서도 삭제 대상이다.

현재 운영 서버에 원격 적용한 것은 아니다. 아래 절차를 운영 환경에서 수행해야 반영된다.

## 변경 사항

| 항목 | v1.2.69 동작 |
|---|---|
| 연결키 | Agent 설치 시 32바이트 난수 키를 자동 생성, 최초 정상 등록/메트릭 전송 시 중앙에 해시 등록 |
| Agent 업데이트 | 기존 실행·서비스/작업을 정리하고 관리 대상 프로그램을 교체, 설정·장비 식별자·기존 키 유지 |
| Agent 삭제 | Windows/Linux 삭제 스크립트 추가. 기본은 설정·로그 보관 |
| 서버 점검 | 기존 `점검 결과 저장` 이름 변경, 수동 업로드 화면/API 종료, 과거 업로드 자료 삭제 |
| 영향 후보 | 서버명(공백 정리·대소문자 무시) + IP가 같은 항목은 한 줄, 관련 소프트웨어·버전은 함께 표시 |
| 메뉴 | 보안 > 취약점 바로 아래에 소프트웨어 검색 배치 |
| 장비 삭제 | Agent 재등록/메트릭 거부, 연결키 폐기. 관리자 명시적 복원 전까지 재생성하지 않음 |

## 중앙 서버 갱신

1. 진행 중인 원격 점검이 없는 유지보수 시간에 중앙 NetGuard를 중지한다.
2. PostgreSQL 백업과 설정, 보고서 저장소(현재 `REPORT_STORAGE_DIR` 및 구형 `backend/data/security_reports`)를 백업한다. 백업 접근 권한을 관리자에게만 부여한다.
3. 전체 소스 ZIP의 `backend`, `frontend`를 기존 설치 경로에 갱신한다. 관련 운영 스크립트·문서도 갱신하되 실제 `config.yaml`, `data`, `logs`, 가상환경은 보존한다. 개별 API 파일만 교체하면 신규 모듈이 누락된다.
4. 서비스를 시작한다. DB 변경과 수동 보고서 정리는 자동 실행된다. 별도 DB 초기화·장비 삭제 SQL은 실행하지 않는다.
5. 브라우저를 강력 새로고침하고 서버 점검, 영향 후보, 메뉴, 장비 삭제를 확인한다. 이어서 Agent를 갱신한다.

Rocky Linux 확인:

```bash
sudo systemctl restart netguard
sudo journalctl -u netguard -n 150 --no-pager | grep -Ei 'manual check reports|report file|error|failed'
sudo -u postgres psql -d netguard -c "SELECT name, completed_at FROM maintenance_migrations; SELECT count(*) AS pending_files FROM retired_report_files;"
```

Windows 중앙 서버는 기존 서비스 이름이 `NetGuard`인 경우 관리자 PowerShell에서:

```powershell
Restart-Service -Name NetGuard
Get-Service -Name NetGuard
```

서비스 이름이 다르면 실제 등록 이름을 사용한다. 로그 위치와 백업 절차는 [Windows 운영](OPERATIONS_WINDOWS.md), [Rocky 운영](OPERATIONS_ROCKY.md)을 따른다.

`Retired manual check reports`는 DB 정리 완료 로그다. 파일 삭제 실패는 `retired_report_files`에 남겨 다음 기동에 재시도한다. 관리 저장소 밖·심볼릭 링크 경로는 자동 삭제하지 않는다. 경로를 검토한 관리자만 별도로 처리한다. systemd `ProtectSystem`으로 구형 보고서 디렉터리가 읽기 전용이면 그 **보고서 디렉터리만** 쓰기 허용하거나 관리자 검토 후 해당 원본을 삭제한다. `/opt/netguard/backend` 전체에 쓰기 권한을 부여하지 않는다. DB/파일 백업은 자동 삭제하지 않는다.

## 연결키 자동 등록

- 신규 Agent는 `remote_checks.enabled=true`와 64자리 키를 생성한다. 키는 로컬 `agent_config.json`의 `remote_checks.token`에만 평문 저장되며 중앙에는 SHA-256 해시를 저장한다. 화면·설치 로그에 키를 출력하지 않는다.
- 업데이트 시 정상 기존 키와 설정을 유지한다. 키가 없는 구형 설정에만 새 키를 생성한다. 잘못된 기존 키 형식은 설정을 덮어쓰지 않고 오류 처리한다.
- 최초 등록과 메트릭 전송에서 키를 중앙에 전달한다. 서버 점검 화면에서 Agent 최근 접속이 갱신되면 원격 실행 가능하다. 수집 주기만큼 기다린다.
- 이미 다른 연결키가 등록된 서버는 새 키로 자동 덮어쓰지 않는다. HTTP 403이면 기존 설정/백업의 키를 우선 복구한다. 기존 설정을 잃었다면 관리자 `연결키` 기능으로 중앙 키를 재발급하고 해당 Agent 설정에 반영한 뒤 재시작한다. 다른 서버 키를 복제하지 않는다.
- 이는 **원격 점검 연결키** 자동화이다. 기존 `X-Agent-Key` 등록 인증은 계속 필요하다. 공유 API 키와 구분한다. 초기 자동 등록은 기존 Agent 등록 신뢰 범위 안에서만 허용된다.
- HTTP는 키·점검 결과를 암호화하지 않는다. 운영은 내부 HTTPS와 접근 제한을 사용하고 Agent 등록 API를 인터넷에 공개하지 않는다. HTTPS 미구성 상태에서 통신 암호화가 추가되는 것은 아니다.
- 서버에서 Agent로 인바운드 포트를 열지 않는다. Agent가 기존 NetGuard 주소로 접속하여 고정된 두 종류의 점검 작업을 가져온다. 임의 셸 명령은 실행할 수 없다.

## Windows Agent

전체 Windows ZIP을 `C:\NetGuard-Agent` **밖**의 임시 배포 폴더에 해제한다. Windows PowerShell 5.1 이상이 필요하다. 모든 BAT/PS1과 `check_scripts`를 함께 반입한다.

신규 설치는 `agent\install.bat`, 기존 설치 갱신은 `agent\update_agent.bat`를 실행한다. 관리자 권한이 필요하며 기존 설정이 있으면 `install.bat`도 자동 갱신한다.

갱신 순서: 패키지 구문 검사 > 기존 설정 읽기/키 준비 > 관리자 전용 백업 > 기존 NetGuardAgent 서비스·예약 작업·해당 경로 Agent 종료 > 관리 대상 파일 교체 > 서비스 또는 예약 작업 등록·백그라운드 시작. 일반 Python/PowerShell 프로세스는 일괄 종료하지 않는다. 실행 중인 원격 점검이 감지되면 완료 후 다시 실행한다.

- 설정·서버명·IP 지정·장비 식별자·로그는 유지한다. 기존 프로그램 백업은 `%ProgramData%\NetGuard-Agent-Backups\<ID>`에 보관한다.
- 실패 시 설치 완료로 표시하지 않는다. 백업 경로와 오류를 확인한다. 수집 성공은 `agent.log`의 `OK`와 중앙 마지막 수신 시간을 함께 확인한다.
- 설치 창을 닫아도 서비스/예약 작업으로 실행되며 재부팅 시 자동 시작한다.

```powershell
Get-Service NetGuardAgent -ErrorAction SilentlyContinue
Get-ScheduledTask -TaskName NetGuardAgent -ErrorAction SilentlyContinue
Get-Content C:\NetGuard-Agent\agent.log -Tail 30
```

v1.2.70 삭제 도구는 일반 권한으로 `uninstall_agent.bat`를 실행해도 UAC 관리자 권한을 요청한다. 승인 후 새 관리자 창에서 `REMOVE`를 입력한다. 이미 관리자 권한이면 해당 창에서 확인한다. UAC를 취소하거나 `REMOVE`를 입력하지 않으면 삭제하지 않으며 취소 코드 1223을 반환한다. 관리자 권한이 없는 계정은 관리자 자격 증명이 필요하고 조직 정책이 차단하면 시스템 관리자에게 요청한다. 권한 검사를 우회하지 않는다.

v1.2.69에서 `Run uninstall_agent.bat from an Administrator command prompt.`가 발생했다면 기존 BAT를 우클릭하여 **관리자 권한으로 실행**해도 된다. 수정본을 사용하려면 `NetGuard-Agent-Windows-v1.2.70.zip` 전체를 별도 폴더에 풀고 그 안의 `agent\uninstall_agent.bat`를 실행한다. 삭제하려고 Agent를 다시 설치할 필요는 없다. `uninstall_agent.bat`, `uninstall_agent.ps1`, `agent_lifecycle.ps1`, `windows_agent_common.ps1`을 서로 다른 버전으로 섞지 않는다.

서비스/작업 및 관리 프로그램을 삭제하되 설정과 로그는 보관한다. 패키지를 D:에 해제해도 표준 설치 경로 `C:\NetGuard-Agent`를 대상으로 하며 배포 ZIP 폴더를 삭제하지 않는다. 실행 중인 점검이 있으면 완료 후 다시 실행한다. 완전한 로컬 설정·로그 삭제가 필요할 때만:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\NetGuard-Agent\uninstall_agent.ps1 -ConfirmRemoval -PurgeData
```

관리자 백업은 별도 보관되며 위 명령으로 삭제되지 않는다. 백업에도 연결키가 포함되므로 접근 통제를 유지한다. 비표준 경로 또는 재분석 지점이 있으면 자동 삭제를 거부한다.

## Linux Agent

전체 Linux ZIP 해제 후 패키지의 `scripts` 디렉터리에서 실행한다. Python 3.6 이상을 사용하며 Rocky 8의 `/usr/libexec/platform-python`도 자동 탐지한다.

```bash
sudo bash ./install_agent_linux.sh --check
sudo bash ./install_agent_linux.sh --update
```

신규 설치는 `--update` 없이 실행한다. 표준 `/opt/netguard-agent`와 `netguard-agent.service`만 관리한다. 갱신 전에 `/var/backups/netguard-agent.*`에 기존 프로그램·설정·unit을 백업한다. 기존 ngagent 계정·설정·장비 식별자·서비스 자동 시작 설정은 유지한다. 신규 설치는 systemd 자동 시작을 활성화한다. 기존 서비스를 의도적으로 disable한 경우 업데이트는 이를 임의로 enable하지 않는다.

`sudo`, `visudo`, `timeout`이 있으면 고정 점검용 root wrapper를 자동 설치한다. 없으면 일반 메트릭 수집은 설치하되 원격 점검 준비 필요 경고를 표시한다. 승인된 오프라인 OS 패키지를 먼저 반입하고 다음을 실행한다:

```bash
sudo bash ./enable_remote_checks_linux.sh --enable
sudo systemctl restart netguard-agent
sudo systemctl is-enabled netguard-agent
sudo systemctl status netguard-agent --no-pager
sudo journalctl -u netguard-agent -n 50 --no-pager
```

Agent 본체는 ngagent로 실행되고 고정된 취약점/정기 점검만 제한된 wrapper 권한을 사용한다. 활성 점검이 없는 유지보수 시간에 업데이트한다. 갱신 중 중단된 점검은 자동 재실행하지 않으며 상태 확인 후 관리자가 새 작업을 요청한다.

삭제는 배포 패키지 `scripts`에서:

```bash
sudo bash ./uninstall_agent_linux.sh
```

`REMOVE` 확인 후 서비스, 관리 프로그램, 점검 wrapper와 전용 sudoers를 제거한다. 설정·로그·ngagent 계정·`/var/lib/netguard-checks` 결과는 보관한다. 비대화형 삭제는 `--yes`; `/opt/netguard-agent`의 설정·로그까지 영구 삭제하려면 `--purge-data`를 사용한다. `/var/lib/netguard-checks`와 관리자 백업은 이 옵션으로도 삭제하지 않는다. 보관 설정으로 재설치하면 장비 식별자와 키를 재사용한다.

## 장비 삭제와 복원

장비 관리의 삭제는 운영 목록에서 장비를 제거하고 자동 재등록을 차단한다. 같은 Agent ID로 다른 IP를 보고해도 차단한다. 구형 Agent는 기존 IP/서버명 기준으로 차단한다. DB에는 차단 식별자와 수집 이력 보존을 위한 비활성 행이 남는다. DB 행을 직접 지우면 차단 근거도 사라지므로 직접 DELETE하지 않는다.

삭제 시 원격 연결키를 폐기하고 대기 작업은 취소, 실행 중 작업은 상태 불명으로 표시한다. 이미 서버에서 시작한 점검을 중앙 장비 삭제만으로 강제 종료하지는 않는다. 해당 서버의 Agent 자체를 중지/제거하려면 위 OS 삭제 기능을 함께 사용한다. Agent 로그의 HTTP 410은 관리자 삭제에 따른 정상 차단이다.

재사용은 관리자 장비 관리의 `삭제된 Agent · 재등록 차단` 목록에서 `재등록 허용`을 눌러 명시적으로 복원한다. 이후 Agent가 다시 전송하면 자동 연결된다. 운영자는 장비 삭제·복원·원격 점검 실행 권한이 없다.

### 권한 복구 후 과거 HTTP 410 로그가 보이는 경우

2026-11-29: 파일 권한 복구 후 `Get-Content -Tail`에 보이는 로그는 과거 기록일 수 있다. 등록/메트릭 API의 HTTP 410은 현재 구현에서 삭제·비활성(`enabled=false`) 장비의 자동 등록 차단을 뜻한다. 방화벽 연결 실패나 JSON 파싱 오류와는 구분한다. 로그에 뒤이어 `OK cpu=...`가 있다면 그 시각의 메트릭 전송은 성공한 것이며, 현재 원격 점검 접속까지 정상이라는 의미는 아니다.

1. 파일 권한 복구와 JSON 읽기가 성공한 후, 실제 점검이 실행 중이 아니면 관리자 PowerShell에서 `C:\NetGuard-Agent\restart_agent.bat`를 한 번 실행한다.
2. `Get-Content 'C:\NetGuard-Agent\agent.log' -Tail 15 -Wait`로 재시작 시각 이후의 기록을 확인한다. 기본 60초 주기 기준 1~2분 관찰한다. Ctrl+C는 로그 조회만 종료하며 백그라운드 Agent를 중지하지 않는다.
3. **새 기록에도 410이 반복될 때만**, 관리자 `장비 관리 > 삭제된 Agent · 재등록 차단`을 펼쳐 서버명/IP가 일치하는 대상의 `재등록 허용`을 누른다. 해당 장비의 수집을 다시 허용하려는 경우에만 수행한다. 이미 활성 상태이거나 삭제 목록에 없다면 DB를 임의로 수정하지 말고 현재 시각의 서버 요청 로그를 확인한다.
4. 메트릭 `OK`와 중앙 최근 수집 시각 갱신을 확인한 뒤 `서버 점검`을 새로고침한다. 원격 점검 `연결됨`과 최근 접속 시각도 갱신되어야 새 점검을 요청한다. 메트릭은 성공하지만 원격 점검만 연결 대기이면 별도의 helper/설정/연결키 진단을 진행한다.

Agent ID 변경, 장비 중복 생성, 재설치, 무조건 연결키 재발급으로 삭제 차단을 우회하지 않는다. 삭제 차단 기능 자체는 유지한다. 이 절차 추가는 운영 서버나 DB를 변경하지 않는다.

## 서버 점검 및 영향 후보 확인

- `보안 > 서버 점검`: 서버별 취약점 점검/정기 점검 요청, 실행 날짜·종류·상태 조회, 결과 상세 확인.
- 기존 파일 업로드 버튼과 업로드 요약 화면은 제거했다. 기존 업로드 API는 관리자에게도 HTTP 410을 반환한다.
- 취약점 보안공지의 영향 후보는 서버명+IP별 한 줄이며 여러 소프트웨어/버전은 같은 행에 표시한다. 다른 IP는 별도 서버로 남긴다. 후보는 확정 취약 판정이 아니다.
- `보안 > 취약점` 바로 아래 `소프트웨어 검색`에서 서버명/IP/제품/버전 검색을 계속 사용할 수 있다.

## 대기 만료 진단

2026-11-29 추가: `Agent did not claim within 15 minutes`는 요청 후 15분 동안 해당 Agent가 작업을 가져가지 않아 만료된 것이다. 실행 일시가 `--`이면 중앙 서버에 실행 시작이 기록되지 않은 상태이다. 완료 일시는 점검 완료가 아니라 만료를 기록한 시각이다. 만료 처리는 화면 조회/Agent 요청 시 수행되므로 정확히 15분 시각에 표시되지 않을 수 있다.

CPU/메모리 전송 성공과 원격 점검 연결은 별개다. 현재 코드에서는 원격 점검 인증의 최근 접속이 5분 이내여야 새 작업을 생성하지만 이후 Agent 종료, 연결키 변경, 작업 조회 실패 등으로 만료될 수 있다. 메시지만으로 특정 원인을 확정하지 않는다. 만료 시간을 늘리거나 연결키를 즉시 재발급하지 않는다.

### 연결 대기 상태에서 추가 점검이 안 되는 경우

- `연결 대기`는 연결키 등록은 되어 있지만 원격 점검의 최근 인증 접속이 없거나 5분 이상 지난 상태이다. 행 아래 날짜는 마지막 원격 점검 인증 접속 시각이며 CPU/메모리 수집 시각이 아니다.
- `대기 만료` 이력 자체는 새 작업을 막지 않는다. 화면은 원격 연결이 오래되었거나 최신 작업이 `대기`/`실행 중`이면 두 점검 버튼을 비활성화한다. 서버 API도 최근 5분 이내 연결과 진행 중인 작업이 없는지 검사한다.
- 아래 관리자 진단에서 설정 읽기가 성공하고 `RemoteEnabled=True`, `TokenLength=64`인지 먼저 확인한다. 설정 읽기 실패/JSON 오류가 있으면 복구 절차를 먼저 수행한다. 토큰 길이만으로 키 일치 여부를 확정하지 않는다.
- 실제 점검 프로세스가 실행 중이 아니고 미전송 결과를 처리 중인 상황도 아닌지 확인한 뒤, 대상 Windows 서버에서 관리자 권한으로 `C:\NetGuard-Agent\restart_agent.bat`를 한 번 실행한다. 중앙 NetGuard 서비스를 재시작할 필요는 없다. 실행 중이거나 결과 미확인인 작업을 무조건 재시작하지 않는다.
- 기본 수집 주기 60초 기준 1~2분 후 `서버 점검`의 새로고침을 누른다. `연결됨`과 갱신된 최근 접속 시각을 확인하면 새 점검을 요청한다. 기존 만료 작업은 이력으로 남고 자동 재실행되지 않는다. 재시작만으로 인증/설정 오류가 해결된다고 가정하지 않는다.
- 계속 `연결 대기`이면 Agent 로그와 중앙 `/api/agent/check-jobs/poll` 접근 기록을 함께 확인한다. CPU 로그만 정상일 때도 원격 점검 helper 오류가 있을 수 있다. 오류 없이 연결키 버튼을 반복해서 누르지 않는다. 새 키를 발급하면 기존 키가 폐기되므로 Agent에도 새 키를 반영해야 한다.

### 관리자 진단 명령

Windows 대상 서버에서 관리자 PowerShell로 아래를 실행한다. 설정 전체 또는 실제 토큰을 출력하지 않는다.

`액세스가 거부되었습니다`가 나오면 먼저 시작 메뉴의 Windows PowerShell을 우클릭 > 관리자 권한으로 실행하고 UAC를 승인한다. 일반 사용자 계정은 관리자 자격 증명이 필요하다. 파일 읽기 실패 후 나타난 공란 또는 TokenLength=0은 실제 설정 값으로 판단하지 않는다. `-ErrorAction SilentlyContinue`로 숨긴 서비스/작업 조회의 빈 결과도 미설치 증거가 아니다. 파일은 SYSTEM/Administrators로 보호하므로 Everyone/Users에 읽기·쓰기 권한을 추가하지 않는다.

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]$identity
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw '관리자 권한으로 PowerShell을 다시 실행하세요. 진단을 중단합니다.'
    }
    $dir = 'C:\NetGuard-Agent'
    try { $raw = Get-Content "$dir\agent_config.json" -Raw -Encoding UTF8 -ErrorAction Stop }
    catch { throw '설정 파일 읽기 실패. 파일 존재 여부와 관리자 ACL을 확인하세요.' }
    try { $cfg = ConvertFrom-Json -InputObject $raw -ErrorAction Stop }
    catch { throw '설정 JSON 구문 오류. 원문을 공유하지 말고 설정 복구 절차를 따르세요.' }
    [pscustomobject]@{
        Hostname = $cfg.hostname
        Server = $cfg.server_url
        Interval = $cfg.interval
        RemoteEnabled = $cfg.remote_checks.enabled
        TokenLength = ([string]$cfg.remote_checks.token).Length
        HelperExists = Test-Path "$dir\remote_checks.ps1"
        PendingResult = Test-Path "$dir\remote_check_pending.json"
    }
    Get-Service NetGuardAgent -ErrorAction Continue
    Get-ScheduledTask -TaskName NetGuardAgent -ErrorAction Continue
    Get-Content "$dir\agent.log" -Tail 60 -ErrorAction Continue
    if (Test-Path "$dir\agent_stderr.log") { Get-Content "$dir\agent_stderr.log" -Tail 40 }
}
```

조회 명령은 서비스/예약 작업 중 등록되지 않은 한쪽에서 찾을 수 없다는 오류가 발생할 수 있다. 양쪽 오류와 실제 실행 상태를 함께 확인한다. 관리자 여부가 True인데도 설정/로그 액세스가 거부되면 아래 읽기 전용 ACL 출력으로 원인을 확인하며, 소유권/권한을 무조건 재설정하지 않는다:

```powershell
icacls.exe 'C:\NetGuard-Agent'
icacls.exe 'C:\NetGuard-Agent\agent_config.json'
icacls.exe 'C:\NetGuard-Agent\agent.log'
```

`RemoteEnabled=True`, `TokenLength=64`, helper 파일 존재, 서비스 또는 예약 작업 중 하나가 Running인지 확인한다. Python 모드는 `remote_checks.py`도 확인한다. 길이가 64여도 중앙 서버와 같은 키라는 보장은 없다. Windows PowerShell 백그라운드 작업의 오류는 `agent.log` 대신 NSSM의 `agent_stderr.log`에 남을 수 있으며 예약 작업에서는 해당 파일이 없을 수 있다. 원인 확인 전 `remote_check_pending.json`을 삭제하거나 helper를 수동 실행하지 않는다. helper 수동 실행은 단순 연결 테스트가 아니라 실제 작업을 가져와 실행할 수 있다.

중앙 Rocky 서버에서 대상 IP를 실제 값으로 바꾸고 최근 접근 로그를 확인한다:

```bash
sudo journalctl -u netguard --since '30 minutes ago' --no-pager | grep -E '10\.60\.8\.150|check-jobs|Check requested|Check result'
sudo -u postgres psql -d netguard -c "SELECT d.id,d.name,host(d.ip_address) AS ip,d.enabled,d.updated_at,a.last_seen AS check_last_seen,(a.device_id IS NOT NULL) AS key_registered FROM devices d LEFT JOIN agent_check_access a ON a.device_id=d.id WHERE d.ip_address='10.60.8.150'::inet;"
```

`POST /api/agent/check-jobs/poll` 접근 없음은 Agent 실행/설정/helper/통신을 확인한다. 403은 연결키 또는 삭제된 장비 상태, 404는 실제 서버 주소/배포된 API/프록시 경로, 500은 해당 시각의 서버 traceback을 확인한다. 결과 전송(`/result`)만 반복되는 경우 미전송 결과 오류를 먼저 확인한다. 로그 접근 기록이 꺼져 있으면 기록 없음만으로 요청 없음이라고 판단하지 않는다. 토큰 해시나 원본 설정을 공유하지 않는다.

원인 조치 후 Agent 원격 점검 연결을 확인하고 **새 취약점 점검**을 요청한다. 이미 만료된 작업은 자동 재실행되지 않는다. Agent를 삭제한 상태라면 실제 수집/점검이 필요할 때 먼저 재설치해야 한다. 다른 점검이 실행 중이면 무조건 재시작하지 말고 진행 상태부터 확인한다.

## Windows 파일 접근 권한 복구

2026-11-29 / v1.2.72: `LastTaskResult: 267009`는 `0x00041301 / SCHED_S_TASK_RUNNING`으로 작업 실행 중을 뜻하며 수집·전송 성공은 아니다([Microsoft 공식 코드](https://learn.microsoft.com/en-us/windows/win32/taskschd/task-scheduler-error-and-success-constants)). `agent.log`를 읽을 수 없거나 갱신되지 않으면 정상 기동을 확인한 것으로 처리하지 않는다.

`Attributes=Archive`만 표시되면 해당 파일의 EFS 암호화 표시는 없다. `agent_config.json`의 ACL이 특정 사용자 `(F)` 한 줄뿐이면 기본 SYSTEM 예약 작업에 필요한 권한이 누락된 상태이다. 관리자 계정도 로그 ACL을 읽지 못한다면 파일 소유권/ACL을 별도로 복구해야 한다. EFS가 표시된 경우에는 이 절차 대신 암호화 인증서/복구 키를 확인한다([Microsoft EFS 접근 거부 설명](https://learn.microsoft.com/en-us/troubleshoot/windows-client/backup-and-storage/access-denied-error-appears-permissions-are-correct)).

### 조회

대상 Agent 서버의 관리자 PowerShell에서 실행한다. 명령을 전달하는 것과 실행 결과를 전달하는 것을 구분한다. 파일 내용/인증키는 출력하지 않는다.

```powershell
([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
(Get-ScheduledTask -TaskName NetGuardAgent).Principal | Select-Object UserId,LogonType,RunLevel
Get-Item 'C:\NetGuard-Agent\agent.log','C:\NetGuard-Agent\agent_config.json' | Select-Object FullName,Attributes
icacls.exe 'C:\NetGuard-Agent'
icacls.exe 'C:\NetGuard-Agent\agent_config.json'
icacls.exe 'C:\NetGuard-Agent\agent.log'
```

### 확인된 누락 권한 복구

아래는 **기본 SYSTEM 예약 작업**이고 설정에 SYSTEM/Administrators 권한이 누락되었음이 확인된 경우에만 실행한다. 사용자 지정 서비스 계정/다른 설치 경로에는 적용하지 않는다. 현재 조회 결과를 기록하고 실행 중인 점검이 없는지 먼저 확인한다. 아래 코드는 이 안내를 읽고 운영자가 직접 실행하는 복구 절차이며 설치기/재시작기가 자동 실행하지 않는다.

설정·로그 내용이나 연결키는 수정하지 않는다. 재분석 지점/EFS/폴더로 바뀐 파일을 거부하고 `C:\NetGuard-Agent`와 지정된 두 파일에만 SYSTEM 및 Administrators 권한을 추가한다. 기존 다른 허용 권한은 제거하지 않는다. 로그 ACL조차 읽을 수 없을 때만 **그 로그 파일 한 개**의 소유권을 관리자 그룹으로 변경한다. `/R`, `/T`나 Everyone 권한은 사용하지 않는다.

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run as Administrator.' }
    $task = Get-ScheduledTask -TaskName NetGuardAgent -ErrorAction Stop
    if ($task.Principal.UserId -notin @('SYSTEM','NT AUTHORITY\SYSTEM','S-1-5-18')) { throw 'Custom task account: review permissions separately.' }
    $dir = 'C:\NetGuard-Agent'
    $files = @("$dir\agent_config.json", "$dir\agent.log")
    foreach ($path in (@($dir) + $files)) {
        $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
        if ($item.Attributes -band ([IO.FileAttributes]::ReparsePoint -bor [IO.FileAttributes]::Encrypted)) { throw "Redirected or EFS path: $path" }
        if (($path -ne $dir) -and $item.PSIsContainer) { throw "Expected a file: $path" }
    }
    try { $null = Get-Acl -LiteralPath "$dir\agent.log" -ErrorAction Stop }
    catch {
        & takeown.exe /F "$dir\agent.log" /A
        if ($LASTEXITCODE -ne 0) { throw 'Log ownership repair failed. Stop and review the output.' }
    }
    & icacls.exe $dir /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F'
    if ($LASTEXITCODE -ne 0) { throw 'Directory ACL repair failed. Stop and review the output.' }
    foreach ($path in $files) {
        & icacls.exe $path /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F'
        if ($LASTEXITCODE -ne 0) { throw "File ACL repair failed: $path" }
    }
    Get-Content -LiteralPath "$dir\agent.log" -Tail 20 -ErrorAction Stop
}
```

오류가 발생하면 중단하고 출력 결과를 확인한다. 명시적 Deny, 다른 보안 제품의 차단, 폴더 소유권 문제를 무조건 제거하지 않는다. 정상 수행되면 조회 명령을 다시 실행해 SYSTEM/Administrators 권한을 확인하고 관리자 설정 진단으로 JSON 읽기/형식을 확인한다. 새 키를 발급하거나 설정 전체를 덮어쓰지 않는다. 실제 점검이 실행 중이 아니면 Agent만 한 번 재시작하고 최근 `OK` 로그, 중앙 최근 수집 및 원격 점검 `연결됨` 상태를 모두 확인한다.

### v1.2.72 적용

- Windows 전용 패키지를 설치 폴더 밖에 해제한다. 위 권한/설정 오류를 먼저 복구한 뒤 새 패키지의 `agent\update_agent.bat`를 관리자 권한으로 실행한다. 기존 설정/장비 ID/연결키를 보존한다. 중앙 서버/DB/Linux 업데이트는 없다.
- 재시작/백그라운드 런처는 파일 접근·표준 SYSTEM/Administrators FullControl·EFS·JSON 검사를 통과하기 전에는 서비스/예약 작업을 변경하지 않는다. 이 검사는 모든 토큰의 유효 권한이나 전송 성공을 보장하는 검사는 아니다.
- 로그 미갱신/읽기 실패는 종료 코드 0으로 넘어가지 않고 실패로 반환한다. UAC 자식 프로세스 및 BAT도 실패 코드를 보존한다. 로그가 갱신되어도 중앙 전송은 별도 확인한다.
- 수정 파일: `agent/windows_agent_common.ps1`, `agent/agent_lifecycle.ps1`, `agent/restart_agent.ps1/.bat`, `agent/start_agent_background.ps1/.bat`, `agent/install.ps1`, `tests/test_agent_installer.py` 및 관련 가이드. 수집 엔진 버전은 1.2.69를 유지한다.

## 잘못된 JSON 설정 복구

`ConvertFrom-Json : 잘못된 JSON 기본 형식`은 런타임 버전 문제가 아니라 설정 파일을 파싱하지 못한 것이다. `remote_checks`만 표시된다면 전체 설정 파일 대신 부분 설정을 붙여넣었을 가능성이 있다. 닫는 중괄호 하나만 추가해서 해결된다고 가정하지 않는다. 최소 `server_url`, `api_key`, `interval`이 필요하며 기존 hostname, agent_id, report_ip, 사용자 설정도 보존해야 한다. 실제 키/전체 설정을 채팅·메일·Git에 게시하지 않는다. 이미 노출한 키는 해당 서버의 중앙 연결키를 재발급하여 폐기한다.

v1.2.69에서 이 오류가 install.ps1의 기존 설정 읽기 단계에 발생한 경우 서비스 중지·프로그램 교체 전이다. v1.2.71에서는 관리자 사전 검사부터 검증하고 원문 JSON을 오류에 출력하지 않는다. 비관리자 사전 검사는 보호된 설정 검사를 건너뛴 사실을 알리고 관리자 설치 단계에서 다시 검증한다.

`NetGuard-Agent-Windows-v1.2.71.zip`을 **기존 설치 폴더 밖**에 전체 해제한다. 관리자 PowerShell을 열고 새 패키지의 `agent` 폴더로 이동한다. 먼저 읽기 전용 백업 목록을 확인한다:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\manage_agent_config.ps1
```

`C:\ProgramData\NetGuard-Agent-Backups` 아래 백업 경로, 수정 시각, Valid, Hostname만 표시한다. 실제 인증값은 표시하지 않는다. `Valid=True`인 **동일 서버의** 백업을 운영자가 선택한다. 다른 서버의 파일을 복사하면 Agent ID와 키가 복제될 수 있다. 백업이 없거나 전부 Invalid이면 도구는 파일을 생성하지 않는다. 별도 보관한 동일 서버의 정상 설정 백업을 확보하거나 중앙 장비 기록/설치 기록을 먼저 확인한다.

복원 예시의 경로는 목록에서 확인한 정확한 파일로 바꾼다:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\manage_agent_config.ps1 -BackupPath 'C:\ProgramData\NetGuard-Agent-Backups\선택한백업ID\agent_config.json'
```

표시된 서버명을 확인하고 `RESTORE`를 입력해야 적용된다. 도구는 현재 손상된 파일과 관리 프로그램을 관리자 전용 새 백업에 먼저 보관하고 검증된 설정을 교체한다. 파일 복원은 Agent를 자동 재시작하거나 중앙 DB를 변경하지 않는다. 백업 선택을 취소하거나 선택한 백업이 유효하지 않으면 live 설정은 그대로 둔다. 표준 `C:\NetGuard-Agent` 외 설치 경로/재분석 지점은 자동 복구하지 않는다.

노출되었거나 서로 다른 연결키는 중앙 `서버 점검 > 대상 서버 > 연결키`에서 재발급한다. 진행 중인 점검이 있으면 먼저 상태를 확인한다. 발급된 JSON 전체가 아니라 **새 token 값 64자리만** 다음 숨김 입력에 붙여넣는다:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\manage_agent_config.ps1 -SetRemoteKey
```

이 명령은 정상 전체 설정을 읽고 remote_checks.enabled/token만 변경하며 다른 필드는 보존한다. 새 키를 명령행 인수로 받지 않으므로 명령 기록에 남기지 않는다. 백업 복원과 새 키 반영을 한 번에 수행하려면 `-BackupPath '정상백업경로' -SetRemoteKey`를 함께 사용한다. 기존 노출 키는 재사용하지 않는다. 이 도구는 중앙 키를 발급하지 않으며 화면에서 해당 서버에 발급된 새 키만 입력해야 한다.

이후 새 패키지 `update_agent.bat`를 실행한다. 코드 갱신 없이 키만 변경했다면 설치 폴더의 `restart_agent.bat`를 관리자 실행한다. 실행 중인 점검이 없는지 먼저 확인한다. 원격 점검 연결이 갱신된 뒤 새 점검을 요청한다. 관리자/기관 정책에 따른 접근 권한은 우회하지 않는다.

## 검증 기록

v1.2.71: Windows 설치/삭제/설정 테스트 19개 통과. 손상된 JSON·부분 설정·잘못된 루트 타입의 거부, 오류 출력의 비밀값 배제, 정상 백업 선택 복원 및 키 변경 시 장비 식별자·다른 속성 보존을 임시 디렉터리에서 검증했다. 운영 서버의 설정 복구는 수행하지 않았다.

v1.2.70: Windows 도우미/설치/삭제 테스트 16개 통과. 권한 요청은 모의 실행으로 승인 요청 인자·취소·실패·재요청 방지·종료 코드·특수문자 경로를 확인했다. 개발 PC나 고객 서버에서 실제 Agent를 삭제하거나 UAC를 승인하지 않았다.

2026-11-29 검증 결과: 전체 회귀 125개 중 114개 통과, Linux 전용 11개는 별도 환경에서 실행했다. Rocky 8/Python 3.6.8 및 Rocky 9/Python 3.9 설치 테스트 각 19개 통과, 네트워크 차단 컨테이너의 고정 점검 실행·결과 재전송 테스트 통과. Windows 설치 관련 읽기 전용/모의 테스트 12개 통과. 브라우저에서 영향 후보·메뉴·점검 요청/취소/상세·엑셀·장비 삭제/재등록 허용·운영자 권한·모바일 레이아웃을 확인했다.

개발 PC의 격리 PostgreSQL 및 브라우저 샘플에서 API·삭제·복원·업로드 정리·중복 표시를 검증한다. Linux 설치 테스트는 Rocky 컨테이너에서 파일·권한·설정 보존과 실제 Python 수집을 검증하고 systemctl은 모의 실행한다. Windows는 PowerShell 구문·설치 도우미·경로 제한을 검증하며, 고객 OS의 실제 서비스 등록과 재부팅은 운영 반영 후 별도 확인한다. 테스트 통과를 운영 서버 적용 완료로 간주하지 않는다.
