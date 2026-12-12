# Windows 운영 메뉴얼

> **현재 신규 배포 v1.2.76 / 2026-12-12:** [Windows 설치·운영 최신 절차](DEPLOYMENT_v1.2.76.md)를 우선합니다. Python 3.12/PostgreSQL 18, 기존 설치/DB 보호, 단일 worker, 서비스 자동 시작을 반영했습니다. 신규 OS 패키지는 별도 준비하며 설치·기능 테스트는 요청에 따라 생략했습니다. 신규 설치기는 기존 장애 서버의 복구/업데이트에 사용하지 않습니다. 자동 백업 작업은 별도 등록해야 합니다. 아래는 과거 버전 이력입니다.

> **v1.2.75 폐기 유지:** v1.2.76은 v1.2.74 소스를 기준으로 작성했습니다. 이미 폐기 버전을 적용했다면 [복원 절차](SOFTWARE_VERSION_REFRESH_v1.2.75.md)를 확인합니다.

> **현재 v1.2.74 / 2026-11-30:** [HTML 다운로드·RSS 운영](HTML_RSS_UPDATE_v1.2.74.md). `점검` 이력에서 HTML을 다운로드합니다. `보안 업데이트 권고`의 RSS 설정 저장은 재시작 없이 적용되며 저장 실패 시 기존 설정을 유지합니다. NVD/PDF는 종료되었고 기존 NVD 예약 작업은 확인 후 비활성화합니다. 아래 PDF 운영 안내는 과거 이력입니다.

> v1.2.73 / 2026-11-30: [관리 IP 조회·교정 및 PDF 다운로드 운영](IP_PDF_UPDATE_v1.2.73.md). `manage_agent_config.ps1 -ShowStatus`는 키를 출력하지 않습니다. 알려진 License 서버만 `-ReportIP 10.60.8.199`로 교정하고 갱신 후 실제 수신을 확인합니다. 서버 점검의 실행 이력에서 PDF를 받으며 한글 글꼴/ReportLab 누락은 503입니다. [디자인 검토](DESIGN_AUDIT_v1.2.73.md).

> v1.2.69 / 2026-11-29 최신 안내: [Agent 자동 연결키·업데이트·삭제 / 서버 점검 전환](AGENT_LIFECYCLE_GUIDE.md). 중앙 서버를 먼저 갱신합니다. 기존 업로드 보고서는 첫 기동 시 영구 삭제되므로 DB와 보고서 저장소를 먼저 백업하세요. 아래 이전 버전의 수동 연결키·업로드 안내보다 최신 가이드가 우선합니다.

v1.2.68 / 2026-11-27. 설치·파일 갱신은 [업데이트 안내](OPERATIONS_UPDATE_GUIDE.md)를 따른다.

## 중앙 서버

```powershell
Get-Service NetGuard
Get-Content C:\NetGuard\logs\netguard.log -Tail 100 -Wait
```

실제 설치 경로/서비스명이 다르면 변경한다. `netguard.advisories`에서 RSS 수신 건수/오류, `netguard.check_jobs`에서 요청 작업 ID와 결과 저장을 확인한다. `데이터 없음`과 `동기화 실패`를 구분하고 마지막 성공 일자를 확인한다. 자동 RSS는 YAML `advisory_sync_enabled` 설정 후 중앙 서버 재시작으로 반영한다. 인터넷 차단 환경에서는 파일 반입을 사용한다.

## Agent

권한 진단: 관리자 권한 없이 설정/로그를 읽어 액세스 거부가 발생하면 이후 공란/TokenLength=0은 무효한 진단 결과이다. 관리자 PowerShell로 [중단 조건이 포함된 진단 블록](AGENT_LIFECYCLE_GUIDE.md#대기-만료-진단)을 실행한다. 서비스/작업 조회 오류를 숨기지 말고 확인하며 일반 사용자에게 설정 파일 접근 권한을 부여하지 않는다.

v1.2.71 설정 오류: `ConvertFrom-Json` 실패 시 설정 파일을 삭제하거나 부분 remote_checks JSON으로 덮어쓰지 않는다. 새 패키지의 `manage_agent_config.ps1`로 백업 목록을 확인하고 동일 서버의 전체 설정을 복원한다. 연결키 변경은 `-SetRemoteKey` 숨김 입력을 사용한다. [상세 복구 절차](AGENT_LIFECYCLE_GUIDE.md#잘못된-json-설정-복구). 중앙 서버 재시작은 필요 없다.

v1.2.70 삭제 도구: `uninstall_agent.bat` 일반 실행 > UAC 승인 > 관리자 창에서 `REMOVE` 입력. 승인 취소 시 Agent는 그대로 유지한다. v1.2.69의 관리자 권한 오류는 BAT 우클릭 > 관리자 권한으로 실행으로도 해결된다. 새 ZIP의 `agent` 폴더에서 직접 삭제할 수 있으므로 재설치는 불필요하다. 기본 삭제는 설정/로그를 보관한다. [상세 절차](AGENT_LIFECYCLE_GUIDE.md#windows-agent). 이번 핫픽스에 중앙 서버 재시작이나 DB 작업은 필요 없다.

```powershell
Get-Service NetGuardAgent -ErrorAction SilentlyContinue
Get-ScheduledTask -TaskName NetGuardAgent -ErrorAction SilentlyContinue
Get-Content C:\NetGuard-Agent\agent.log -Tail 50 -Wait
```

설치 방식에 따라 서비스 또는 작업 스케줄러 한 가지만 등록된다. Agent만 재시작하려면 관리자 권한으로 `C:\NetGuard-Agent\restart_agent.bat`를 실행한다. 콘솔 창 종료가 수집을 중단시키지 않아야 한다. 원격 점검 중 재시작은 피한다.

원격 점검 연결키는 해당 서버의 `agent_config.json`에만 보관한다. `check_output\<job_id>\runner.log`, `runner-error.log`, CSV를 확인한다. Python 모드 로그는 `remote_check_runner.log`이다. 통신 실패 시 `remote_check_pending.json`을 수동 삭제하지 않는다. 재전송 후 서버 완료 이력이 확인되면 자동 제거된다. 결과에 계정/설정 정보가 포함될 수 있으므로 Agent 디렉터리를 SYSTEM/Administrators로 제한한다.

v1.2.72: `Task state: Running / LastTaskResult: 267009`는 전송 성공이 아니다. 로그 미갱신/읽기 실패는 기동 검증 실패로 반환된다. 설정에 특정 사용자 권한만 있거나 로그 ACL을 읽을 수 없는 경우 [파일 접근 권한 복구](AGENT_LIFECYCLE_GUIDE.md#windows-파일-접근-권한-복구)를 따른다. 기본 SYSTEM 작업만 대상으로 하며 임의 계정 권한 확대, 전체 경로 재귀 소유권 변경, 토큰/로그 삭제는 하지 않는다.

## 일상 점검

- `대기 만료 / Agent did not claim within 15 minutes`: [토큰을 노출하지 않는 설정·서비스·로그 확인 절차](AGENT_LIFECYCLE_GUIDE.md#대기-만료-진단)를 수행한다. 종료 시각은 실제 점검 완료 시각이 아니며, 원인 조치 후 새 작업을 요청한다.

- 원격 작업이 `결과 미확인`이면 로컬 출력과 실행 프로세스를 먼저 확인하고 관리자 판단으로 새 요청한다.
- 서버/날짜 필터로 과거 실행 결과를 조회한다. 시작/완료 시각과 요청 시각을 구별한다.
- 자산목록 XLSX를 열어 장비 수와 IP를 대조한다. 미수집 자산 속성은 공란이다.
- 스위치 링크 이벤트는 연속 2회 상태 확인으로 생성된다. 실제 Flap 여부는 스위치 로그와 대조한다.
- 중앙 DB와 `data/security_reports`를 같은 보존 정책으로 백업한다. 설정/비밀번호를 Git에 올리지 않는다.

재부팅 자동 실행 확인: 서비스는 `Get-CimInstance Win32_Service -Filter "Name='NetGuard'" | Select-Object Name,StartMode,State`, Agent 작업은 `Get-ScheduledTask -TaskName NetGuardAgent | Select-Object -ExpandProperty Triggers`로 시작 트리거를 확인한다. 기존 설치에 따라 서비스명은 달라질 수 있다.
