# Rocky Linux 운영 메뉴얼

<a id="service-home"></a>

## Rocky 10.2 신규 설치 후 NetGuard 기동 실패

v1.2.77에서 PostgreSQL 초기화와 서비스 등록을 마친 뒤 `NetGuard HTTP startup failed`로 중단되면 먼저 아래를 확인한다.

```bash
sudo systemctl show netguard -p ActiveState -p SubState -p Result -p ExecMainStatus -p NRestarts -p ProtectHome
sudo journalctl -u netguard -n 100 --no-pager -o cat
```

**적용 조건:** 로컬 일반 PostgreSQL을 쓰는 신규 설치에서 `asyncpg`의 `PermissionError: [Errno 13] Permission denied: '/home/netguard/.postgresql/postgresql.key'`가 확인된 경우에만 아래를 실행한다. 원격 DB나 별도 클라이언트 인증서를 사용하는 서버에는 적용하지 않는다.

asyncpg는 선택적 키의 존재 여부를 홈 디렉터리에서 확인한다. [systemd ProtectHome](https://man7.org/linux/man-pages/man5/systemd.exec.5.html)으로 격리한 `/home`을 참조하면 키가 없어도 조회가 실패할 수 있다. `ProtectHome=true`와 DB 보안 설정을 유지하고 NetGuard 서비스의 HOME만 변경한다. 키 생성, 권한 완화, 계정 홈 변경, PostgreSQL 재시작, DB 초기화 및 재설치는 필요 없다.

```bash
sudo bash <<'SH'
set -eu
d=/etc/systemd/system/netguard.service.d
mkdir -p "$d"
f="$d/90-netguard-home.conf"
if [ ! -e "$f" ] && [ ! -L "$f" ]; then
    (set -C; printf '%s\n' '[Service]' 'Environment=HOME=/opt/netguard' > "$f")
fi
if [ -L "$f" ] || ! cmp -s "$f" <(printf '%s\n' '[Service]' 'Environment=HOME=/opt/netguard'); then
    echo "[STOP] Check existing drop-in: $f"
    exit 1
fi
systemctl daemon-reload
systemctl reset-failed netguard
systemctl restart netguard
curl --noproxy '*' --retry 12 --retry-delay 2 --retry-connrefused --max-time 5 -fsS http://127.0.0.1:8000/health
echo
systemctl is-active postgresql-18 netguard
systemctl is-enabled postgresql-18 netguard
SH
```

정상 기준은 `"status":"ok"`, 두 서비스 모두 `active`, 자동 시작은 각각 `enabled`이다. 설정만 복구하면 앱 버전은 `1.2.77`로 유지된다. 새 설치본 v1.2.78에는 같은 HOME이 기본 적용되므로 위 파일을 따로 만들 필요가 없다. 실패 시 재설치하지 말고 최신 로그의 마지막 예외를 확인한다. 설정 파일 원문·토큰·개인 키는 공유하지 않는다.

> **2026-12-13 · v1.2.78** | [Rocky 10.2 x86_64 전용 신규 설치 및 운영](ROCKY_10_2.md). 동봉한 로컬 RPM 저장소와 Linux wheel을 사용합니다. 신규 서버에서만 압축 해제 후 `sudo bash scripts/install_rocky.sh`를 실행합니다. 두 서비스의 자동 시작과 실제 측정 시각을 각각 확인합니다. 신규 DB는 PGDG 18.7 일반 PostgreSQL이며 백업과 보존은 별도 운영합니다. 10.2는 지원 종료된 보관판입니다. 기존 운영 DB 패키지 혼재 장애는 [v1.2.76 복구 문서](DEPLOYMENT_v1.2.76.md)를 참조하고 신규 설치기를 실행하지 않습니다. 아래는 과거 버전 이력입니다.

> **v1.2.75 폐기 유지:** v1.2.76은 v1.2.74 소스를 기준으로 작성했습니다. 이미 폐기 버전을 적용했다면 [복원 절차](SOFTWARE_VERSION_REFRESH_v1.2.75.md)를 확인합니다.

> **현재 v1.2.74 / 2026-11-30:** [HTML 다운로드·RSS 운영](HTML_RSS_UPDATE_v1.2.74.md). `점검` 이력에서 HTML을 다운로드합니다. `보안 업데이트 권고`의 RSS 설정 저장은 재시작 없이 적용되며 저장 실패 시 기존 설정을 유지합니다. NVD/PDF는 종료되었고 기존 NVD timer는 확인 후 비활성화합니다. 아래 PDF 운영 안내는 과거 이력입니다.

> v1.2.73 / 2026-11-30: [관리 IP와 PDF 운영](IP_PDF_UPDATE_v1.2.73.md). `169.254` 주소는 차단하며 기존 장비는 확인된 실제 주소로 교정합니다. 점검 PDF는 포함 한글 글꼴과 오프라인 ReportLab이 필요합니다. `netguard.check_pdf` 로그, PDF 항목 수·서버명·실행 시각을 확인합니다. [디자인 검토](DESIGN_AUDIT_v1.2.73.md).

> v1.2.69 / 2026-11-29 최신 안내: [Agent 자동 연결키·업데이트·삭제 / 서버 점검 전환](AGENT_LIFECYCLE_GUIDE.md). 중앙 서버를 먼저 갱신합니다. 기존 업로드 보고서는 첫 기동 시 영구 삭제되므로 DB와 보고서 저장소를 먼저 백업하세요. 아래 이전 버전의 수동 연결키·업로드 안내보다 최신 가이드가 우선합니다.

v1.2.68 / 2026-11-27. 설치·파일 갱신은 [업데이트 안내](OPERATIONS_UPDATE_GUIDE.md)를 따른다.

## 중앙 서버

```bash
sudo systemctl status netguard --no-pager
sudo systemctl is-enabled netguard
sudo journalctl -u netguard -n 100 --no-pager
sudo journalctl -u netguard -f --no-pager | grep --line-buffered -Ei 'advisories|check_jobs|link|error|failed'
```

RSS는 외부 접속이 승인된 경우에만 YAML에서 자동 동기화를 활성화한다. 오류 시 기존 공지를 보존한다. 폐쇄망은 공식 RSS XML 반입 후 마지막 성공 일자를 확인한다. 보고서 저장 경로 `/opt/netguard/data/security_reports`는 netguard 계정 쓰기 가능하며 systemd `ReadWritePaths`에 `/opt/netguard/data`가 포함되어야 한다.

```bash
sudo systemctl show netguard -p ReadWritePaths -p User
sudo -u netguard test -w /opt/netguard/data/security_reports && echo writable
```

## PostgreSQL 서비스 의존성 오류

> **추가 장애 확인:** `plpgsql` 로딩 실패로 Agent 데이터 저장이 실패한다. 실행 DB는 PGDG 경로의 18.4, 디스크는 배포판 18.7이며 TimescaleDB 등록 2.27.0/패키지 2.32.3이 혼재한다. 이전 의존성 제거/임시 기동 절차는 보류하고 [백업·DB 패키지 복구](POSTGRESQL_SERVICE_RECOVERY.md)를 먼저 따른다. PostgreSQL 재시작/재부팅/임의 확장 갱신은 하지 않는다.

`Failed to start netguard.service: Unit postgresql-18.service not found`는 NetGuard의 systemd 의존 서비스 정의를 찾지 못한 오류다. DB 인증 실패나 장비 데이터 삭제를 의미하지 않는다. 설치 예제는 PGDG PostgreSQL 18 신규 설치를 전제로 하므로 기존 운영 서버에 그대로 덮어쓰지 않는다.

먼저 읽기 전용으로 확인한다. 설정 파일의 DB 비밀번호는 공유하지 않는다.

```bash
sudo systemctl list-unit-files 'postgresql*.service' --no-pager
sudo systemctl list-units --all 'postgresql*.service' --no-pager
sudo systemctl show netguard -p FragmentPath -p DropInPaths -p Requires -p After
sudo systemctl show postgresql-18.service postgresql.service --no-pager \
  -p Id -p LoadState -p ActiveState -p SubState -p MainPID -p FragmentPath -p ExecStart
sudo systemctl cat postgresql.service --no-pager
sudo -u postgres psql -X -d netguard -c 'SELECT version(); SHOW data_directory; SHOW port;'
sudo -u postgres psql -X -d netguard -c 'SELECT (SELECT count(1) FROM devices) AS devices, (SELECT count(1) FROM users) AS users;'
```

`not-found active running`은 정의 파일 로드 상태와 실행 상태가 다른 경우다. DB 프로세스가 살아 있을 수 있으므로 PostgreSQL 중지/재시작, 서버 재부팅, 설치 스크립트 재실행, initdb, 임의의 서비스 별칭 생성을 하지 않는다. `active`만으로 DB가 정상 응답한다고 판단하지 않고 SQL 접속으로 확인한다. [systemctl 상태 정의](https://www.freedesktop.org/software/systemd/man/latest/systemctl.html).

2026-12-12 운영 조회: `postgresql-18.service`는 `not-found/active/running`, 실제 SQL 서버는 PostgreSQL 18.4, 데이터는 `/var/lib/pgsql/18/data`, 포트는 5432였다. 설치된 `postgresql.service`는 inactive이고 `/usr/bin/postgres`, `PGDATA=/var/lib/pgsql/data`를 가리켰다. 둘은 같은 DB 구성이라고 간주할 수 없다. 이 경로를 다른 서버에 그대로 적용하지 않는다.

1. 실행 중인 서비스의 MainPID로 `/proc/<PID>/exe`를 읽어 실제 바이너리를 확인한다. 삭제된 바이너리이면 `(deleted)`가 표시될 수 있다. PID는 매번 조회하며 이전 값을 재사용하지 않는다.
2. 실행 바이너리/패키지와 데이터 디렉터리에 맞는 원래 서비스 정의를 백업 또는 승인된 패키지에서 복원한다. PostgreSQL 메이저 버전과 TimescaleDB 등 확장 경로도 확인한다. 이름만 `postgresql.service`로 바꾸거나 새 데이터 디렉터리를 초기화하지 않는다.
3. NetGuard unit 수정이 필요한 경우 원본과 drop-in을 백업하고, 잘못된 의존성을 정의한 파일에서 해당 서비스명만 교정한다. `ExecStart`, 환경변수, `ReadWritePaths` 등 기존 설정은 보존한다.
4. `Requires=`/`After=` 의존성은 drop-in에 빈 값을 추가해 제거할 수 없다. 원래 정의를 수정해야 하며 `systemctl show netguard -p Requires -p After`로 최종 상태를 검증한다. [systemd 의존성 수정 규칙](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html#Examples).
5. 검증된 정의를 적용한 뒤 `daemon-reload`, NetGuard 시작 및 로그/장비 수신 확인을 진행한다. DB 재시작과 자동 기동 복원은 백업·동일 클러스터 검증 후 별도 작업으로 수행한다.

위 내용은 진단 절차이며 운영 서비스가 복원되었다는 의미가 아니다. SQL 집계 오류가 발생하면 `count(*)`의 별표 누락 여부를 확인한다. 위 예제는 복사 과정의 별표 누락을 피하기 위해 `count(1)`을 사용한다.

## Agent

```bash
sudo systemctl status netguard-agent --no-pager
sudo systemctl is-enabled netguard-agent
sudo journalctl -u netguard-agent -n 80 --no-pager
sudo tail -n 50 /opt/netguard-agent/agent.log
sudo systemctl restart netguard-agent
```

Agent 본체는 ngagent 계정이다. 원격 점검은 root 소유 allowlist wrapper로만 승격하며 전체 sudo 권한을 주지 않는다. `sudo -l -U ngagent`, `sudo visudo -cf /etc/sudoers.d/netguard-checks`로 허용 범위를 점검한다. wrapper/점검 스크립트가 ngagent 쓰기 가능하면 안 된다.

점검 결과는 `/var/lib/netguard-checks/<job_id>/`, 전송 대기 상태는 `/opt/netguard-agent/remote_check_pending.json`, 실행 로그는 `/opt/netguard-agent/remote_check_runner.log`이다. 수집 로그는 계속 갱신되면서 점검이 별도로 수행되어야 한다. 대기 파일은 결과 재전송에 사용하므로 임의 삭제하지 않는다. 최대 실행 시간 30분, 서버에서 결과 미수신 판정 45분이다.

## 일상 점검 및 백업

- `queued` 15분 만료는 Agent 연결/연결키/방화벽을 확인한다. HTTP 403은 연결키를 확인하며 실제 키를 로그나 채팅으로 전달하지 않는다.
- `failed`는 작업 결과 상세와 로컬 runner 로그 확인. `unknown`은 자동 재실행하지 않으므로 실제 프로세스 종료와 보고서를 확인한 뒤 새 요청한다.
- 중앙 PostgreSQL과 `data/security_reports`, Agent 출력물을 승인된 보존 정책에 따라 백업한다. 실제 결과 파일 삭제 전에 서버 다운로드와 백업을 검증한다.
- 링크 Down은 ifAdminStatus=Up, 유효한 ifOperStatus=Down을 연속 2회 확인한 경우다. 장비 시간/서버 시간과 스위치 로그를 대조한다. 수집 실패를 물리 링크 Down으로 단정하지 않는다.
- 자동 시작은 `systemctl is-enabled netguard netguard-agent`로 확인한다. 두 서비스는 서로 다른 서버에 설치되는 경우가 일반적이므로 각 서버에서 해당 서비스만 조회한다.
