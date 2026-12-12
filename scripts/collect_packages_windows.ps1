#Requires -Version 5.1
[CmdletBinding()]
param([string]$Python = 'python', [string]$OutputDir = 'C:\NetGuard_packages')
$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $OutputDir) { throw 'Use a new output directory to avoid mixed wheel versions.' }
$collector = Join-Path $PSScriptRoot 'collect_python_wheels.py'
& $Python $collector --output $OutputDir --target windows
if ($LASTEXITCODE -ne 0) { throw 'Wheel download failed. Package preparation is incomplete.' }
Write-Host '[DOWNLOADED] Windows CPython 3.12 x64 wheels.'
Write-Host 'Separately obtain approved Python 3.12 x64, PostgreSQL 18 x64 installers and NSSM x64.'
Write-Host 'No executables were downloaded or installed automatically. Verify publisher/signatures before use.'
