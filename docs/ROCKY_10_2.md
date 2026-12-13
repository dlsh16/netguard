# NetGuard v1.2.78 | Rocky Linux 10.2 폐쇄망 신규 설치

> **이미 v1.2.77에서 DB 생성 후 HTTP 기동만 실패한 경우** 신규 설치기를 다시 실행하지 않는다. 로그에 `PermissionError`와 `/home/netguard/.postgresql/postgresql.key`가 있으면 [서비스 전용 HOME 복구](OPERATIONS_ROCKY.md#service-home)를 적용한다. DB 초기화·계정 재생성·암호 변경은 필요 없다.

2026-12-13 · 표준 Rocky Linux 10.2 x86_64 설치 완료 상태 기준. **신규 서버 전용**이다. 기존 NetGuard 장애 복구나 데이터 이관 작업에 사용하지 않는다. v1.2.75 폐기 유지. Agent 수집 기능과 화면은 변경하지 않았다.

## 반입 파일

- `20261213_NetGuard_v1.2.78.zip` 및 `20261213_NetGuard_v1.2.78-SHA256.txt`.
- `offline/rocky-10.2-x86_64/`: [PGDG EL 10.2](https://download.postgresql.org/pub/repos/yum/18/redhat/rhel-10.2-x86_64/) PostgreSQL 18.7 server/client/libs/contrib, Rocky 10.2 BaseOS·AppStream Python 3.12 및 의존 RPM, 로컬 DNF 메타데이터, PGDG 공개키. 원본 URL과 SHA-256은 `platform.json`에 기록했다.
- `offline/python312-linux/`: Linux Python wheel, 버전 목록과 해시. 소스, 웹 자산, 서비스 정의, Windows/Linux Agent, 예제 설정, 설치·운영 문서를 포함한다.
- OS ISO, TimescaleDB, Windows 중앙 서버 설치본, 구버전 복구 RPM·스크립트, 실제 설정·연결키·로그·덤프는 제외한다.

[Rocky 공식 정책](https://docs.rockylinux.org/releases/)에 따라 10.2는 10.3 출시 후 지원이 종료된 보관판이다. 이 ZIP은 요청한 10.2에 맞춰 OS를 임의로 올리지 않는다. 지원 중인 마이너 버전으로 전환하는 작업은 별도 수립한다.

## 설치 순서

1. `ID=rocky`, `VERSION_ID=10.2`, `x86_64`인지 확인한다. systemd, dnf, rpm, sha256sum, curl 또는 curl-minimal, runuser, useradd, OS 서명키가 있는 표준 서버 기준이다. TCP 5432·8000에 다른 서비스가 있으면 중단한다.

```bash
grep -E '^(ID|VERSION_ID)=' /etc/os-release
uname -m
ss -lnt | grep -E ':(5432|8000)[[:space:]]'
```

2. 두 파일을 관리자 전용 빈 경로에 반입한다. **/opt/netguard에 해제하지 않는다.** 아래 해시 검사가 OK이고 신뢰할 수 있는 별도 경로로 받은 해시와 일치할 때만 다음 단계로 진행한다.

```bash
cd /var/tmp/netguard-install
sha256sum -c 20261213_NetGuard_v1.2.78-SHA256.txt
```

3. 아래는 기본 Python 3이 있는 경우다. 없으면 첫 줄을 `unzip 20261213_NetGuard_v1.2.78.zip`으로 대체하거나 승인된 PC에서 압축을 풀어 반입한다. 경로에 공백을 사용하지 않는다. 실패 시 다음 명령으로 넘어가지 않는다.

```bash
python3 -m zipfile -e 20261213_NetGuard_v1.2.78.zip .
cd 20261213_NetGuard_v1.2.78
sudo bash scripts/install_rocky.sh
```

4. DNF 설치 목록과 공개키를 확인한다. 승인된 지문과 일치할 때만 승인한다. 외부 저장소나 서명 확인 우회 옵션을 추가하지 않는다.

| 키 | 지문 |
|---|---|
| [Rocky 10](https://rockylinux.org/resources/gpg-key-info) | `FC22 6859 C086 0BF0 DDB9 5B08 5B10 6C73 6FED FC85` |
| [PGDG RHEL](https://download.postgresql.org/pub/repos/yum/keys/PGDG-RPM-GPG-KEY-RHEL) | `D4BF 08AE 67A0 B4C7 A1DB CCD2 40BC A2B4 08B4 0D20` |

5. 관리자 비밀번호를 12자 이상으로 두 번 입력한다. 초기 계정은 `admin`이며 직접 지정한 암호를 사용한다. DB 암호와 JWT 키는 자동 생성한다.

## 설치 동작

- 기존 NetGuard, DB 데이터, 활성 DB, 다른 공급원이나 패키지 버전 혼재가 발견되면 중단한다. 기존 DB를 재초기화하거나 기존 암호를 바꾸지 않는다. 이미 정확한 PGDG 4종이 설치된 경우 빈 신규 PGDATA 및 준비된 Python 런타임이 필요하다.
- PostgreSQL이 없는 경우에만 동봉한 DNF 저장소로 사전 설치한다. DNF가 대상 서버 상태에 맞춰 의존성을 선택한다. 모든 RPM 일괄 설치, OS 전체 update, 외부 저장소 등록, 온라인 pip 설치는 수행하지 않는다.
- 가상환경 준비 후 빈 경로에서만 DB를 초기화한다. 앱은 `/opt/netguard`, DB는 `/var/lib/pgsql/18/data`에 설치한다. 서비스는 `postgresql-18`, `netguard`이고 자동 시작한다. NetGuard는 전용 계정과 worker 1개를 사용한다.
- v1.2.78부터 NetGuard 서비스에만 `HOME=/opt/netguard`를 지정한다. 서비스 계정의 원래 홈, `ProtectHome=true`, PostgreSQL, TLS 설정은 변경하지 않는다. 일반 PostgreSQL에서 TimescaleDB 확장·하이퍼테이블 경고가 나올 수 있다.
- 실패 시 `[STOP]` 또는 `[FAILED]` 단계와 로그를 확인한다. HTTP 기동 실패 시 서비스 상태를 출력한다. 부분 생성된 DB·폴더를 임의 삭제하거나 initdb를 반복하지 않는다. 기존 운영 DB 패키지 혼재 장애는 [v1.2.76 복구 문서](DEPLOYMENT_v1.2.76.md)를 별도 참조한다.

## 운영 확인

```bash
sudo systemctl is-enabled postgresql-18 netguard
sudo systemctl is-active postgresql-18 netguard
curl --noproxy '*' -fsS http://127.0.0.1:8000/health
sudo journalctl -u netguard -n 60 --no-pager
sudo -u postgres /usr/pgsql-18/bin/psql -X -d netguard -c 'SHOW data_directory; SELECT max(time) AS latest_metric FROM metrics;'
```

두 서비스가 각각 enabled/active이고 health에 `status: ok`와 `1.2.78`이 표시되는지 확인한다. 기존 운영 데이터를 자동 복제하지 않으므로 장비를 등록하기 전 마지막 수집 시각은 비어 있을 수 있다. 등록 후 실제 수신 시각을 확인한다.

- 방화벽과 SELinux는 자동 변경하지 않는다. [웹 접속 확인과 출발지별 방화벽 설정](INSTALL_ROCKY.md#netguard-web-access)에 따라 관리 PC·Agent → 신규 서버 TCP 8000, 중앙 서버 → 장비 UDP 161은 승인된 범위에서 허용한다. PostgreSQL 5432는 외부 개방하지 않는다. 운영 접속은 승인된 TLS 프록시를 권장한다.
- Agent 설정에는 **신규 서버 주소**를 지정한다. RSS 동기화는 기본 OFF이며 폐쇄망에서는 RSS XML을 반입한다.
- 일반 PostgreSQL에는 Timescale 자동 압축·보존이 없다. DB 용량을 관리하고 DB 덤프·역할·config·data·서비스 정의의 백업 일정을 따로 등록한다. 향후 업데이트 시 PGDG와 AppStream 혼합을 피한다.

## 배포본 재구성

외부 통신이 승인된 빌드 PC 전용이다. Python 3.11 이상과 pip, curl, Python zstandard 모듈, 신규 출력 경로가 필요하다. cache 폴더는 배포하지 않는다.

```bash
python3 scripts/collect_rocky102.py /work/ng102
python3 scripts/collect_python_wheels.py --target linux --output /work/ng102/offline
python3 scripts/build_release.py --kind server --version 1.2.78 --date 20261213 --rocky102 --offline-dir /work/ng102/offline
```

수집 시점에 따라 전이 패키지가 달라질 수 있으므로 원본 ZIP과 해시를 보관한다. 이번 배포는 요청에 따라 실제 설치·기능·재부팅 테스트를 생략했다. 파일 해시와 압축 무결성 확인은 실행 검증과 구분한다.
