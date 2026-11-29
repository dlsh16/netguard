# Fixed-path lifecycle helpers. Never stop general Python/PowerShell processes.
function Test-AgentAdministrator {
    $identity=[Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Start-AgentUninstallElevated {
    param([string]$ScriptPath,[switch]$ConfirmRemoval,[switch]$PurgeData)
    $arguments=@('-NoProfile','-ExecutionPolicy','Bypass','-File',('"{0}"' -f $ScriptPath),'-Elevated')
    if ($ConfirmRemoval) { $arguments+='-ConfirmRemoval' }
    if ($PurgeData) { $arguments+='-PurgeData' }
    try {
        # This is an interactive REMOVE confirmation, not a background Agent process.
        $child=Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -Verb RunAs `
            -ArgumentList $arguments -WindowStyle Normal -Wait -PassThru -ErrorAction Stop
        return $child.ExitCode
    } catch {
        $errorObject=$_.Exception
        while ($errorObject) {
            if ($errorObject -is [ComponentModel.Win32Exception] -and $errorObject.NativeErrorCode -eq 1223) {
                Write-Warning 'Administrator approval cancelled. Agent was not changed.'
                return 1223
            }
            $errorObject=$errorObject.InnerException
        }
        Write-Warning ('Administrator request failed. No uninstall performed. '+$_.Exception.Message)
        return 1
    }
}

function ConvertFrom-AgentConfigJson {
    param([string]$Json,[string]$Path)
    try { $config=ConvertFrom-Json -InputObject $Json -ErrorAction Stop }
    catch { throw "Invalid JSON in $Path. Restore the full configuration from a trusted backup. No Agent files changed. Raw JSON is not printed because it may contain credentials." }
    if ($null -eq $config -or $config -isnot [pscustomobject]) { throw "Configuration must be a JSON object: $Path" }
    foreach ($name in @('server_url','api_key')) {
        if ($config.$name -isnot [string] -or [string]::IsNullOrWhiteSpace($config.$name)) {
            throw "Incomplete configuration: missing $name in $Path. A remote_checks fragment is not a complete Agent configuration."
        }
    }
    $interval=0
    if (-not [int]::TryParse([string]$config.interval,[ref]$interval) -or $interval -lt 1) { throw "Invalid or missing interval in $Path" }
    return $config
}

function Read-AgentInstallConfig {
    param([string]$Path)
    try { $json=Get-Content -LiteralPath $Path -Raw -Encoding UTF8 -ErrorAction Stop }
    catch { throw "Cannot read Agent configuration: $Path. Check file existence and administrator permissions." }
    return ConvertFrom-AgentConfigJson -Json $json -Path $Path
}

function New-AgentRemoteSettings {
    param($Existing)
    if ($Existing -and $Existing.token) {
        if ([string]$Existing.token -cnotmatch '^[0-9a-f]{64}$') { throw 'Existing remote check token is invalid; configuration was not changed.' }
        return $Existing
    }
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return @{ enabled=$true; token=([BitConverter]::ToString($bytes)).Replace('-','').ToLowerInvariant() }
}

function Assert-AgentInstallPath {
    param([string]$Path)
    $full=[IO.Path]::GetFullPath($Path).TrimEnd('\')
    if ($full -ine 'C:\NetGuard-Agent') { throw 'Only C:\NetGuard-Agent is managed by this installer.' }
    if (Test-Path -LiteralPath $full) {
        $items=@(Get-Item -LiteralPath $full)+@(Get-ChildItem -LiteralPath $full -Recurse -Force -ErrorAction Stop)
        foreach ($item in $items) {
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Refusing Agent directory containing a reparse point.' }
        }
    }
}

function Test-AgentOwnedCommand {
    param([string]$CommandLine,[string]$InstallDir)
    $path=[regex]::Escape([IO.Path]::GetFullPath($InstallDir).TrimEnd('\'))
    return $CommandLine -match ('(?i)(?:^|[\s"''])'+$path+'[\\/]netguard_agent\.(?:ps1|py)(?:$|[\s"''])')
}

function Get-AgentManagedFiles {
    @('netguard_agent.py','netguard_agent.ps1','software_inventory.py','software_inventory.ps1',
      'remote_checks.py','remote_checks.ps1','windows_agent_common.ps1','agent_lifecycle.ps1',
      'restart_agent.ps1','restart_agent.bat','start_agent_background.ps1','start_agent_background.bat',
      'uninstall_agent.ps1','uninstall_agent.bat','manage_agent_config.ps1','check_scripts/CVE_Check.ps1','check_scripts/Maintenance_Windows.ps1')
}

function Stop-AgentInstallation {
    param([string]$InstallDir)
    Assert-AgentInstallPath $InstallDir
    $checkPath=[regex]::Escape($InstallDir.TrimEnd('\'))
    foreach ($process in @(Get-CimInstance Win32_Process -ErrorAction Stop)) {
        if ($process.CommandLine -match ('(?i)(?:^|[\s"''])'+$checkPath+'[\\/](?:remote_checks\.ps1|check_scripts[\\/](?:CVE_Check|Maintenance_Windows)\.ps1)(?:$|[\s"''])')) {
            throw 'A remote check is running. Wait for completion before updating or uninstalling the Agent.'
        }
    }
    $svc=Get-Service -Name NetGuardAgent -ErrorAction SilentlyContinue
    if ($svc) {
        Stop-Service -Name NetGuardAgent -Force -ErrorAction Stop
        $svc.WaitForStatus([ServiceProcess.ServiceControllerStatus]::Stopped,[TimeSpan]::FromSeconds(30))
    }
    $task=Get-AgentTask 'NetGuardAgent'
    if ($task) { Stop-AgentTask 'NetGuardAgent'; Remove-AgentTask 'NetGuardAgent' }
    foreach ($process in @(Get-CimInstance Win32_Process -ErrorAction Stop)) {
        if ($process.ProcessId -ne $PID -and (Test-AgentOwnedCommand $process.CommandLine $InstallDir)) {
            Stop-Process -Id $process.ProcessId -Force -ErrorAction Stop
        }
    }
    if ($svc) {
        & sc.exe delete NetGuardAgent | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Failed to remove NetGuardAgent service.' }
        $svc.Dispose()
        for ($i=0;$i -lt 20;$i++) {
            if (-not (Get-Service -Name NetGuardAgent -ErrorAction SilentlyContinue)) { return }
            Start-Sleep -Milliseconds 500
        }
        throw 'Service is still marked for deletion; close Services console and retry.'
    }
}

function Backup-AgentInstallation {
    param([string]$InstallDir)
    Assert-AgentInstallPath $InstallDir
    $root=Join-Path $env:ProgramData 'NetGuard-Agent-Backups'
    New-Item -ItemType Directory -Path $root -Force | Out-Null
    if ((Get-Item -LiteralPath $root).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Backup directory must not be a reparse point.' }
    & icacls.exe $root /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' /Q | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Failed to protect Agent backup directory.' }
    $backup=Join-Path $root ([Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $backup | Out-Null
    foreach ($name in (@(Get-AgentManagedFiles)+@('agent_config.json'))) {
        $source=Join-Path $InstallDir $name
        if (Test-Path -LiteralPath $source -PathType Leaf) {
            $target=Join-Path $backup $name
            New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
            Copy-Item -LiteralPath $source -Destination $target
        }
    }
    return $backup
}

function Remove-AgentManagedFiles {
    param([string]$InstallDir)
    Assert-AgentInstallPath $InstallDir
    foreach ($name in Get-AgentManagedFiles) {
        $path=Join-Path $InstallDir $name
        if (Test-Path -LiteralPath $path -PathType Leaf) { Remove-Item -LiteralPath $path -Force -ErrorAction Stop }
    }
}
