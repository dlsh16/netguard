#Requires -Version 5.1
# Run from an Administrator PowerShell window. Never prints configuration credentials.
param([string]$BackupPath,[switch]$SetRemoteKey)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'agent_lifecycle.ps1')
if (-not (Test-AgentAdministrator)) { throw 'Open an Administrator PowerShell window to manage protected Agent settings.' }
$folder='C:\NetGuard-Agent'
$target=Join-Path $folder 'agent_config.json'
Assert-AgentInstallPath $folder
if (-not $BackupPath -and -not $SetRemoteKey) {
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
