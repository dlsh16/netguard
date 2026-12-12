# v1.2.75 폐기 안내 및 중앙 서버 복원

폐기일: 2026-12-12. 사용자 요청으로 v1.2.75를 배포 대상에서 제외하고 소스와 테스트를 v1.2.74로 되돌렸다. 이 문서는 기존 v1.2.75 적용 안내를 대체한다. v1.2.75의 설치·재배포를 진행하지 않는다.

## 배포 기준 및 보존 범위

- 현재 배포: `NetGuard-v1.2.74.zip`. [설치 및 운영 가이드](HTML_RSS_UPDATE_v1.2.74.md).
- 개발 PC 배포 파일: `E:\SNMP\NetGuard-v1.2.74.zip`.
- v1.2.74 SHA-256: `ab25cb7cb70ab5ae1db626209612f4b0eb0d61c2dac2a6fb81f5481e652afb2b`.
- 폐기 보관: `E:\SNMP\withdrawn\v1.2.75\NetGuard-v1.2.75.zip` 및 기존 체크섬 파일. 복원용 배포 파일이 아니며 감사 목적으로만 보관한다.
- 폐기 커밋 대상: `a7ca25125e08ab80891d298178b7118bab6c7289`. 기존 `v1.2.75` Git 태그/커밋은 보존하고 새 되돌림 커밋을 추가한다. 최신 Git 태그 숫자만으로 배포 버전을 결정하지 않는다.
- 실제 운영 서버에는 자동 배포하지 않았다. 현재 운영 버전이 v1.2.74이면 추가 복원 작업이 필요 없다.
- v1.2.75에는 DB 스키마/의존성/Agent 변경이 없었다. DB, 설정, 장비, 사용자, 소프트웨어 수집 이력, Agent ID/연결키, 설치 RPM을 지우거나 되돌리지 않는다. 운영 DB의 기존 v1.2.75 업데이트 이력도 감사 기록으로 남는다.

## v1.2.75를 적용한 운영 서버만 복원

승인된 작업 시간에 DB/config/보고서 백업을 확보하고 v1.2.74 ZIP의 체크섬을 확인한다. 신규 설치 스크립트는 실행하지 않는다. 아래는 v1.2.75에서 변경된 중앙 서버 실행 파일 6개만 되돌리는 절차다. 실제 설치/반입 경로와 서비스 이름이 다르면 먼저 조정한다. 백업 폴더가 이미 있으면 새로운 백업명을 사용한다.

### Rocky Linux

v1.2.74 ZIP을 `/tmp/NetGuard-v1.2.74`에 압축 해제한 뒤 실행한다.

```bash
sudo bash <<'SH'
set -eu
source_dir=/tmp/NetGuard-v1.2.74
install_dir=/opt/netguard
backup_dir=/opt/netguard-withdraw-v1275-backup
files='backend/api/advisory_routes.py backend/app.py backend/database.py frontend/css/operations.css frontend/index.html frontend/js/operations.js'
test ! -e "$backup_dir"
for file in $files; do
    test -f "$source_dir/$file"
    test -f "$install_dir/$file"
done
install -d -m 700 "$backup_dir"
for file in $files; do
    mkdir -p "$backup_dir/$(dirname "$file")"
    cp -a "$install_dir/$file" "$backup_dir/$file"
done
systemctl stop netguard
for file in $files; do
    cp "$source_dir/$file" "$install_dir/$file"
done
systemctl start netguard
systemctl status netguard --no-pager -l
SH
```

복사 오류가 발생하면 서비스는 중지 상태로 남을 수 있다. 오류를 해결하거나 방금 만든 백업의 해당 파일만 복원한 후 시작한다. `config`, `data`, `logs`, `venv`는 덮어쓰지 않는다.

### Windows

관리자 PowerShell. 중앙 서버 서비스 `NetGuard`, 설치 `C:\NetGuard`, 반입 `C:\Temp\NetGuard-v1.2.74` 예시이며 `NetGuardAgent` 서비스/작업과 구분한다.

```powershell
$ErrorActionPreference = 'Stop'
$Source = 'C:\Temp\NetGuard-v1.2.74'
$Install = 'C:\NetGuard'
$Backup = 'C:\NetGuard-withdraw-v1275-backup'
$Files = @('backend\api\advisory_routes.py', 'backend\app.py',
    'backend\database.py', 'frontend\css\operations.css',
    'frontend\index.html', 'frontend\js\operations.js')
if (Test-Path -LiteralPath $Backup) { throw 'Use a new backup directory.' }
foreach ($File in $Files) {
    if (-not (Test-Path -LiteralPath (Join-Path $Source $File) -PathType Leaf)) { throw "Missing source: $File" }
    if (-not (Test-Path -LiteralPath (Join-Path $Install $File) -PathType Leaf)) { throw "Missing installed file: $File" }
}
foreach ($File in $Files) {
    $Destination = Join-Path $Backup $File
    New-Item -ItemType Directory -Path (Split-Path -Parent $Destination) -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $Install $File) -Destination $Destination
}
Stop-Service -Name NetGuard
foreach ($File in $Files) {
    Copy-Item -LiteralPath (Join-Path $Source $File) -Destination (Join-Path $Install $File) -Force
}
Start-Service -Name NetGuard
Get-Service -Name NetGuard
```

복사 실패 시 중단하며 백업은 유지한다. config/DB/Agent를 재설치하거나 초기화하지 않는다.

## 복원 확인

1. 서비스가 정상 실행 중인지 확인하고 최근 로그에서 시작 실패가 없는지 확인한다.
2. 배포된 `backend/app.py`의 FastAPI 버전이 `1.2.74`인지 확인한다.
3. 브라우저를 Ctrl+F5로 갱신한다. `보안 업데이트 권고`, `점검`, HTML 다운로드와 RSS 설정이 유지되는지 확인한다.
4. v1.2.75의 버전별 확인 시각/출처/이전 수집 정보 표시는 제거된다. 소프트웨어 수집 데이터 자체와 실제 구/신버전 동시 설치 상태는 변경되지 않는다.

Windows/Rocky 실제 운영 서버의 복원과 재부팅 검증은 별도로 수행해야 한다.

## 개발 검증 (2026-12-12)

- v1.2.74 태그 대비 backend/frontend/Agent/스크립트/테스트/배포 설정/의존성 차이 없음.
- 격리 로컬 PostgreSQL 기반 회귀 테스트 165개 중 154개 통과, Linux 컨테이너 전용 11개 제외. 운영 DB는 사용하지 않았다.
- Windows PowerShell 및 Rocky Bash 복원 예제 문법, frontend JavaScript 문법 통과. 운영 환경 실행 검증을 대체하지 않는다.
- 기존 v1.2.74 ZIP의 체크섬/내부 무결성/manifest 버전 확인. ZIP을 재생성하거나 기존 태그를 수정하지 않았다.
