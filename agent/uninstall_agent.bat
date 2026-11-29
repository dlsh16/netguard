@echo off
setlocal EnableExtensions DisableDelayedExpansion
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall_agent.ps1"
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
