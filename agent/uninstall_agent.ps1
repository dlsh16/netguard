#Requires -Version 5.1
param([switch]$ConfirmRemoval,[switch]$PurgeData,[switch]$Elevated)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'windows_agent_common.ps1')
. (Join-Path $PSScriptRoot 'agent_lifecycle.ps1')
if (-not (Test-AgentAdministrator)) {
    if ($Elevated) {
        Write-Warning 'Administrator rights were not granted. Run as administrator or contact your system administrator.'
        exit 1
    }
    Write-Host 'Requesting administrator approval. Confirm REMOVE in the elevated window to uninstall.'
    $result=Start-AgentUninstallElevated -ScriptPath $PSCommandPath -ConfirmRemoval:$ConfirmRemoval -PurgeData:$PurgeData
    exit $result
}
if (-not $ConfirmRemoval -and (Read-Host 'Type REMOVE to uninstall NetGuard Agent') -cne 'REMOVE') {
    Write-Host 'Uninstall cancelled. Agent was not changed.'
    exit 1223
}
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
