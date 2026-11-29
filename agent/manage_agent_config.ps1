#Requires -Version 5.1
# Run from an Administrator PowerShell window. Never prints configuration credentials.
param([string]$BackupPath,[switch]$SetRemoteKey,[string]$ReportIP,[switch]$ShowStatus)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'agent_lifecycle.ps1')
. (Join-Path $PSScriptRoot 'windows_agent_common.ps1')
if (-not (Test-AgentAdministrator)) { throw 'Open an Administrator PowerShell window to manage protected Agent settings.' }
$folder='C:\NetGuard-Agent'
$target=Join-Path $folder 'agent_config.json'
Assert-AgentInstallPath $folder
if ($ShowStatus) {
    $cfg=Read-AgentInstallConfig $target
    $selected=''; $routeError=''
    $server=[Uri]$cfg.server_url
    $safeServer=$server.Scheme+'://'+$server.DnsSafeHost+':'+$server.Port
    try { $selected=Get-AgentIPv4 -ServerUrl $cfg.server_url -ReportIP $cfg.report_ip }
    catch { $routeError='Route/IP validation failed. Check the local adapters, server URL and report_ip.' }
    [pscustomobject]@{ComputerName=$env:COMPUTERNAME;ConfiguredHostname=$cfg.hostname;Server=$safeServer;
        ConfiguredIP=$cfg.report_ip;SelectedIP=$selected;RouteError=$routeError;RemoteEnabled=$cfg.remote_checks.enabled;
        KeyConfigured=([string]$cfg.remote_checks.token -cmatch '^[0-9a-f]{64}$')}
    Get-WmiObject Win32_NetworkAdapterConfiguration -Filter 'IPEnabled=TRUE' |
        Select-Object Description,IPAddress,DefaultIPGateway,DHCPEnabled
    Write-Host 'Read-only status. No files, services or keys changed; server receipt must be checked separately.'
    return
}
if (-not $BackupPath -and -not $SetRemoteKey -and -not $PSBoundParameters.ContainsKey('ReportIP')) {
    $backups=Join-Path $env:ProgramData 'NetGuard-Agent-Backups'
    $found=$false
    if (Test-Path -LiteralPath $backups) {
        Get-ChildItem -LiteralPath $backups -Filter agent_config.json -File -Recurse |
            Sort-Object LastWriteTime -Descending | ForEach-Object {
                $file=$_
                $valid=$false; $cfg=$null
                try { $cfg=Read-AgentInstallConfig $file.FullName; $valid=$true } catch { }
                [pscustomobject]@{Backup=$file.FullName; Modified=$file.LastWriteTime; Valid=$valid; Hostname=$cfg.hostname}
                $found=$true
            } | Format-List
    }
    if (-not $found) { Write-Host 'No protected configuration backups found. Obtain a full configuration for THIS server; do not reset identity or copy another server configuration.' }
    Write-Host 'Review the backup hostname/date, then use -BackupPath <exact path>. No files changed.'
    return
}
if (-not (Test-Path -LiteralPath $folder -PathType Container)) { throw 'Standard Agent installation directory is missing.' }
$source=if ($BackupPath) { (Get-Item -LiteralPath $BackupPath -ErrorAction Stop).FullName } else { $target }
if ($BackupPath -and $source -ieq $target) { throw 'Select a separate trusted backup, not the damaged live file.' }
$json=Get-Content -LiteralPath $source -Raw -Encoding UTF8 -ErrorAction Stop
$cfg=ConvertFrom-AgentConfigJson -Json $json -Path $source
Write-Host ('Configuration hostname: '+$cfg.hostname)
if ($BackupPath -and (Read-Host 'Confirm this backup belongs to THIS server. Type RESTORE') -cne 'RESTORE') {
    Write-Host 'Cancelled. No files changed.'
    exit 1223
}
if ($SetRemoteKey) {
    $secret=Read-Host 'Paste only the NEW 64-character key issued for this server (input hidden)' -AsSecureString
    $pointer=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
    try { $key=[Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer); $secret.Dispose() }
    if ($key -cnotmatch '^[0-9a-f]{64}$') { throw 'Expected a 64-character lowercase hexadecimal key, not a JSON object. No files changed.' }
    $cfg | Add-Member -NotePropertyName remote_checks -NotePropertyValue @{enabled=$true;token=$key} -Force
    $json=$cfg | ConvertTo-Json -Depth 100
    $key=$null
}
if ($PSBoundParameters.ContainsKey('ReportIP')) {
    if (-not (Test-AgentIPv4 $ReportIP)) { throw 'Use a valid local management IPv4 address, not APIPA/loopback/multicast. No files changed.' }
    $selected=Get-AgentIPv4 -ServerUrl $cfg.server_url -ReportIP $ReportIP
    if ($selected -ne $ReportIP) { throw 'Requested report_ip was not selected. No files changed.' }
    $cfg | Add-Member -NotePropertyName report_ip -NotePropertyValue $selected -Force
    $json=$cfg | ConvertTo-Json -Depth 100
}
$null=ConvertFrom-AgentConfigJson -Json $json -Path $target
# Preserve even the damaged file in an administrator-only backup before replacing it.
$backup=Backup-AgentInstallation $folder
$temp=Join-Path $folder ('agent_config.restore.'+[Guid]::NewGuid().ToString('N')+'.tmp')
try {
    [IO.File]::WriteAllText($temp,$json,[Text.UTF8Encoding]::new($false))
    if (Test-Path -LiteralPath $target -PathType Leaf) { [IO.File]::Replace($temp,$target,[NullString]::Value) }
    else { [IO.File]::Move($temp,$target) }
} finally {
    if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force }
}
Write-Host ('Configuration saved. Previous files retained at: '+$backup)
Write-Host 'No service was restarted. Run update_agent.bat, or restart_agent.bat after key-only changes. Never share the configuration or key in logs/chat.'
