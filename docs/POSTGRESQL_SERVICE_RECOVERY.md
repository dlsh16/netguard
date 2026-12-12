# PostgreSQL 실행 파일 삭제 상태의 NetGuard 임시 복구

작성일: 2026-12-12. 배포 버전 v1.2.74 유지. 운영 서버에서 직접 실행하거나 복구 완료를 확인한 상태가 아니다.

## 확인된 상태

- 기존 서비스: `postgresql-18.service`, `not-found/active/running`.
- 실행 중인 DB: PostgreSQL 18.4, `/var/lib/pgsql/18/data`, 포트 5432.
- 실행 파일: `/usr/pgsql-18/bin/postgres (deleted)`. 해당 디스크 경로는 존재하지 않는다.
- 현재 설치 파일: `/usr/bin/postgres`, PostgreSQL 18.7.
- 신규 `postgresql.service`는 inactive이며 기본 데이터 경로가 `/var/lib/pgsql/data`로 기존과 다르다.

기존 실행 파일과 서비스 정의는 사라졌으나 프로세스는 아직 동작하는 상태다. 원래 패키지를 누가/어떤 명령으로 제거했는지는 이 출력만으로 알 수 없다. `/proc/<PID>/exe --version`의 경로 경고와 `(deleted)`는 DB 데이터 디렉터리가 삭제됐다는 뜻이 아니다.

**PostgreSQL 중지/재시작, 서버 재부팅, initdb, 데이터 디렉터리 이동/삭제, postgres 실행 파일 심볼릭 링크 생성, 설치 스크립트 재실행을 하지 않는다.** 18.4와 18.7은 같은 메이저 버전이지만 패키지 공급 경로와 TimescaleDB 공유 라이브러리가 다를 수 있다. 단순 서비스명 치환으로 해결하지 않는다.

## 1. 백업 공간 확인

아래 임시 복구는 `/var/tmp` 아래 권한 700의 고유 폴더를 만든다. DB가 크면 덤프에 오래 걸리고 부하가 발생할 수 있다. 충분한 공간이 있는 승인된 로컬 백업 볼륨을 선택한 후 실행한다. `/var/tmp`가 적절하지 않으면 다음 절차의 `mktemp` 경로를 그 볼륨으로 바꾼다. 이 위치는 임시 보관이므로 성공한 백업은 이후 승인된 영구 백업 저장소로 이관한다.

```bash
df -h /var/tmp
sudo -u postgres psql -X -p 5432 -d netguard -c "SELECT pg_size_pretty(pg_database_size('netguard')) AS db_size;"
```

## 2. NetGuard만 임시 기동

확인된 원본 unit의 두 줄에만 적용한다. 실제 서비스 상태/데이터 경로/unit 내용이 달라졌거나 백업이 실패하면 중단한다. 실패 메시지가 있으면 다음 명령을 개별적으로 실행해서 우회하지 않는다. 설정/토큰/DB 덤프는 외부로 공유하지 않는다.

```bash
sudo bash <<'SH'
set -euo pipefail
trap 'echo "STOP: failure on line $LINENO; PostgreSQL was not restarted." >&2' ERR
umask 077
unit=/etc/systemd/system/netguard.service
dbunit=postgresql-18.service
test -f "$unit" && test ! -L "$unit"
test "$(systemctl show "$dbunit" -p LoadState --value)" = not-found
systemctl is-active --quiet "$dbunit"
pid=$(systemctl show "$dbunit" -p MainPID --value)
test "$pid" -gt 1
test "$(head -n 1 /var/lib/pgsql/18/data/postmaster.pid)" = "$pid"
grep -Fxq 'After=network.target postgresql-18.service' "$unit"
grep -Fxq 'Requires=postgresql-18.service' "$unit"
actual=$(sudo -u postgres env PGCONNECT_TIMEOUT=10 psql -X -At -p 5432 -d netguard -v ON_ERROR_STOP=1 -c 'SHOW data_directory;')
test "$actual" = /var/lib/pgsql/18/data
sudo -u postgres psql -X -p 5432 -d netguard -v ON_ERROR_STOP=1 -c 'SELECT (SELECT count(1) FROM devices) AS devices, (SELECT count(1) FROM users) AS users;'
backup=$(mktemp -d /var/tmp/netguard-recovery.XXXXXX)
echo "Backup directory: $backup"
cp -a "$unit" "$backup/netguard.service"
if test -d /etc/systemd/system/netguard.service.d; then
    cp -a /etc/systemd/system/netguard.service.d "$backup/"
fi
cp -a /opt/netguard/config "$backup/config"
sudo -u postgres psql -X -p 5432 -d netguard -v ON_ERROR_STOP=1 -c 'SELECT version(); SHOW data_directory; SHOW port; SHOW shared_preload_libraries; SELECT extname, extversion FROM pg_extension;' > "$backup/db-info.txt"
sudo -u postgres env PGCONNECT_TIMEOUT=10 pg_dump -p 5432 -Fc --lock-wait-timeout=10s -d netguard > "$backup/netguard.dump"
pg_restore --list "$backup/netguard.dump" > "$backup/netguard-toc.txt"
sudo -u postgres env PGCONNECT_TIMEOUT=10 pg_dumpall -p 5432 --globals-only > "$backup/globals.sql"
sed -i -e 's/^After=network.target postgresql-18.service$/After=network.target/' -e '/^Requires=postgresql-18.service$/d' "$unit"
systemctl daemon-reload
deps=$(systemctl show netguard -p Requires -p After -p Wants -p BindsTo -p Requisite)
if printf '%s\n' "$deps" | grep -Fq postgresql-18.service; then
    echo 'STOP: another dependency still refers to the missing unit; check drop-ins.' >&2
    exit 1
fi
systemctl reset-failed netguard
systemctl start netguard
sleep 5
systemctl is-active --quiet netguard
systemctl status netguard --no-pager -l
echo 'TEMPORARY: NetGuard started; PostgreSQL reboot/autostart recovery is still required.'
SH
```

이 작업은 PostgreSQL을 중지/기동하지 않고 NetGuard의 잘못된 DB unit 의존성만 제거한다. 나머지 실행 명령/계정/환경변수/보안 제한과 drop-in은 유지한다. systemd 전체 의존성 무시 옵션은 사용하지 않는다. 성공한 덤프의 목록 확인은 실제 복원 시험을 대체하지 않는다. 별도 검증 환경에서 동일 확장 버전으로 복원 가능한지도 확인해야 한다.

`systemctl start` 후에도 앱 시작이 실패할 수 있다. 아래 로그를 확인하고 비밀번호를 포함한 설정 원문 대신 오류 부분만 전달한다.

```bash
sudo systemctl status netguard --no-pager -l
sudo journalctl -u netguard -n 80 --no-pager
sudo systemctl show postgresql-18.service -p MainPID -p ActiveState -p SubState
sudo -u postgres psql -X -p 5432 -d netguard -c 'SELECT version(); SHOW data_directory;'
```

브라우저/장비 수신까지 확인하기 전에는 완전 복구로 판단하지 않는다. `netguard.service`의 자동 시작 설정 자체는 바꾸지 않지만, **PostgreSQL 자동 기동은 복구되지 않았다. 재부팅 금지 상태가 유지된다.** DB가 별도로 장애 나면 앱도 사용할 수 없다.

## 3. 영구 복구 전 읽기 전용 조사

```bash
sudo -u postgres psql -X -p 5432 -d netguard -c 'SHOW shared_preload_libraries; SELECT extname, extversion FROM pg_extension;'
rpm -qf /usr/bin/postgres
rpm -qa | grep -Ei 'postgresql|timescaledb'
find /usr/pgsql-18/lib /usr/lib64/pgsql /usr/share/pgsql/extension -maxdepth 1 -type f -name '*timescaledb*' -print 2>/dev/null
```

필요 시 `dnf history list`로 변경 트랜잭션을 조회하고 관련 항목만 검토한다. 이력 조회를 이유로 `dnf history undo`, 삭제, 재설치를 자동 수행하지 않는다.

영구 복구는 기존 PGDG 경로의 PostgreSQL 18 및 대응 TimescaleDB 패키지/서비스 정의를 승인된 오프라인 패키지로 복구하거나, 신규 배포판의 PostgreSQL 18.7과 호환 확장을 함께 준비하여 검증 후 전환하는 별도 작업이다. 어느 쪽이든 기존 데이터 디렉터리, 확장 버전/공유 라이브러리, 권한/SELinux, 설정, 백업 복원 가능성을 먼저 검증한다. 동시에 두 postmaster를 같은 데이터 디렉터리로 실행하지 않는다.

이후 승인된 정지 시간에 하나의 올바른 DB 서비스로 전환하고 SQL/장비/사용자 데이터를 확인한다. NetGuard의 `After`/`Requires`에 실제 DB 서비스명을 복원한 후 DB/NetGuard 서비스의 `is-enabled`와 재부팅 기동을 검증한다. 임시 unit 백업에는 잘못된 의존성이 있으므로 그대로 복원하면 원래 오류도 돌아온다.

## 근거 및 검증 범위

- [PostgreSQL 18 마이너 버전 업데이트](https://www.postgresql.org/docs/18/upgrading.html): 같은 메이저 버전 내 저장 형식 호환과 실행 파일 교체 원칙. 이번 서버의 패키지/확장 호환성이 검증됐다는 의미는 아니다.
- [PostgreSQL pg_dump](https://www.postgresql.org/docs/18/app-pgdump.html), [TimescaleDB 논리 백업](https://www.tigerdata.com/docs/deploy/self-hosted/backup-and-restore/logical-backup): DB와 확장 버전을 기록하고 네이티브 도구로 백업한다.
- [systemd 의존성 수정 규칙](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html#Examples): drop-in 빈 의존성으로 기존 Requires/After를 제거할 수 없어 원래 정의를 수정한다.
- 개발 PC에서는 Bash 예제 문법 및 해당 두 줄만 변경하는 fixture를 검증했다. 실제 운영 DB 백업/서비스 기동/TimescaleDB 호환성/재부팅은 아직 검증하지 않았다.
