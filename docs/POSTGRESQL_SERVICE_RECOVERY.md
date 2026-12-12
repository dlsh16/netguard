# PostgreSQL 패키지 혼재 및 라이브러리 누락 복구

갱신일: 2026-12-12. 신규 배포 도구 v1.2.76. 운영 서버에 직접 적용한 상태가 아니다.

> **현재 실행 방향:** 최신 요청은 "가장 안정적인 방법, 테스트 생략, 바로 복구"다. 이미 RPM transaction 검사에 통과한 18.4/2.27.0으로 원래 경로를 우선 복원하는 `scripts/recover_postgresql_pgdg.sh --apply`를 준비했다. [현재 실행 절차](DEPLOYMENT_v1.2.76.md#1-기존-운영-서버-복구)를 따른다. 아래 명령은 조사 이력이며 복구 스크립트와 병행 실행하지 않는다. 18.7/2.32.x 운영은 가능하나 공급원 통일과 확장 upgrade path를 별도 점검 창에서 확인한다. 신규 설치기는 장애 복구에 사용하지 않는다.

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
| 백업 | `[BACKUP OK] /var/tmp/netguard-db-backup.oaWs9G` 확인. 논리 덤프/목록/역할/설정 백업 완료, 실제 복원 시험은 미실시 |
| 접속 가능한 비템플릿 DB | netguard, postgres. postgres DB의 확장은 plpgsql 1.0만 조회됨 |

`pg_extension`의 버전은 DB 등록 메타데이터다. `plpgsql 1.0` 행이 있어도 해당 공유 라이브러리가 존재하거나 로딩 가능한 것은 아니다. TimescaleDB 패키지 2.32.3만으로 DB 확장까지 갱신됐다고 판단하지 않는다. 현재 실제 로딩된 TimescaleDB 바이너리 버전은 별도 확인 대상이다.

기존 바이너리/서비스/라이브러리가 교체되었으나 이전 프로세스가 계속 실행되는 상태다. 패키지 교체는 DNF ID 10/11의 전체 update 이력으로 확인됐다. 프로세스가 active인 것과 조회/저장이 정상인 것은 다르다. 실제 DB 파일 손실이나 손상 여부도 이 로그만으로 단정하지 않는다.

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

### 확인된 백업 결과

운영자가 실행한 블록에서 `[BACKUP OK] /var/tmp/netguard-db-backup.oaWs9G`가 출력됐다. `set -e` 블록에서 pg_dump, pg_restore 목록 확인, 역할/설정 파일 보관 단계가 완료된 것으로 확인한다. 동일 백업을 반복 생성할 필요는 없다. 승인된 영구 백업 저장소에도 보관한다.

`continuous_agg` 순환 외래키 경고는 기록하되 백업 실패와 구분한다. 사용한 명령은 `pg_dump -Fc` 전체 DB 덤프였으며 `--data-only`가 아니었다. 경고를 없애기 위해 운영 DB의 제약조건/트리거를 삭제하거나 비활성화하지 않는다. TimescaleDB 2.27.0 및 호환 PostgreSQL의 별도 검증 환경에서 실제 복원을 시험하기 전에는 복원 보장으로 표현하지 않는다.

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

후속 상세 이력으로 아래 변경을 확인했다. `Action(s)`의 E는 패키지 삭제 작업, `Altered` 뒤 E는 경고/오류 출력 기록이므로 서로 구분한다. 두 트랜잭션의 Return-Code는 Success였지만 ID 11의 TimescaleDB 후처리는 실패했다. 이력 요약의 Success만으로 모든 설치 후처리가 성공했다고 보지 않는다. [DNF history 명령/표시 정의](https://dnf.readthedocs.io/en/latest/command_ref.html#history-command).

```bash
sudo dnf history info 10
sudo dnf history info 11
```

이미 두 상세 이력을 받았으므로 반복 조회할 필요가 없다. `history undo`는 해당 트랜잭션의 다른 OS 패키지 변경까지 대상으로 하므로 실행하지 않는다.

확정된 변경:

- ID 10: postgresql18, postgresql18-server, postgresql18-contrib가 `18.4-2PGDG.rhel10.2`에서 AppStream `18.7-1.el10_3`로 교체됨. postgresql18-private-libs가 추가됨.
- ID 10: postgresql18-libs는 PGDG 공급원을 유지하며 `18.4-2PGDG.rhel10.2`에서 `18.7-1PGDG.rhel10.2`로 변경됨.
- ID 10: TimescaleDB 본체/로더 패키지 `2.27.2`에서 `2.32.2`로 변경됨. **DB 등록 버전 2.27.0과 패키지 버전 2.27.2는 구분한다.**
- ID 11: PGDG libs가 `18.7-1PGDG.rhel10.3`으로 갱신됨. TimescaleDB 본체/로더가 `2.32.3`으로 갱신됐으나 `/usr/pgsql-18/bin/pg_config` 없음으로 두 `%post`가 exit status 1로 실패함.

### 확인된 TimescaleDB 설치 후처리

운영자가 보관 RPM 2.27.0 본체/로더에 대해 `rpm -qpl`과 `rpm -qp --scripts`를 조회했다. RPM 파일 목록에는 `/usr/lib64/timescaledb-pg18/` 및 `/usr/lib64/timescaledb-loader-pg18/`가 표시된다. 이 목록만으로 `/usr/pgsql-18/lib`용 패키지가 아니라고 판단하지 않는다.

두 `%post` 스크립트는 `/usr/pgsql-18/bin/pg_config`가 없으면 종료 코드 1로 실패한다. 존재하면 `--pkglibdir` 및 `--sharedir` 출력 경로에 버전별 라이브러리/로더, 확장 SQL/control 파일을 `install`로 배치한다. 따라서 PGDG pg_config 복구와 TimescaleDB 패키지 후처리의 성공을 함께 검증해야 한다. 출력된 스크립트를 직접 실행하거나 최신 2.32.3 라이브러리를 수동 복사하는 방식으로 우회하지 않는다.

조회 가능한 비템플릿 DB는 netguard/postgres이며 postgres에는 plpgsql 1.0만 등록돼 있다. netguard의 TimescaleDB 등록 버전은 2.27.0이다. 이 조회는 postgres 내부의 사용자 테이블 유무나 전체 클러스터 백업 성공을 보장하지 않는다.

### 확보한 원본 PostgreSQL 검토 자료

원래 PostgreSQL 빌드는 **18.4-2PGDG.rhel10.2.x86_64**로 확정됐다. [PGDG 공식 RHEL 10.2 x86_64 저장소](https://download.postgresql.org/pub/repos/yum/18/redhat/rhel-10.2-x86_64/)에서 client/libs/server/contrib RPM 4개를 개발 PC로 내려받았다.

- 폴더: `E:\SNMP\recovery\PostgreSQL-18.4-2PGDG-rhel10.2-review`
- 검토용 ZIP: `E:\SNMP\recovery\PostgreSQL-18.4-2PGDG-rhel10.2-review.zip`
- 저장소 파일 크기, RPM magic, 내부 파일 목록, SHA-256을 확인했다. server에 원래 경로의 postgres/plpgsql.so/postgresql-18.service, client에 pg_config가 포함돼 있다.
- RPM 서명은 Windows에서 검증하지 않았다. TimescaleDB/전체 의존성/운영 설정/백업/자동 설치 스크립트는 포함하지 않는다. 새로운 NetGuard 배포판이나 장기 운영용 보안 패치 권고가 아닌 장애 복구 검토 자료다.

### 전송 경로 오류와 불완전한 변경 예상 조회 (후속 확인)

처음에는 운영 서버에서 기존 안내 경로로 cd가 실패했다. 개발 PC의 E: 드라이브에 준비한 ZIP은 Linux 서버에 자동 전송되지 않는다. 이후 아래 반입 절차를 완료했으며 실제 경로와 서명 확인 결과는 후속 확인 항목에 기록했다.

운영자가 /opt에서 실행한 DNF 예상 조회는 PostgreSQL RPM을 읽지 못하고 TimescaleDB 2개만 표시한 뒤 `Operation aborted`로 끝났다. 이 명령으로 패키지는 변경되지 않았으나, PostgreSQL을 포함하는 복구 트랜잭션의 검증으로 볼 수 없다. 누락된 로컬 RPM이 있어도 DNF가 나머지 패키지 계산을 계속할 수 있으므로 앞으로는 정확한 파일명 전체를 먼저 확인해야 한다.

**이전 DNF 예상 조회 명령은 보류한다. ZIP 안 README의 DNF 예제보다 이 최신 안내를 우선한다.** 기존 ZIP은 전송 중 혼동을 막기 위해 변경하지 않았으며 SHA-256은 아래 값 그대로다.

보관 TimescaleDB 2.27.0의 `rpm -Kv` 출력은 SHA/MD5 digest OK만 있고 Signature OK가 없었다. 이 결과는 서명 검증 성공이 아니다. 무서명 여부와 공급자 출처/조직 승인 확인이 남아 있다. `rpm -Kv` 종료 코드가 0이거나 digest가 정상이더라도 유효한 서명이 확인됐다고 판단하지 않는다. [RPM 검증 설명](https://rpm.org/docs/4.20.x/man/rpmkeys.8).

### 완료한 반입 및 검증 절차

이 서버에서는 아래 반입이 이미 완료됐다. ZIP 재업로드/압축 해제를 반복하지 말고 다음 후속 확인 단계의 실제 경로를 사용한다.

1. Windows 개발 PC의 `E:\SNMP\recovery\PostgreSQL-18.4-2PGDG-rhel10.2-review.zip`을 사용 중인 승인된 SFTP 도구 또는 반입 절차로 운영 서버 `/var/tmp/`에 업로드한다. 서버에 폴더만 만드는 것으로는 RPM이 생기지 않는다.
2. 서버에서 아래 블록 전체를 실행한다. ZIP 존재/해시를 먼저 확인하고 PGDATA 밖의 새로운 임시 검토 디렉터리에만 압축을 해제한다. 기존 파일을 덮어쓰거나 패키지/서비스를 변경하지 않는다.
3. `[STAGED]` 경로와 RPM 검증 출력을 전달한다. 오류가 있으면 다음 작업으로 넘어가지 않는다. unzip이 없으면 인터넷 설치를 시도하지 말고 누락 사실을 알린다.

```bash
sudo bash <<'SH'
set -euo pipefail
cd /var/tmp
archive=PostgreSQL-18.4-2PGDG-rhel10.2-review.zip
test -f "$archive" || { echo '[STOP] Upload the ZIP to /var/tmp first.'; exit 1; }
printf '%s  %s\n' 'aac2a68cac5c25968868ba5deabdd3b61a2d5902d0d0b1441bb5c994dd259be7' "$archive" | sha256sum -c -
command -v unzip >/dev/null || { echo '[STOP] unzip is not installed.'; exit 1; }
mkdir -p /opt/netguard-recovery
stage=$(mktemp -d /opt/netguard-recovery/check.XXXXXX)
unzip -q "$archive" -d "$stage"
cd "$stage/PostgreSQL-18.4-2PGDG-rhel10.2-review"
pg=(
  postgresql18-18.4-2PGDG.rhel10.2.x86_64.rpm
  postgresql18-libs-18.4-2PGDG.rhel10.2.x86_64.rpm
  postgresql18-server-18.4-2PGDG.rhel10.2.x86_64.rpm
  postgresql18-contrib-18.4-2PGDG.rhel10.2.x86_64.rpm
)
for file in SHA256SUMS.txt "${pg[@]}"; do
    test -f "$file" || { echo "[STOP] Missing file: $file"; exit 1; }
done
sha256sum -c SHA256SUMS.txt
printf '\n[STAGED] %s\n' "$PWD"
LC_ALL=C rpm -Kv "${pg[@]}"
SH
```

`NOKEY`, `BAD`, 서명 없음, 해시 불일치이면 설치 단계로 넘어가지 않는다. 임의 키 import나 `--nogpgcheck`로 우회하지 않는다. SHA 검증은 전송 무결성 확인이며 서명/승인된 PGDG 키 검증을 대체하지 않는다. 위 블록에는 DNF 실행이 없다. 이후에는 PostgreSQL 4개 및 TimescaleDB 2개의 정확한 경로/검증 결과를 모두 확인한 뒤 변경 예상 조회를 새로 준비한다.

최종 설치 전에는 private-libs/다른 프로그램과의 의존성 및 파일 충돌, 패키지 스크립트의 서비스 중지 영향, 복원 시험과 점검 시간을 확인한다. 의존성 계산 성공만으로 설치 후처리나 DB 복구까지 검증된 것은 아니다.

### 후속 확인: PostgreSQL 서명 통과 및 서비스 스크립트

- 운영 반입 경로: `/opt/netguard-recovery/check.xNNDgF/PostgreSQL-18.4-2PGDG-rhel10.2-review`.
- ZIP 및 RPM 4개 SHA-256 검사 모두 OK. RPM 4개 모두 `Header V4 RSA/SHA256 Signature, key ID 08b40d20: OK`가 출력됐다. 이는 해당 서버에 등록된 키를 이용한 서명 검증 결과이며 짧은 키 ID 자체가 독립적인 공급자 신원 검증은 아니다.
- 현재 설치된 AppStream server의 postuninstall에는 `mark-restart-system-units postgresql.service` 호출이 있다. PGDG 후보 패키지의 preuninstall/postuninstall에는 `postgresql-18.service` stop/try-restart 호출이 있다.
- **후보 RPM의 제거 스크립트는 그 후보를 설치하는 즉시 실행되는 스크립트가 아니다.** 조회 결과만으로 이번 변경이 실행 중인 DB를 반드시 재시작한다거나 절대 재시작하지 않는다고 단정하지 않는다. 서비스 helper/트리거, 실제 트랜잭션과 작업 시간을 함께 검토한다. 조회 시 스크립트는 실행하지 않았다.

TimescaleDB 공급자 저장소의 공개 SHA-256을 확인했으며 후속 운영 출력에서 보관 RPM 2개 모두 일치했다. 이는 공급자 공개 체크섬 대조 완료이며 RPM 서명이 추가되거나 검증된 것은 아니다.

| 후보 파일 | 공급자 공개 SHA-256 |
|---|---|
| [timescaledb-2-postgresql-18-2.27.0-0.el10.x86_64.rpm](https://packagecloud.io/timescale/timescaledb/packages/el/10/timescaledb-2-postgresql-18-2.27.0-0.el10.x86_64.rpm) | `5be19c958da8e34d77958365451b83b214cbcebae7351f1c098d7b513f23bd23` |
| [timescaledb-2-loader-postgresql-18-2.27.0-0.el10.x86_64.rpm](https://packagecloud.io/timescale/timescaledb/packages/el/10/timescaledb-2-loader-postgresql-18-2.27.0-0.el10.x86_64.rpm) | `7c8a0f913b16f4b878d0529db37bf9c24ffc37b1cbcd4a2ec6b79d1bba666509` |

### 완료한 전체 6개 패키지 변경 예상 조회

아래는 운영 서버용 사전 조회다. 정확한 6개 파일이 모두 존재하고 체크섬이 일치해야 DNF까지 진행한다. `--assumeno` 및 `localpkg_gpgcheck=1`을 유지하며 설치/제거를 수행하지 않는다. TimescaleDB 공개 체크섬 대조는 서명 검증 성공으로 바꿔 기록하지 않으며 설치 정책 예외를 승인하는 것도 아니다. `--nogpgcheck`, `-y`, `--allowerasing`, 강제 설치 옵션을 추가하지 않는다.

```bash
sudo bash <<'SH'
set -euo pipefail
dir=/opt/netguard-recovery/check.xNNDgF/PostgreSQL-18.4-2PGDG-rhel10.2-review
pg=(
  "$dir/postgresql18-18.4-2PGDG.rhel10.2.x86_64.rpm"
  "$dir/postgresql18-libs-18.4-2PGDG.rhel10.2.x86_64.rpm"
  "$dir/postgresql18-server-18.4-2PGDG.rhel10.2.x86_64.rpm"
  "$dir/postgresql18-contrib-18.4-2PGDG.rhel10.2.x86_64.rpm"
)
ts=(
  /opt/offline_packages/rpm/timescaledb-2-postgresql-18-2.27.0-0.el10.x86_64.rpm
  /opt/offline_packages/rpm/timescaledb-2-loader-postgresql-18-2.27.0-0.el10.x86_64.rpm
)
for file in "$dir/SHA256SUMS.txt" "${pg[@]}" "${ts[@]}"; do
    test -f "$file" && test -r "$file" || { echo "[STOP] Missing/unreadable: $file"; exit 1; }
done
cd "$dir"
sha256sum -c SHA256SUMS.txt
printf '%s  %s\n' \
  '5be19c958da8e34d77958365451b83b214cbcebae7351f1c098d7b513f23bd23' "${ts[0]}" \
  '7c8a0f913b16f4b878d0529db37bf9c24ffc37b1cbcd4a2ec6b79d1bba666509' "${ts[1]}" | sha256sum -c -
echo '[PREVIEW ONLY] No package transaction will be applied.'
dnf --disablerepo='*' --assumeno --setopt=localpkg_gpgcheck=1 downgrade "${pg[@]}" "${ts[@]}"
SH
```

체크섬이 일치하지 않으면 해당 단계에서 중단한다.
`Operation aborted`는 예상되는 비적용 결과이며 종료 코드가 0이 아니어도 임의로 재실행/강제하지 않는다. 6개 후보가 모두 예상 목록에 반영되는지, 추가 삭제/교체/의존성 문제가 있는지 출력 전체를 검토한다. 파일 누락, 2개만 표시, 서명/의존성 오류가 있으면 완전한 검토로 인정하지 않는다. 이 결과가 정상이어도 설치 승인이 아니며 DB/NetGuard 재시작은 계속 보류한다.

### 확인된 DNF 결과와 현재 점검 시간

2026-12-12 운영자가 전달한 출력에서 PostgreSQL 4개 및 TimescaleDB 2개 체크섬이 모두 OK였고 DNF 의존성 계산이 완료됐다. 변경 예상은 PostgreSQL 4개를 18.4-2PGDG.rhel10.2, TimescaleDB 본체/로더를 2.27.0-0.el10으로 내리는 **Downgrade 6 Packages, Total size 11 M**뿐이다. 추가 설치/삭제는 해당 예상 목록에 없었다. `Operation aborted`로 종료하여 이 명령으로 패키지를 적용하지 않았다.

이는 의존성 계산 결과이지 RPM 파일 충돌 검사, 설치 후처리, PL/pgSQL 로딩, DB 복원 시험 또는 실제 복구 완료가 아니다. 특히 DNF `--assumeno` 결과로 TimescaleDB RPM 서명 검증까지 통과했다고 보지 않는다.

운영자는 점검 가능 시간 질문에 "지금"이라고 답했다. 이는 지금 점검할 수 있다는 응답으로 기록하며, 별도 서버 복원 시험/일관성 보장 스냅샷 확보 여부까지 확인된 것으로 해석하지 않는다. 현재 복구 대비 증거는 `/var/tmp/netguard-db-backup.oaWs9G`의 논리 백업 생성 완료이고 실제 복원은 미검증이다.

### 완료한 구버전 후보 RPM 파일 충돌 검사

[RPM의 --test](https://rpm.org/docs/4.20.x/man/rpm.8)는 설치하지 않고 충돌 가능성을 검사한다. 아래 블록은 정확한 6개 파일과 해시를 재확인한 후 `rpm --test --upgrade --oldpackage`만 실행한다. `--test`를 제거하지 않으며 `--force`, `--replacefiles`, `--nodeps`, `--nosignature`를 추가하지 않는다. 설치 스크립트나 DB 정상 동작을 검증하는 시험은 아니다.

```bash
sudo bash <<'SH'
set -euo pipefail
dir=/opt/netguard-recovery/check.xNNDgF/PostgreSQL-18.4-2PGDG-rhel10.2-review
pg=(
  "$dir/postgresql18-18.4-2PGDG.rhel10.2.x86_64.rpm"
  "$dir/postgresql18-libs-18.4-2PGDG.rhel10.2.x86_64.rpm"
  "$dir/postgresql18-server-18.4-2PGDG.rhel10.2.x86_64.rpm"
  "$dir/postgresql18-contrib-18.4-2PGDG.rhel10.2.x86_64.rpm"
)
ts=(
  /opt/offline_packages/rpm/timescaledb-2-postgresql-18-2.27.0-0.el10.x86_64.rpm
  /opt/offline_packages/rpm/timescaledb-2-loader-postgresql-18-2.27.0-0.el10.x86_64.rpm
)
for file in "$dir/SHA256SUMS.txt" "${pg[@]}" "${ts[@]}"; do
    test -f "$file" && test -r "$file" || { echo "[STOP] Missing/unreadable: $file"; exit 1; }
done
cd "$dir"
sha256sum -c SHA256SUMS.txt
printf '%s  %s\n' \
  '5be19c958da8e34d77958365451b83b214cbcebae7351f1c098d7b513f23bd23' "${ts[0]}" \
  '7c8a0f913b16f4b878d0529db37bf9c24ffc37b1cbcd4a2ec6b79d1bba666509' "${ts[1]}" | sha256sum -c -
LC_ALL=C rpm --test --upgrade --oldpackage --verbose "${pg[@]}" "${ts[@]}"
echo '[RPM TEST OK] No package changes applied.'
SH
```

`[RPM TEST OK]`는 RPM 테스트가 종료 코드 0으로 끝난 경우만 출력한다. 오류가 있으면 강제 옵션을 붙이지 말고 출력 전체를 보관한다. 통과하더라도 자동으로 설치하지 않으며 복구 대비책, 무서명 패키지의 조직 승인/검증 정책, 서비스 중단·재기동 순서를 포함한 실제 적용 계획은 별도 확정한다. 현재 단계에는 서비스 중지/재시작, 패키지 적용, DB 구조 변경 명령이 없다.

후속 출력에서 모든 체크섬 검사와 RPM 테스트가 성공하고 `[RPM TEST OK] No package changes applied.`가 표시됐다. 이는 18.4 / 2.27.0 후보 6개에 대한 검사 완료이며 아직 실제 설치는 하지 않았다. 운영자는 이후 즉시 복구를 요청했으나 곧이어 업데이트 버전으로 운영 가능한지 질문하여 구버전 실제 적용은 진행하지 않았다.

## 4. 업데이트 버전 유지안

### 가능 여부와 장애 원인

업데이트 버전으로 운영할 수 있다. 기존 구버전안은 장애 이전 빌드/확장 버전으로 되돌리는 임시 복구 후보였으며, 신버전이 NetGuard와 비호환이라고 판정한 결과가 아니다. 현재 확인된 직접 문제는 PGDG 실행 프로세스와 AppStream 설치 파일의 경로/서비스 혼재, TimescaleDB 패키지 후처리 실패, DB 등록 확장 버전과 디스크 패키지 버전의 불일치다.

PostgreSQL 18.4에서 18.7로의 변경은 동일 major 18의 minor 업데이트다. PostgreSQL 공식 문서는 같은 major 내 저장 형식의 호환성을 설명한다. 따라서 PostgreSQL 자체의 버전 변경 때문에 initdb나 pg_upgrade가 필요한 상황은 아니다. 다만 확장 모듈 호환성과 패키지 공급원 전환까지 자동 검증되는 것은 아니다. [PostgreSQL 업데이트 문서](https://www.postgresql.org/docs/18/upgrading.html).

TimescaleDB 공식 지원표는 2.32.x와 PostgreSQL 18 조합을 지원한다. 이는 운영 DB의 2.27.0에서 2.32.3으로 즉시 직행할 수 있다는 검증을 대신하지 않는다. 해당 릴리스 주의사항과 실제 제공되는 확장 SQL 업그레이드 경로를 확인해야 한다. [TimescaleDB 지원표/업데이트 절차](https://www.tigerdata.com/docs/deploy/self-hosted/upgrades/minor-upgrade).

### 권장 후보와 남은 확인

1. PostgreSQL은 18.7을 유지하되 client/libs/server/contrib를 하나의 PGDG 빌드로 통일하는 후보를 우선 검토한다. [공식 RHEL 10.3 x86_64 저장소](https://download.postgresql.org/pub/repos/yum/18/redhat/rhel-10.3-x86_64/)에서 네 패키지의 `18.7-1PGDG.rhel10.3` 존재를 확인했다. 아직 신규 RPM 묶음을 내려받거나 운영 서명/의존성/파일 충돌 검사를 수행하지 않았다.
2. 원래 서비스명 `postgresql-18.service`와 데이터 경로 `/var/lib/pgsql/18/data`를 보존하는 구성을 우선한다. 배포판 기본 경로 `/var/lib/pgsql/data`에 새 클러스터를 만들지 않는다. PGDG 18.7 후보 패키지의 실제 파일/서비스 정의를 확인한 뒤 적용을 결정한다.
3. TimescaleDB는 현재 설치된 2.32.3을 목표 후보로 검토하되, PGDG 경로의 로더/라이브러리/확장 SQL 배치와 DB별 업그레이드 경로를 함께 확인한다. 패키지만 재설치한다고 DB 등록 버전 2.27.0이 자동으로 갱신되지는 않는다. 복구 파일 및 지원 경로 확인 전에 ALTER EXTENSION을 실행하지 않는다.
4. 새 조합은 앞서 검사한 구버전 6개와 다른 트랜잭션이다. 별도 체크섬/서명, 의존성 계산, RPM 테스트, 점검 시간과 백업 복구 대비를 확인해야 한다. 기존 테스트 통과 결과를 신버전 조합에 적용하지 않는다.
5. 복구 후에는 PostgreSQL 패키지가 AppStream/PGDG 사이에서 의도치 않게 교체되지 않도록 저장소별 패키지 선택 정책을 검토한다. 전체 DNF 이력 되돌리기나 다른 OS/OpenSSL 보안 업데이트의 일괄 취소를 하지 않는다.

이 항목은 운영 가능성과 권장 구성의 설명이며 업데이트 적용 완료를 의미하지 않는다. 현재 추가 패키지 설치/서비스 중지/DB 구조 변경은 없고 NetGuard 애플리케이션 버전은 v1.2.74 그대로다.

## 5. 영구 복구 완료 조건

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
- 개발 PC에서는 Bash 예제 문법, 검토용 RPM의 파일 목록과 해시를 확인했다. 운영자의 출력으로 백업 생성, 구버전 후보 PostgreSQL RPM 서명, TimescaleDB 공급자 체크섬 대조, 6개 패키지 변경 예상 및 RPM 테스트 통과를 확인했다. 신버전 후보 조합 검증, 실제 복원, 패키지 적용, DB 재시작/재부팅은 아직 수행하지 않았다.
