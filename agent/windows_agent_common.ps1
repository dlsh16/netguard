# Shared Windows checks. Keep this file parseable on PowerShell 2.0 so old
# hosts can report the prerequisite failure before any installation changes.

function Get-AgentRuntimeProblems {
    param([version]$PowerShellVersion, [version]$ClrVersion, [string]$Edition)
    if ($PowerShellVersion -lt [version]'5.1') {
        'Windows PowerShell 5.1 is required. Detected: ' + $PowerShellVersion
    }
    if ($Edition -and $Edition -ne 'Desktop') {
        'Use Windows PowerShell (powershell.exe), not PowerShell Core (pwsh.exe).'
    }
    if ($ClrVersion.Major -lt 4) {
        '.NET CLR 4 is required. Detected: ' + $ClrVersion
    }
}

function Get-AgentFrameworkRelease {
    return [int][Microsoft.Win32.Registry]::GetValue(
        'HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full', 'Release', 0)
}

function Assert-AgentRuntime {
    $problems = @(Get-AgentRuntimeProblems $PSVersionTable.PSVersion ([Environment]::Version) $PSVersionTable.PSEdition)
    if ($problems.Count -gt 0) {
        throw (($problems -join ' ') + ' Check docs/WINDOWS_AGENT_COMPATIBILITY.md for OS-specific offline prerequisites. No agent files or services were changed.')
    }
    if ((Get-AgentFrameworkRelease) -lt 379893) {
        throw '.NET Framework 4.5.2 or later is required. Check docs/WINDOWS_AGENT_COMPATIBILITY.md. No agent files or services were changed.'
    }
    foreach ($command in @('ConvertTo-Json', 'ConvertFrom-Json', 'Get-WmiObject', 'Get-CimInstance')) {
        if (-not (Get-Command $command -ErrorAction SilentlyContinue)) {
            throw "Required command missing: $command. Repair Windows PowerShell/WMF before installing."
        }
    }
}

function Test-AgentIPv4 {
    param([string]$Address)
    $parsed = $null
    if (-not [Net.IPAddress]::TryParse($Address, [ref]$parsed)) { return $false }
    if ($parsed.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork) { return $false }
    $bytes = $parsed.GetAddressBytes()
    return $bytes[0] -gt 0 -and $bytes[0] -lt 224 -and $bytes[0] -ne 127 -and
        -not ($bytes[0] -eq 169 -and $bytes[1] -eq 254)
}

function Get-AgentIPv4 {
    param([string]$ServerUrl, [string]$ReportIP)
    if ($ServerUrl) {
        if ($ServerUrl -notmatch '^https?://') { $ServerUrl = 'http://' + $ServerUrl }
        $target = [Uri]$ServerUrl
        $localTest = @('localhost','127.0.0.1') -contains $target.DnsSafeHost
        $remote = @([Net.Dns]::GetHostAddresses($target.DnsSafeHost) | Where-Object { $_.AddressFamily -eq [Net.Sockets.AddressFamily]::InterNetwork })
        if ($remote.Count -eq 0) { throw 'NetGuard server has no IPv4 route target' }
        $socket = New-Object Net.Sockets.Socket([Net.Sockets.AddressFamily]::InterNetwork, [Net.Sockets.SocketType]::Dgram, [Net.Sockets.ProtocolType]::Udp)
        try {
            if ($ReportIP) {
                $address = [Net.IPAddress]::Parse($ReportIP)
                if (-not (Test-AgentIPv4 $ReportIP) -and -not ($localTest -and [Net.IPAddress]::IsLoopback($address))) { throw 'report_ip must be a local unicast IPv4 address (not APIPA/loopback/multicast).' }
                $socket.Bind((New-Object Net.IPEndPoint($address, 0)))
            }
            $socket.Connect((New-Object Net.IPEndPoint($remote[0], $target.Port)))
            $selected = $socket.LocalEndPoint.Address.ToString()
            if (-not (Test-AgentIPv4 $selected) -and -not ($localTest -and [Net.IPAddress]::IsLoopback($socket.LocalEndPoint.Address))) {
                throw "NetGuard route selected an unusable address: $selected. Check DHCP, adapter and route, or configure a locally assigned report_ip. No registration sent."
            }
            return $selected
        } finally { $socket.Dispose() }
    }
    if (Get-Command Get-NetIPAddress -ErrorAction SilentlyContinue) {
        try {
            $addresses = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
                Where-Object { $_.InterfaceAlias -notmatch 'Loopback|vEthernet' } |
                Sort-Object PrefixLength
            foreach ($address in $addresses) {
                if (Test-AgentIPv4 $address.IPAddress) { return [string]$address.IPAddress }
            }
        } catch {}
    }
    # NetTCPIP is not supplied by WMF on every older Windows release.
    $adapters = @(Get-WmiObject Win32_NetworkAdapterConfiguration -Filter 'IPEnabled=TRUE' -ErrorAction Stop | Sort-Object Index)
    foreach ($adapter in $adapters) {
        foreach ($address in @($adapter.IPAddress)) {
            if (Test-AgentIPv4 $address) { return [string]$address }
        }
    }
    throw 'No usable IPv4 address found. Check the network adapter; loopback/APIPA will not be registered.'
}

function Get-AgentIdentity {
    param($Config)
    if ($Config.agent_id) {
        if ([string]$Config.agent_id -cnotmatch '^[0-9a-f]{64}$') { throw 'agent_id override must be 64 lowercase hexadecimal characters' }
        return [string]$Config.agent_id
    }
    $root = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryView]::Registry64)
    try {
        $key = $root.OpenSubKey('SOFTWARE\Microsoft\Cryptography')
        try { $machine = [string]$key.GetValue('MachineGuid') } finally { if ($key) { $key.Dispose() } }
    } finally { $root.Dispose() }
    if ($machine.Trim() -notmatch '^[0-9a-fA-F-]{32,36}$') { throw 'OS machine identity missing; configure a unique agent_id before starting' }
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        return ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes('netguard:windows:' + $machine.Trim().ToLowerInvariant())))).Replace('-', '').ToLowerInvariant()
    } finally { $sha.Dispose() }
}

function Enter-AgentInstance {
    $mutex = New-Object Threading.Mutex($false, 'Global\NetGuardAgent.Main.v1') -ErrorAction Stop
    try {
        try { $acquired = $mutex.WaitOne(0) }
        catch [Threading.AbandonedMutexException] { $acquired = $true }
        if ($acquired) { return $mutex }
        $mutex.Dispose()
        return $null
    } catch { $mutex.Dispose(); throw }
}

function Get-AgentTaskFolder {
    $scheduler = New-Object -ComObject 'Schedule.Service'
    $scheduler.Connect()
    return $scheduler.GetFolder('\')
}

function Get-AgentTask {
    param([string]$TaskName)
    $folder = Get-AgentTaskFolder
    try { $task = $folder.GetTask($TaskName) }
    catch {
        $exception = $_.Exception
        while ($exception.InnerException) { $exception = $exception.InnerException }
        if ($exception.HResult -eq -2147024894) { return $null }
        throw
    }
    $states = @('Unknown', 'Disabled', 'Queued', 'Ready', 'Running')
    return New-Object PSObject -Property @{
        TaskName = $task.Name; State = $states[[int]$task.State]
        LastTaskResult = $task.LastTaskResult; NativeTask = $task
    }
}

function Stop-AgentTask {
    param([string]$TaskName)
    $task = Get-AgentTask $TaskName
    if ($task -and (@('Running', 'Queued') -contains $task.State)) { $task.NativeTask.Stop(0) }
}

function Disable-AgentServiceDuplicateTask {
    param([string]$TaskName)
    $task = Get-AgentTask $TaskName
    if ($task) {
        # The caller has confirmed the Windows service exists; keep one owner.
        $task.NativeTask.Enabled = $false
        if (@('Running', 'Queued') -contains $task.State) { $task.NativeTask.Stop(0) }
    }
}

function Remove-AgentTask {
    param([string]$TaskName)
    if (Get-AgentTask $TaskName) {
        $folder = Get-AgentTaskFolder
        $folder.DeleteTask($TaskName, 0)
    }
}

function Format-AgentTaskResult {
    param([long]$Code)
    if ($Code -eq 267009) { return '267009 (0x00041301: task is running; delivery is not verified)' }
    return ('{0} (0x{0:X8})' -f $Code)
}

function Wait-AgentLogActivity {
    param([string]$InstallDir, [datetime]$Before, [int]$TimeoutSeconds = 75)
    $log = Join-Path $InstallDir 'agent.log'
    for ($elapsed = 0; $elapsed -lt $TimeoutSeconds; $elapsed += 5) {
        Start-Sleep -Seconds 5
        try {
            if (-not (Test-Path -LiteralPath $log -ErrorAction Stop)) { continue }
            $item = Get-Item -LiteralPath $log -ErrorAction Stop
            $stream = [IO.File]::Open($log, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
            $stream.Dispose()
        } catch {
            throw "Cannot verify Agent log access: $log. Check file ACLs for SYSTEM/Administrators and EFS. Startup is NOT verified."
        }
        if ($item.LastWriteTime -gt $Before) {
            Write-Host "[NetGuard-Agent] Agent log updated: $($item.LastWriteTime). Verify server receipt separately."
            return
        }
    }
    throw "Agent log did not update within $TimeoutSeconds seconds. Startup is NOT verified. Check agent.log, agent_stderr.log and task execution identity."
}
