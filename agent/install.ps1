# NetGuard Agent - Windows Install Script
# Version: 1.2.69 (2026-11-29) - runtime and package preflight
# Run: install.bat

param([switch]$CheckOnly,[switch]$Update)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $ScriptDir 'check_agent_environment.ps1')
if ($CheckOnly) { return }
. (Join-Path $ScriptDir 'windows_agent_common.ps1')
. (Join-Path $ScriptDir 'agent_lifecycle.ps1')
$InstallDir = "C:\NetGuard-Agent"
$ServiceName = "NetGuardAgent"
$TaskName = "NetGuardAgent"

function Write-Step {
    param([string]$Message, [string]$Color = "Cyan")
    Write-Host "[NetGuard-Agent] $Message" -ForegroundColor $Color
}

function Read-WithDefault {
    param([string]$Prompt, [string]$Default)
    $value = Read-Host "$Prompt [$Default]"
    if ($null -eq $value -or $value.Trim().Length -eq 0) { return $Default }
    return $value.Trim()
}

function Normalize-ServerUrl {
    param([string]$Url)
    $value = $Url.Trim()
    if ($value -notmatch '^https?://') {
        $value = "http://$value"
    }
    return $value.TrimEnd("/")
}

function Test-IsAdmin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Find-Python {
    foreach ($path in @("python", "python3", "C:\Python313\python.exe", "C:\Python312\python.exe", "C:\Python311\python.exe")) {
        $cmd = Get-Command $path -ErrorAction SilentlyContinue
        if (-not $cmd) {
            if (Test-Path $path) { return $path }
            continue
        }
        if ($cmd.Source -and $cmd.Source -notlike "*WindowsApps*") { return $cmd.Source }
    }
    return $null
}

function Find-Nssm {
    foreach ($path in @("nssm.exe", (Join-Path $ScriptDir "nssm.exe"), "C:\Windows\System32\nssm.exe", "C:\nssm\nssm-2.24\win64\nssm.exe")) {
        if (Test-Path $path -ErrorAction SilentlyContinue) { return $path }
        $cmd = Get-Command $path -ErrorAction SilentlyContinue
        if ($cmd) { return $cmd.Source }
    }
    return $null
}



function New-AgentTaskAction {
    param([string]$AgentMode, [string]$PythonCmd)

    if ($AgentMode -eq "powershell") {
        $agent = Join-Path $InstallDir "netguard_agent.ps1"
        return New-ScheduledTaskAction -Execute "powershell.exe" `
            -Argument "-WindowStyle Hidden -NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$agent`"" `
            -WorkingDirectory $InstallDir
    }

    $agent = Join-Path $InstallDir "netguard_agent.py"
    return New-ScheduledTaskAction -Execute $PythonCmd -Argument "`"$agent`"" -WorkingDirectory $InstallDir
}

function New-AgentTaskCommand {
    param([string]$AgentMode, [string]$PythonCmd)

    if ($AgentMode -eq "powershell") {
        $agent = Join-Path $InstallDir "netguard_agent.ps1"
        return "powershell.exe -WindowStyle Hidden -NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$agent`""
    }

    $agent = Join-Path $InstallDir "netguard_agent.py"
    return "`"$PythonCmd`" `"$agent`""
}

function Register-AgentTaskWithFallback {
    param([string]$AgentMode, [string]$PythonCmd)

    $registered = $false
    try {
        $action = New-AgentTaskAction -AgentMode $AgentMode -PythonCmd $PythonCmd
        $trigger = New-ScheduledTaskTrigger -AtStartup
        $settings = New-ScheduledTaskSettingsSet `
            -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries `
            -RestartCount 999 `
            -RestartInterval (New-TimeSpan -Minutes 1) `
            -ExecutionTimeLimit ([TimeSpan]::Zero) `
            -MultipleInstances IgnoreNew
        $principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\SYSTEM" -RunLevel Highest
        Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force -ErrorAction Stop | Out-Null
        $registered = $true
        Write-Step "Scheduled task registered by PowerShell cmdlet" "Green"
    } catch {
        Write-Step "PowerShell task registration failed: $_" "Yellow"
    }

    if (-not $registered) {
        $taskRun = New-AgentTaskCommand -AgentMode $AgentMode -PythonCmd $PythonCmd
        Write-Step "Registering scheduled task by schtasks.exe fallback" "Yellow"
        & schtasks.exe /Create /TN $TaskName /SC ONSTART /RU "SYSTEM" /RL HIGHEST /TR $taskRun /F | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw "schtasks.exe task registration failed. exit=$LASTEXITCODE"
        }
        Write-Step "Scheduled task registered by schtasks.exe" "Green"
    }
}

function Start-AgentTask {
    try {
        Start-ScheduledTask -TaskName $TaskName -ErrorAction Stop
    } catch {
        Write-Step "Start-ScheduledTask failed. Trying schtasks.exe /Run: $_" "Yellow"
        & schtasks.exe /Run /TN $TaskName | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw "schtasks.exe task start failed. exit=$LASTEXITCODE"
        }
    }
}

function Invoke-AgentNssm {
    param([string]$Executable,[string[]]$Parameters)
    & $Executable @Parameters | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "NSSM configuration failed. exit=$LASTEXITCODE" }
}

function Register-Agent {
    param([string]$AgentMode, [string]$PythonCmd, [string]$NssmPath)

    if ($NssmPath) {
        if ($AgentMode -eq "powershell") {
            $agent = Join-Path $InstallDir "netguard_agent.ps1"
            Invoke-AgentNssm $NssmPath @('install',$ServiceName,'powershell.exe')
            Invoke-AgentNssm $NssmPath @('set',$ServiceName,'AppParameters',"-WindowStyle Hidden -NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$agent`"")
        } else {
            $agent = Join-Path $InstallDir "netguard_agent.py"
            Invoke-AgentNssm $NssmPath @('install',$ServiceName,$PythonCmd)
            Invoke-AgentNssm $NssmPath @('set',$ServiceName,'AppParameters',"`"$agent`"")
        }
        Invoke-AgentNssm $NssmPath @('set',$ServiceName,'AppDirectory',$InstallDir)
        Invoke-AgentNssm $NssmPath @('set',$ServiceName,'AppStdout',(Join-Path $InstallDir 'agent_stdout.log'))
        Invoke-AgentNssm $NssmPath @('set',$ServiceName,'AppStderr',(Join-Path $InstallDir 'agent_stderr.log'))
        Invoke-AgentNssm $NssmPath @('set',$ServiceName,'AppRotateFiles','1')
        Invoke-AgentNssm $NssmPath @('set',$ServiceName,'AppRestartDelay','10000')
        Invoke-AgentNssm $NssmPath @('set',$ServiceName,'Start','SERVICE_AUTO_START')
        Invoke-AgentNssm $NssmPath @('set',$ServiceName,'DisplayName','NetGuard Monitoring Agent')
        Invoke-AgentNssm $NssmPath @('set',$ServiceName,'Description','NetGuard agent - sends system metrics')
        Write-Step "NSSM service registered" "Green"
        return
    }

    Register-AgentTaskWithFallback -AgentMode $AgentMode -PythonCmd $PythonCmd
}

if (-not (Test-IsAdmin)) {
    $arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($Update) { $arguments += " -Update" }
    $child=Start-Process powershell.exe -Verb RunAs -ArgumentList $arguments -Wait -PassThru
    exit $child.ExitCode
}

Write-Host ""
Write-Step "NetGuard Agent Windows Install 1.2.69"
Write-Host ""

Assert-AgentInstallPath $InstallDir
if ([IO.Path]::GetFullPath($ScriptDir).TrimEnd('\') -ieq $InstallDir) { throw 'Extract the update package outside C:\NetGuard-Agent before running it.' }
$existingConfigPath = Join-Path $InstallDir 'agent_config.json'
$updating = Test-Path -LiteralPath $existingConfigPath
if ($Update -and -not $updating) { throw 'No installed Agent configuration found.' }
$config = @{}
if ($updating) {
    $previousConfig = Get-Content -LiteralPath $existingConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($property in $previousConfig.PSObject.Properties) { $config[$property.Name]=$property.Value }
    Write-Step 'Existing Agent detected: settings and identity will be preserved.'
} else {
    $config = @{
        server_url = Normalize-ServerUrl (Read-WithDefault 'Server URL' 'http://10.60.8.186:8000')
        api_key = Read-WithDefault 'API Key' 'netguard-agent-key-2026'
        interval = [int](Read-WithDefault 'Interval seconds' '60')
        hostname = Read-WithDefault 'Device display name' $env:COMPUTERNAME
        device_type = 'server'
        location = Read-WithDefault 'Location optional' ''
        log_file = Join-Path $InstallDir 'agent.log'
        software_inventory = @{ enabled=$true; interval_hours=6; tomcat_homes=@(); extra_software=@() }
    }
}
if (-not $config.server_url -or -not $config.api_key -or [int]$config.interval -lt 1) { throw 'Invalid existing configuration; no Agent files changed.' }
$config.remote_checks = New-AgentRemoteSettings $config.remote_checks
if ($config.security_checks) { $config.security_checks.enabled=$false }
$ServerUrl=$config.server_url
$Hostname=$config.hostname

$psSource = Join-Path $ScriptDir "netguard_agent.ps1"
$pySource = Join-Path $ScriptDir "netguard_agent.py"
$PythonCmd = Find-Python

if (Test-Path $psSource) {
    $AgentMode = "powershell"
    $AgentScript = "netguard_agent.ps1"
} elseif ($PythonCmd -and (Test-Path $pySource)) {
    $AgentMode = "python"
    $AgentScript = "netguard_agent.py"
} else {
    Write-Step "Agent script not found in $ScriptDir" "Red"
    Write-Host "Required: netguard_agent.ps1 or netguard_agent.py"
    exit 1
}

$NssmPath = Find-Nssm
if ($NssmPath) {
    Write-Step "NSSM detected: $NssmPath"
} else {
    Write-Step "NSSM not found. Task Scheduler will be used." "Yellow"
}
Write-Step "Agent mode: $AgentMode"

foreach ($required in @(Get-AgentManagedFiles)) {
    if (-not (Test-Path -LiteralPath (Join-Path $ScriptDir $required) -PathType Leaf)) {
        throw "Required agent file missing: $required. Extract the complete agent package first."
    }
    if ($required.EndsWith('.ps1')) {
        $tokens=$null; $errors=$null
        [System.Management.Automation.Language.Parser]::ParseFile((Join-Path $ScriptDir $required),[ref]$tokens,[ref]$errors) | Out-Null
        if ($errors.Count) { throw "Package syntax invalid: $required. No Agent files changed." }
    }
}
if ($updating) {
    $backup=Backup-AgentInstallation $InstallDir
    Write-Step "Protected backup: $backup"
}
Stop-AgentInstallation $InstallDir
Remove-AgentManagedFiles $InstallDir
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
& icacls.exe $InstallDir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' /T /Q | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Failed to restrict Agent directory to SYSTEM and Administrators.' }
foreach ($name in Get-AgentManagedFiles) {
    $source=Join-Path $ScriptDir $name
    if (Test-Path -LiteralPath $source -PathType Leaf) {
        $destination=Join-Path $InstallDir $name
        New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
        Copy-Item -LiteralPath $source -Destination $destination -Force
    }
}
[IO.File]::WriteAllText($existingConfigPath,($config | ConvertTo-Json -Depth 20),[Text.UTF8Encoding]::new($false))
Write-Step 'Agent files replaced. Per-device check key will enroll automatically; key value is not logged.' 'Green'
Register-Agent -AgentMode $AgentMode -PythonCmd $PythonCmd -NssmPath $NssmPath

try {
    if ($NssmPath) {
        Start-Service -Name $ServiceName -ErrorAction Stop
        Start-Sleep -Seconds 3
        $svc = Get-Service -Name $ServiceName
        Write-Step "Service status: $($svc.Status)" $(if ($svc.Status -eq "Running") { "Green" } else { "Yellow" })
    } else {
        Start-AgentTask
        Start-Sleep -Seconds 3
        $task = Get-AgentTask -TaskName $TaskName
        if ($task) {
            Write-Step "Task state: $($task.State)" $(if ($task.State -eq "Running") { "Green" } else { "Yellow" })
        } else {
            Write-Step "Task start command was sent. Use schtasks /Query /TN $TaskName to verify." "Yellow"
        }
    }
} catch {
    throw "Agent startup failed. Restore the protected backup if needed. $_"
}

$bgStart = Join-Path $InstallDir "start_agent_background.ps1"
if (Test-Path $bgStart) {
    try {
        & $bgStart
        if ($LASTEXITCODE -ne 0) { throw "Background launcher exit=$LASTEXITCODE" }
    } catch {
        throw "Agent background startup failed. $_"
    }
}

$runningService=Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($runningService) {
    if ($runningService.Status -ne 'Running') { throw 'Agent service did not remain running.' }
} else {
    $runningTask=Get-AgentTask $TaskName
    if (-not $runningTask -or $runningTask.State -ne 'Running') { throw 'Agent task did not remain running.' }
}

Write-Host ""
Write-Step "Install complete" "Green"
Write-Host "  Server   : $ServerUrl"
Write-Host "  Hostname : $Hostname"
Write-Host "  Agent    : $AgentMode"
Write-Host "  Path     : $InstallDir"
Write-Host "  Log      : $(Join-Path $InstallDir 'agent.log')"
