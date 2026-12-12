#Requires -Version 5.1
#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [string]$InstallDir = 'C:\NetGuard',
    [string]$Python = 'C:\Program Files\Python312\python.exe',
    [string]$PgBin = 'C:\Program Files\PostgreSQL\18\bin',
    [string]$PgService = 'postgresql-x64-18',
    [string]$Nssm = '',
    [string]$Wheels = ''
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$source = Split-Path -Parent $PSScriptRoot
if (-not $Wheels) { $Wheels = Join-Path $source 'offline\python312-windows' }
if (-not $Nssm) { $Nssm = Join-Path $source 'offline\windows\nssm.exe' }
function Run-Native {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed (exit $LASTEXITCODE): $Program" }
}
function Read-Secret([string]$Prompt) {
    $secure = Read-Host $Prompt -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}
try {
    if (Test-Path -LiteralPath $InstallDir) { throw 'Install directory already exists. This is a fresh installer, not an updater.' }
    if (Get-Service -Name NetGuard -ErrorAction SilentlyContinue) { throw 'NetGuard service already exists.' }
    foreach ($file in @($Python, $Nssm, (Join-Path $PgBin 'psql.exe'), (Join-Path $Wheels 'SHA256SUMS.txt'), (Join-Path $Wheels 'requirements-lock.txt'))) {
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing offline prerequisite: $file" }
    }
    Run-Native $Python @('-c', 'import sys; assert sys.version_info[:2] == (3,12) and sys.maxsize > 2**32; import venv,ssl')
    $pg = Get-Service -Name $PgService
    if ($pg.Status -ne 'Running') { throw 'Start the approved PostgreSQL 18 service first. No DB service was changed.' }
    $dbService = Get-CimInstance Win32_Service -Filter "Name='$PgService'"
    if ($dbService.PathName -notlike "*$(Split-Path -Parent $PgBin)*") { throw 'PgService does not match PgBin.' }
    foreach ($line in Get-Content -LiteralPath (Join-Path $Wheels 'SHA256SUMS.txt')) {
        if ($line -notmatch '^([0-9a-fA-F]{64})  ([A-Za-z0-9_.+\-]+\.whl)$') { throw 'Invalid wheel checksum entry.' }
        $hash = $Matches[1]; $file = Join-Path $Wheels $Matches[2]
        if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $hash) { throw "Wheel hash mismatch: $file" }
    }
    $env:PGPASSWORD = Read-Secret 'Existing PostgreSQL postgres password'
    $env:PGCONNECT_TIMEOUT = '10'
    $psql = Join-Path $PgBin 'psql.exe'
    $version = & $psql -X -At -h 127.0.0.1 -U postgres -d postgres -v ON_ERROR_STOP=1 -c 'SHOW server_version_num;'
    if ($LASTEXITCODE -ne 0 -or [int]$version -lt 180000 -or [int]$version -ge 190000) { throw 'Expected a reachable PostgreSQL 18 server.' }
    $exists = & $psql -X -At -h 127.0.0.1 -U postgres -d postgres -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM (SELECT 1 FROM pg_database WHERE datname='netguard' UNION ALL SELECT 1 FROM pg_roles WHERE rolname='netguard') x;"
    if ($LASTEXITCODE -ne 0 -or [string]$exists -ne '0') { throw 'Existing NetGuard DB/role or DB query failure. No credentials changed.' }
    $env:NETGUARD_SETUP_PG_PASSWORD = $env:PGPASSWORD
    $env:NETGUARD_SETUP_ADMIN_PASSWORD = Read-Secret 'Initial NetGuard admin password (12+ characters)'
    $repeat = Read-Secret 'Repeat admin password'
    if ($env:NETGUARD_SETUP_ADMIN_PASSWORD.Length -lt 12 -or $repeat -cne $env:NETGUARD_SETUP_ADMIN_PASSWORD) { throw 'Password confirmation failed.' }
    $repeat = $null
    Run-Native $Python @((Join-Path $source 'scripts\bootstrap_server.py'), 'stage', $InstallDir)
    Run-Native 'icacls.exe' @($InstallDir, '/inheritance:r', '/grant:r', '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F', '*S-1-5-19:(OI)(CI)RX')
    Run-Native $Python @('-m', 'venv', (Join-Path $InstallDir 'venv'))
    $venv = Join-Path $InstallDir 'venv\Scripts\python.exe'
    Run-Native $venv @('-m', 'pip', 'install', '--no-index', '--only-binary=:all:', '--find-links', $Wheels, '-c', (Join-Path $Wheels 'requirements-lock.txt'), '-r', (Join-Path $InstallDir 'requirements.txt'))
    $helper = Join-Path $InstallDir 'scripts\bootstrap_server.py'
    Run-Native $venv @($helper, 'config')
    Run-Native $venv @($helper, 'database')
    Run-Native $venv @($helper, 'schema')
    foreach ($name in @('config', 'data', 'logs')) {
        Run-Native 'icacls.exe' @((Join-Path $InstallDir $name), '/grant:r', '*S-1-5-19:(OI)(CI)M')
    }
    $serviceExe = Join-Path $InstallDir 'nssm.exe'
    Copy-Item -LiteralPath $Nssm -Destination $serviceExe
    Run-Native $serviceExe @('install', 'NetGuard', $venv)
    Run-Native $serviceExe @('set', 'NetGuard', 'AppParameters', '-m uvicorn app:app --host 0.0.0.0 --port 8000 --workers 1')
    Run-Native $serviceExe @('set', 'NetGuard', 'AppDirectory', (Join-Path $InstallDir 'backend'))
    Run-Native $serviceExe @('set', 'NetGuard', 'ObjectName', 'NT AUTHORITY\LocalService')
    Run-Native $serviceExe @('set', 'NetGuard', 'DependOnService', $PgService)
    Run-Native $serviceExe @('set', 'NetGuard', 'Start', 'SERVICE_AUTO_START')
    Run-Native $serviceExe @('set', 'NetGuard', 'AppExit', 'Default', 'Restart')
    Run-Native $serviceExe @('set', 'NetGuard', 'AppRestartDelay', '10000')
    Run-Native $serviceExe @('set', 'NetGuard', 'AppStdout', (Join-Path $InstallDir 'logs\service.log'))
    Run-Native $serviceExe @('set', 'NetGuard', 'AppStderr', (Join-Path $InstallDir 'logs\service-error.log'))
    Run-Native $serviceExe @('set', 'NetGuard', 'AppRotateFiles', '1')
    Run-Native $serviceExe @('set', 'NetGuard', 'AppRotateOnline', '1')
    Run-Native $serviceExe @('set', 'NetGuard', 'AppRotateBytes', '10485760')
    Run-Native $serviceExe @('set', 'NetGuard', 'AppEnvironmentExtra', 'PYTHONUNBUFFERED=1', "PYTHONPATH=$InstallDir\backend", "NETGUARD_LOG_DIR=$InstallDir\logs")
    Set-Service -Name $PgService -StartupType Automatic
    Start-Service -Name NetGuard
    $ready = $false
    for ($i=0; $i -lt 60; $i++) {
        try {
            $response = Invoke-WebRequest 'http://127.0.0.1:8000/health' -UseBasicParsing -TimeoutSec 3
            if ($response.StatusCode -eq 200) { $ready=$true; break }
        } catch { Start-Sleep -Seconds 2 }
    }
    if (-not $ready -or (Get-Service NetGuard).Status -ne 'Running') { throw 'Service startup failed. Inspect logs\service-error.log. Installation is not complete.' }
    Write-Host '[OK] NetGuard installed with automatic startup; single worker; LocalService identity.'
    Write-Host 'Login: admin / the password entered above. Approve inbound TCP 8000 for management/Agents separately.'
    Write-Host 'RSS synchronization is off. Plain PostgreSQL is the fresh-install baseline; no Timescale DLLs were copied.'
} catch {
    Write-Error "Installation stopped: $($_.Exception.Message)" -ErrorAction Continue
    exit 1
} finally {
    Remove-Item Env:PGPASSWORD, Env:PGCONNECT_TIMEOUT, Env:NETGUARD_SETUP_PG_PASSWORD, Env:NETGUARD_SETUP_ADMIN_PASSWORD -ErrorAction SilentlyContinue
}
