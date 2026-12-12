# NetGuard v1.2.76 신규 설치 및 운영 복구

작성일: 2026-12-12 (한국 시간). v1.2.75는 폐기 유지, v1.2.74 소스 기준 설치 도구 보강. Agent 수집 기능과 HTML/RSS 화면은 변경하지 않았다.

**사용자 요청으로 설치·기능·복원 테스트를 생략했다.** 소스 검토와 파일 해시/ZIP 무결성 확인만 수행했다. 운영 서버에 직접 적용한 상태가 아니다. 실행 중 백업, 조건 확인, 오류 중단, 기동 확인은 유지한다.

## 1. 기존 운영 서버 복구

가장 안정적인 즉시 복구를 우선하여 **운영자가 RPM transaction 검사를 통과한 PGDG PostgreSQL 18.4 + TimescaleDB 2.27.0의 원래 경로를 복원**한다. PGDG/AppStream 혼재와 라이브러리 누락을 해결하는 임시 원상복구이며, 신버전 운영이 불가능하다는 의미가 아니다. PostgreSQL 마이너 버전의 데이터 형식은 호환되지만 공급원·서비스·라이브러리를 통일해야 한다. TimescaleDB 확장 업그레이드는 별도 점검 창에서 수행한다. [PostgreSQL 공식 문서](https://www.postgresql.org/docs/18/upgrading.html), [TimescaleDB 공식 문서](https://www.tigerdata.com/docs/deploy/self-hosted/upgrades/minor-upgrade).

`scripts/recover_postgresql_pgdg.sh` 파일만 운영 서버의 `/var/tmp/recover_postgresql_pgdg.sh`로 반입하여 실행한다. **운영 서버에 신규 설치기를 실행하거나 ZIP 전체를 덮어쓰지 않는다.**

```bash
sudo bash /var/tmp/recover_postgresql_pgdg.sh --apply
```

기본 경로: PG RPM은 `/opt/netguard-recovery/check.xNNDgF/PostgreSQL-18.4-2PGDG-rhel10.2-review`, TimescaleDB RPM은 `/opt/offline_packages/rpm`, 이전 백업은 `/var/tmp/netguard-db-backup.oaWs9G`, PGDATA는 `/var/lib/pgsql/18/data`, DB/포트는 netguard/5432이다. PG RPM 경로만 다르면 `--apply` 다음 인자로 정확한 디렉터리를 지정한다.

실행 순서: 해시·백업·실행 버전 확인 → NetGuard 중지 → 최신 논리 백업 → DB 정상 중지 → 확인된 6개 RPM 복원 → 라이브러리/서비스 경로 확인 → DB 기동 → 장비·사용자 건수 및 PL/pgSQL/Timescale 로딩 확인 → NetGuard 기동. `initdb`, 데이터 삭제, 비밀번호 초기화, `ALTER EXTENSION`은 수행하지 않는다. 기록과 새 백업은 root 전용 `/var/tmp/netguard-recovery.*`에 보관한다.

실패 시 자동 삭제/강제 종료/롤백하지 않는다. `[FAILED]` 단계와 로그를 확인하고 임의 재부팅·재설치·반복 downgrade를 하지 않는다. 기존 백업 생성은 확인됐으나 **복원 시험과 일관된 스냅샷은 미확인**이다. 성공 후 백업을 승인된 별도 저장소로 보호하여 이관한다. 덤프/globals.sql/config 원문은 공유하지 않는다. Timescale RPM 2개는 공식 SHA256 일치이며 서명이 확인되었다는 의미는 아니다. PG RPM 4개는 이전 조회에서 서명 OK를 확인했다. 보안 정책이 설치를 거부하면 서명 검증을 끄지 말고 중단한다.

복구 후 운영 확인:

```bash
sudo systemctl status postgresql-18 netguard --no-pager -l
sudo journalctl -u netguard --since '5 minutes ago' --no-pager
sudo -u postgres /usr/pgsql-18/bin/psql -X -d netguard -c 'SELECT max(time) AS latest_metric FROM metrics;'
```

HTTP health 성공만으로 Agent 전체 정상 수집을 판단하지 않는다. 새 metrics와 화면 수신 시각을 확인한다. Timescale 캐시 크기 경고는 이번 라이브러리 누락과 별개로 조정한다. 복구 후 지원되는 최신 버전으로 계획된 보안 업데이트를 진행하며 구버전을 영구 고정하지 않는다.

## 2. 신규 ZIP 구성

파일: **20261212_NetGuard_v1.2.76.zip**

- 중앙 서버/웹, 기존 Agent, 설치·복구 스크립트, systemd unit, 설치·운영 문서, config.example.yaml.
- `offline/python312-windows`, `offline/python312-linux`: Python 3.12 x64 wheel, SHA256, requirements-lock.txt.
- release-manifest.json: Git revision, 파일별 SHA256, 테스트 미실시 기록.
- 실제 config/Agent 연결키/DB dump/로그/수집 데이터/NVD 캐시는 제외.

**OS 필수 구성 요소는 별도:** PostgreSQL EXE/RPM 및 OS 전이 의존성, Python 런타임 EXE/RPM, Windows NSSM 실행파일. 신규 OS의 정확한 버전이 미확인이라 다른 OS용 파일을 임의로 묶지 않았다. 이 ZIP은 OS까지 설치하는 완전 독립 설치 매체가 아니다. 기존 운영 복구용 구버전 RPM을 신규 설치에 사용하지 않는다. 기존 서버 데이터·계정의 이전은 별도 DB 이관이며 신규 설치가 자동 복제하지 않는다.

## 3. Rocky Linux 신규 설치

코드 대상: Rocky 9/10 x86_64, Python 3.12, PostgreSQL 18 **PGDG**. 실제 설치 테스트 미실시. Rocky 8은 이번 중앙 서버 신규 설치기에서 차단하며 Agent 지원 범위와 구분한다.

승인된 Python 3.12와 동일 공급원의 PGDG 18 server/client/libs/contrib 패키지를 준비한다. 최신 보안 마이너 버전 사용이 가능하다. AppStream/PGDG를 혼합하지 않는다. 인터넷 가능한 **동일 Rocky VERSION_ID/아키텍처** PC에 승인된 PGDG 저장소와 DNF download 플러그인을 준비한 후:

```bash
bash scripts/collect_packages_rocky.sh /var/tmp/netguard-offline-new
```

생성 디렉터리와 승인된 RPM 서명키를 반입한다. PostgreSQL 미설치 신규 서버에만 다음 사전 설치기를 사용할 수 있다. 정확한 OS 일치와 파일/서명 확인 후 외부 저장소 없이 설치한다. 기존 PostgreSQL 패키지/데이터가 있으면 중단한다.

```bash
sudo bash scripts/install_prerequisites_rocky.sh /반입경로/netguard-offline-new
```

ZIP은 `/opt/netguard`가 아닌 별도 경로에 해제한다. 런타임 준비가 끝나면:

```bash
cd /var/tmp/20261212_NetGuard_v1.2.76
sudo bash scripts/install_rocky.sh
```

관리자 비밀번호를 두 번 입력한다(12자 이상). DB 비밀번호/JWT는 난수로 생성한다. `/opt/netguard`나 NetGuard DB/role이 이미 있으면 덮어쓰지 않고 중단한다. **빈 신규 PGDATA에만 initdb**를 수행한다. PGDATA는 `/var/lib/pgsql/18/data`이며 기존 클러스터 설정은 임의 교체하지 않는다. 기존 클러스터를 재사용하려면 localhost 비밀번호 인증 등 사전 준비가 필요하다.

netguard 계정, worker 1개, postgresql-18/netguard 자동 시작을 설정한다. ProtectSystem=strict를 유지하고 config/data/logs만 쓰기 허용한다. hostname/timezone/SELinux/방화벽을 임의 변경하지 않는다.

## 4. Windows 신규 설치

코드 대상: Windows x64, PowerShell 5.1 이상, Python 3.12 x64, PostgreSQL 18 x64, 승인된 NSSM x64. 실제 설치 테스트 미실시. Python은 서비스 계정이 접근할 수 있는 전체 사용자 경로에 설치한다.

승인된 Python/PostgreSQL 설치 파일을 먼저 설치하고 실제 PostgreSQL 서비스명과 postgres 암호를 확인한다. NSSM 경로를 지정하여 **관리자 PowerShell**에서 실행한다.

```powershell
Set-Location 'C:\Deploy\20261212_NetGuard_v1.2.76'
& '.\scripts\install_windows.ps1' `
  -Python 'C:\Program Files\Python312\python.exe' `
  -PgBin 'C:\Program Files\PostgreSQL\18\bin' `
  -PgService 'postgresql-x64-18' `
  -Nssm 'C:\Approved\nssm.exe'
```

postgres 암호와 새 웹 관리자 암호를 비표시 입력한다. 설치 기본 경로는 C:\NetGuard(`-InstallDir` 지원). 기존 디렉터리/서비스/DB/role이 있으면 중단한다. 기존 DB 비밀번호를 바꾸거나 Timescale DLL을 실행 중 DB에 복사하지 않는다. NetGuard 서비스는 LocalService, 자동 시작, DB 서비스 의존, worker 1개, 실패 재시작/로그 회전으로 구성한다. SYSTEM/Administrators 전체 권한, LocalService 코드 읽기 및 config/data/logs 수정 권한을 부여한다.

## 5. 공통 운영

- 신규 기본은 일반 PostgreSQL이다. 기존 Timescale 클러스터의 변환은 수행하지 않는다. 일반 PostgreSQL에는 Timescale 압축/자동 보존 정책이 적용되지 않으므로 metrics 용량·보존 계획을 따로 운영한다.
- 로그인: admin / 설치 시 지정한 암호. 기존 문서의 기본 암호를 사용하지 않는다.
- 신규 RSS 동기화 기본 OFF. 승인된 외부 HTTPS 연결 후 설정에서 활성화하며 폐쇄망은 RSS 파일 반입을 사용한다.
- Agent/관리 PC → 중앙 서버 TCP 8000을 승인된 출발지만 허용한다. 중앙 서버 → 장비 SNMP UDP 161이 필요하다. DB 5432 외부 개방 및 미사용 UDP 162 자동 개방은 하지 않는다. 운영 HTTPS는 승인된 리버스 프록시로 구성한다.
- 신규 중앙 서버로 연결할 Agent의 server_url/등록을 갱신한다. 기존 identity를 임의 삭제하여 중복 장비를 만들지 않는다.
- **이번 신규 설치기는 자동 백업 작업을 만들지 않는다.** DB 논리 덤프, 역할, config, data(보고서/작업 파일), 서비스 정의를 조직 백업 정책으로 별도 보관한다. 과거 cron/예약 작업이 자동 생성됐다고 판단하지 않는다.
- OS 전체 update 전에 공급원과 확장 조합을 검토한다. 기존 DB 운영 서버에 신규 설치 스크립트를 재실행하지 않는다.

Rocky 운영 조회:

```bash
sudo systemctl is-enabled postgresql-18 netguard
sudo systemctl status netguard --no-pager -l
sudo journalctl -u netguard -n 100 --no-pager
```

Windows 운영 조회:

```powershell
Get-Service NetGuard,postgresql-x64-18
Get-CimInstance Win32_Service -Filter "Name='NetGuard'" | Select-Object Name,StartMode,StartName,State
Get-Content 'C:\NetGuard\logs\service-error.log' -Tail 50
```

`[OK]` 이전 오류는 설치 완료가 아니다. 부분 생성된 DB/설치 디렉터리를 무조건 삭제하지 말고 출력된 실패 단계를 확인한다.
