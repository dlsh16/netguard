# PostgreSQL 패키지 혼재 및 라이브러리 누락 복구

갱신일: 2026-12-12. NetGuard 배포 버전 v1.2.74 유지. 운영 서버에 직접 적용한 상태가 아니다.

> **이전 임시 기동 절차 보류:** 추가 로그에서 `could not access file "plpgsql"`에 의한 Agent 데이터 저장 실패가 확인됐다. 이 문서의 이전판 2번 의존성 제거/기동 블록은 더 이상 실행하지 않는다. 이미 적용했다면 DB 재시작이나 서비스 설정 원복을 반복하지 말고 아래 백업과 패키지 복구를 먼저 진행한다.

## 확인된 상태

| 항목 | 운영 조회 결과 |
|---|---|
| NetGuard | active이지만 Agent metrics INSERT가 UndefinedFileError로 실패 |
| NetGuard 시작 시각 | 2026-12-01 11:52:18 KST. 이번 조치로 새로 기동됐다는 증거가 아님 |
| 기존 DB 서비스 | postgresql-18.service, not-found/active/running |
| 실행 중인 DB | PostgreSQL 18.4, /usr/pgsql-18/bin/postgres (deleted) |
| 실제 데이터 | /var/lib/pgsql/18/data, 포트 5432 |
| 실행 DB 라이브러리 경로 | PKGLIBDIR=/usr/pgsql-18/lib, dynamic_library_path=$libdir |
| 현재 설치된 PostgreSQL | /usr/bin/postgres 18.7, postgresql18-server-18.7-1.el10_3 |
| 현재 PL/pgSQL 파일 | /usr/lib64/pgsql/plpgsql.so. 실행 DB가 찾는 경로와 다름 |
| 현재 등록 DB 확장 | plpgsql 1.0, timescaledb 2.27.0 |
| 설치 TimescaleDB 패키지 | 2.32.3, /usr/lib64/timescaledb-pg18 및 timescaledb-loader-pg18 |
| PostgreSQL 패키지 공급원 | server/private-libs 등은 배포판 빌드, libs는 18.7-1PGDG.rhel10.3 |
| 보관 RPM | PostgreSQL 18.3-1PGDG.rhel10.1, TimescaleDB 2.27.0 |
| 백업 | 사용자 응답: 실패 또는 성공 여부 불명. 유효 백업으로 간주하지 않음 |

`pg_extension`의 버전은 DB 등록 메타데이터다. `plpgsql 1.0` 행이 있어도 해당 공유 라이브러리가 존재하거나 로딩 가능한 것은 아니다. TimescaleDB 패키지 2.32.3만으로 DB 확장까지 갱신됐다고 판단하지 않는다. 현재 실제 로딩된 TimescaleDB 바이너리 버전은 별도 확인 대상이다.

기존 바이너리/서비스/라이브러리가 교체되었으나 이전 프로세스가 계속 실행되는 상태다. 패키지를 변경한 명령/담당자와 트랜잭션은 아직 확인되지 않았다. 프로세스가 active인 것과 조회/저장이 정상인 것은 다르다. 실제 DB 파일 손실이나 손상 여부도 이 로그만으로 단정하지 않는다.

## 금지 사항 및 복구 순서

1. PostgreSQL 중지/재시작, 서버 재부팅, initdb, 데이터 디렉터리 삭제/이동을 하지 않는다.
2. 현재 PostgreSQL 18.3 RPM을 그대로 설치하거나 강제 다운그레이드하지 않는다. 실행 중인 버전은 18.4다.
3. 다른 경로의 plpgsql.so 복사/심볼릭 링크, dynamic_library_path 강제 변경, DROP EXTENSION, 무조건적인 ALTER EXTENSION UPDATE로 우회하지 않는다.
4. dnf/rpm 강제 설치/제거, --nodeps/--force/--allowerasing, dnf history undo를 확인 없이 실행하지 않는다.
5. 먼저 백업 성공 여부를 확정하고 원래 패키지 빌드 및 확장 경로를 확인한다. DB 라이브러리/서비스를 일관되게 복구한 뒤 NetGuard 기능을 검증한다.

이전 서비스 의존성 수정만으로는 현재 DB 저장 오류가 해결되지 않는다. 캐시 크기 경고는 별도 설정 경고이며 이번 plpgsql 파일 로딩 실패의 직접 원인으로 보지 않는다.

## 1. 백업 공간 확인

덤프가 크면 부하와 시간이 발생한다. 충분한 공간이 있는 승인된 볼륨을 선택한다. 아래 /var/tmp가 적절하지 않으면 다음 backup_root를 승인된 볼륨으로 변경한다. 블록은 DB 크기 2배와 1 GiB 여유보다 가용 공간이 작으면 파일 생성 전에 중단한다. 보수적인 사전 검사이며 다른 프로세스의 디스크 사용까지 보장하지 않는다. 임시 폴더에 확보한 백업은 이후 승인된 영구 백업 저장소로 이관한다.

```bash
df -h /var/tmp
sudo -u postgres psql -X -p 5432 -d netguard -c "SELECT pg_size_pretty(pg_database_size('netguard')) AS db_size;"
```

## 2. 백업만 시도

이 블록은 패키지/서비스/DB 구조를 변경하지 않는다. DB 덤프, 역할, 설정, 버전 정보를 권한 700 폴더에 저장한다. DB 비밀번호/역할 해시/덤프는 공유하지 않는다. 백업은 DB에 접속하므로 현재 라이브러리 누락에 의해 실패할 수 있다.

```bash
sudo bash <<'SH'
set -euo pipefail
trap 'echo "[BACKUP FAILED] Stop here; no packages or services were changed." >&2' ERR
umask 077
command -v pg_dump pg_restore pg_dumpall
actual=$(sudo -u postgres env PGCONNECT_TIMEOUT=10 psql -X -At -p 5432 -d netguard -v ON_ERROR_STOP=1 -c 'SHOW data_directory;')
test "$actual" = /var/lib/pgsql/18/data
backup_root=/var/tmp
bytes=$(sudo -u postgres env PGCONNECT_TIMEOUT=10 psql -X -At -p 5432 -d netguard -v ON_ERROR_STOP=1 -c "SELECT pg_database_size('netguard');")
avail=$(df -B1 --output=avail "$backup_root" | tail -n 1)
[[ "$bytes" =~ ^[0-9]+$ ]]
[[ "$avail" =~ ^[[:space:]]*[0-9]+[[:space:]]*$ ]]
if (( avail < bytes * 2 + 1073741824 )); then
    echo '[BACKUP STOP] Insufficient free space. Select an approved backup volume.' >&2
    exit 1
fi
backup=$(mktemp -d "$backup_root/netguard-db-backup.XXXXXX")
echo "Backup directory: $backup"
sudo -u postgres psql -X -p 5432 -d netguard -v ON_ERROR_STOP=1 -c 'SELECT version(); SHOW data_directory; SHOW port; SHOW shared_preload_libraries; SELECT extname, extversion FROM pg_extension;' > "$backup/db-info.txt"
sudo -u postgres env PGCONNECT_TIMEOUT=10 pg_dump -p 5432 -Fc --lock-wait-timeout=10s -d netguard > "$backup/netguard.dump.incomplete"
pg_restore --list "$backup/netguard.dump.incomplete" > "$backup/netguard-toc.txt"
mv -- "$backup/netguard.dump.incomplete" "$backup/netguard.dump"
sudo -u postgres env PGCONNECT_TIMEOUT=10 pg_dumpall -p 5432 --globals-only > "$backup/globals.sql.incomplete"
mv -- "$backup/globals.sql.incomplete" "$backup/globals.sql"
cp -a /opt/netguard/config "$backup/config"
cp -a /etc/systemd/system/netguard.service "$backup/netguard.service"
if test -d /etc/systemd/system/netguard.service.d; then
    cp -a /etc/systemd/system/netguard.service.d "$backup/"
fi
echo "[BACKUP OK] $backup"
SH
```

**[BACKUP OK] 출력과 정상 종료를 함께 확인한다.** 파일이 존재하거나 크기가 0보다 크다는 사실만으로 성공이라 판단하지 않는다. 실패한 .incomplete 파일은 정상 덤프와 구분한다. 목록 확인은 전체 데이터 복원 시험을 대체하지 않는다.

백업 실패 시 오류 원문과 출력된 폴더 경로만 전달하고 다음 패키지 설치로 넘어가지 않는다. 논리 백업이 라이브러리 오류로 막히면 DBA와 물리 백업(pg_basebackup) 또는 DB 일관성이 보장되는 승인된 스냅샷을 검토한다. pg_basebackup은 클러스터 전체를 복사하고 replication 접속 허용, WAL sender, 저장 공간이 필요하므로 이 조건을 확인하기 전 실행/설정 변경하지 않는다. 실행 중인 PGDATA를 단순 cp로 복사한 것은 일관된 백업으로 간주하지 않는다.

## 3. 원본 빌드 및 패키지 확인

괄호 주변 공백 누락과 숨겨진 오류 때문에 이전 find 결과가 비어 있었다. 아래 조회는 괄호를 사용하지 않고 오류를 숨기지 않는다. 이미 전달한 목록은 반복 조회할 필요가 없다.

```bash
sudo -u postgres psql -X -p 5432 -d netguard -c "SELECT name, setting FROM pg_config WHERE name IN ('BINDIR','PKGLIBDIR','SHAREDIR'); SHOW dynamic_library_path;"
rpm -ql postgresql18-server postgresql18-private-libs timescaledb-2-postgresql-18 timescaledb-2-loader-postgresql-18 | grep -E 'plpgsql[.]so$|timescaledb.*[.]so$|timescaledb[.]control$' | while IFS= read -r file; do ls -l -- "$file"; done
sudo find /opt/offline_packages /var/cache/dnf -type f -print | grep -Ei '(postgresql18|timescaledb).*[.]rpm$'
sudo dnf history list
```

관련 설치/교체 트랜잭션 ID를 확인한 뒤 해당 ID의 `dnf history info` 출력에서 제거된 postgresql18-server의 전체 NEVRA를 확인한다. 임의로 마지막 트랜잭션이 DB 변경이라고 가정하지 않는다. 조회만 수행하며 history undo를 실행하지 않는다.

### 확인된 DNF 이력 (2026-12-12)

| ID | 실행 시각 | 명령 / 확인 범위 |
|---|---|---|
| 5 | 2026-05-14 09:15 | PGDG PostgreSQL 18.3 오프라인 RPM localinstall |
| 6 | 2026-05-14 09:15 | TimescaleDB 2.27.0 오프라인 RPM localinstall |
| 9 | 2026-12-04 02:09 | openssl / openssl-libs upgrade |
| 10 | 2026-12-04 02:11 | 전체 update, Altered 542, 경고/오류 출력 표시 |
| 11 | 2026-12-12 15:20 | 전체 update, Altered 60, 경고/오류 출력 표시 |

이 목록은 전체 업데이트 실행 사실만 확인한다. PostgreSQL과 TimescaleDB가 각각 어느 트랜잭션에서 어떤 빌드로 바뀌었는지는 아직 확정하지 않는다. `Action(s)`의 E는 패키지 삭제 작업, `Altered` 뒤 E는 경고/오류 출력 기록이므로 서로 구분한다. EE 표시만으로 전체 트랜잭션 실패나 장애 원인을 단정하지 않는다. [DNF history 명령/표시 정의](https://dnf.readthedocs.io/en/latest/command_ref.html#history-command).

```bash
sudo dnf history info 10
sudo dnf history info 11
```

위 두 명령의 Packages Altered와 경고/오류 상세에서 postgresql18-server/client/libs/private-libs 및 timescaledb 관련 변경 전·후 NEVRA와 공급원을 확인한다. `history undo`는 해당 트랜잭션의 다른 OS 패키지 변경까지 대상으로 하므로 실행하지 않는다. 백업의 `[BACKUP OK]` 또는 실패 원문도 아직 확인되지 않았으므로 패키지 복구 단계로 넘어가지 않는다.

[PGDG 공식 RHEL 10 x86_64 목록](https://download.postgresql.org/pub/repos/yum/18/redhat/rhel-10-x86_64/)에서 2026-12-12 확인한 원본 후보:

- PostgreSQL 18.4-1PGDG.rhel10.1.x86_64 (server/client/libs/contrib).
- PostgreSQL 18.4-2PGDG.rhel10.2.x86_64 (server/client/libs/contrib).

아직 어떤 후보가 원래 설치 빌드였는지 확정하지 않았고 RPM을 다운로드/서명 검증/설치하지 않았다. 인터넷이 허용된 준비 PC에서 조직 승인 후 원본 빌드에 맞는 묶음을 확보하고 서명/체크섬을 검증하여 반입한다. 파일명/버전만 같다고 원본과 동일한 패키지라고 단정하지 않는다. 보관 중인 TimescaleDB 2.27.0 RPM도 패키지 목록/서명/원래 설치 경로를 확인한다.

## 4. 영구 복구 완료 조건

승인된 백업과 변경 계획을 확보한 뒤 하나의 PostgreSQL 패키지 공급 경로와 그에 맞는 TimescaleDB 버전으로 복구한다. 기존 PGDG 실행/확장 파일 복원이 우선 후보이며, 배포판 PostgreSQL로 전환하려면 별도 사전 검증이 필요하다. 현재 운영 서버에서 임의 라이브러리만 섞거나 서버 버전 변경과 확장 업그레이드를 한꺼번에 진행하지 않는다.

- 실제 PGDATA는 /var/lib/pgsql/18/data이며 신규 빈 클러스터를 초기화하지 않는다.
- 새 프로세스에서도 PostgreSQL/PL/pgSQL/TimescaleDB 로딩이 성공해야 한다.
- TimescaleDB 등록 버전/로더/버전별 라이브러리/SQL 스크립트의 일관성을 확인한다. 확장 업그레이드는 백업 후 지원 경로를 검증하는 별도 작업이다.
- 권한/SELinux, DB 서비스 정의, NetGuard Requires/After와 기존 drop-in을 보존/검증한다.
- SELECT 성공뿐 아니라 Agent metrics INSERT 성공과 시간 갱신, 실제 장비/사용자/점검 결과를 확인한다. 실패 기간의 수집 공백은 별도로 확인한다.
- DB/NetGuard 서비스 자동 기동과 승인된 재부팅 검증까지 끝나야 영구 복구다.

## 근거 및 검증 범위

- [PostgreSQL dynamic_library_path](https://www.postgresql.org/docs/18/runtime-config-client.html#GUC-DYNAMIC-LIBRARY-PATH): $libdir는 빌드 시 라이브러리 디렉터리로 치환된다.
- [TimescaleDB 업데이트/설치 경로 문제](https://www.tigerdata.com/docs/deploy/self-hosted/troubleshooting), [논리 백업](https://www.tigerdata.com/docs/deploy/self-hosted/backup-and-restore/logical-backup): DB 등록 버전과 설치 파일을 구분하고 복원 대상의 확장 버전을 확인한다.
- [PostgreSQL pg_dump](https://www.postgresql.org/docs/18/app-pgdump.html), [pg_basebackup](https://www.postgresql.org/docs/18/app-pgbasebackup.html).
- 개발 PC에서는 Bash 예제 문법과 백업 전용 범위를 확인했다. 운영 백업 성공/패키지 복구/재부팅은 아직 검증하지 않았다.
