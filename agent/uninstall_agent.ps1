#Requires -Version 5.1
param([switch]$ConfirmRemoval,[switch]$PurgeData)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'windows_agent_common.ps1')
. (Join-Path $PSScriptRoot 'agent_lifecycle.ps1')
$admin=([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw 'Run uninstall_agent.bat from an Administrator command prompt.' }
if (-not $ConfirmRemoval -and (Read-Host 'Type REMOVE to uninstall NetGuard Agent') -cne 'REMOVE') { return }
$folder='C:\NetGuard-Agent'
Assert-AgentInstallPath $folder
if (Test-Path -LiteralPath $folder) { $backup=Backup-AgentInstallation $folder; Write-Host "Protected backup: $backup" }
Stop-AgentInstallation $folder
Remove-AgentManagedFiles $folder
if ($PurgeData -and (Test-Path -LiteralPath $folder)) {
    Assert-AgentInstallPath $folder
    Remove-Item -LiteralPath $folder -Recurse -Force -ErrorAction Stop
}
Write-Host 'Agent uninstalled. Local settings/logs are retained unless -PurgeData was specified. Delete the device in NetGuard separately.'
