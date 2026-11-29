@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PS_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if defined PROCESSOR_ARCHITEW6432 set "PS_EXE=%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0restart_agent.ps1"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo [NetGuard-Agent] Restart failed or startup could not be verified. Exit code: %RESULT%
pause
exit /b %RESULT%
