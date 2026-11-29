"""Read-only Windows installer checks; never installs or restarts a real agent."""
import base64
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == 'nt', 'Windows-only bootstrap tests')
class AgentInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='netguard-installer-')
        self.folder = Path(self.temp.name) / "한글 O'Brien & (agent) !"
        self.folder.mkdir()
        for file in (ROOT / 'agent').iterdir():
            if file.is_file() and file.suffix in ('.ps1', '.bat', '.py'):
                shutil.copy2(file, self.folder / file.name)

    def tearDown(self):
        self.temp.cleanup()

    def batch(self, check=True):
        command = '""' + str(self.folder / 'install.bat') + '"' + (' --check' if check else '') + '"'
        return subprocess.run('cmd.exe /d /s /c ' + command, input=b'\n', capture_output=True, timeout=30)

    def powershell(self, code):
        common = str(self.folder / 'windows_agent_common.ps1').replace("'", "''")
        source = "$ErrorActionPreference='Stop'; . '" + common + "'; " + code
        encoded = base64.b64encode(source.encode('utf-16le')).decode('ascii')
        return subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded], capture_output=True, timeout=30)

    def test_batch_handles_unicode_spaces_quotes_and_shell_characters(self):
        result = self.batch()
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        self.assertIn(b'Preflight passed', result.stdout)
        self.assertNotIn(b'Install complete', result.stdout)
        self.assertNotIn(b'LiteralPath', result.stderr)

    def test_missing_helper_fails_without_success_message(self):
        (self.folder / 'software_inventory.ps1').unlink()
        result = self.batch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'software_inventory.ps1', result.stderr)
        self.assertNotIn(b'Package syntax OK', result.stdout)
        self.assertNotIn(b'Preflight passed', result.stdout)

    def test_malformed_helper_fails_without_success_message(self):
        (self.folder / 'software_inventory.ps1').write_text('Write-Host "unterminated\n', encoding='ascii')
        result = self.batch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'Syntax error', result.stderr)
        self.assertNotIn(b'Preflight passed', result.stdout)

    def test_unsupported_runtime_aborts_before_prompt_or_install_and_preserves_exit(self):
        common = self.folder / 'windows_agent_common.ps1'
        with common.open('a', encoding='ascii') as file:
            file.write("\nfunction Get-AgentRuntimeProblems { 'Windows PowerShell 5.1 is required. Detected: 2.0 (test fixture)' }\n")
        result = self.batch(check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'5.1 is required', result.stderr)
        self.assertNotIn(b'Server URL [', result.stdout)
        self.assertNotIn(b'Agent files copied', result.stdout)
        self.assertNotIn(b'Install complete', result.stdout)

    def test_old_framework_aborts_before_install(self):
        common = self.folder / 'windows_agent_common.ps1'
        with common.open('a', encoding='ascii') as file:
            file.write("\nfunction Get-AgentFrameworkRelease { return 378389 }\n")
        result = self.batch(check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'.NET Framework 4.5.2', result.stderr)
        self.assertNotIn(b'Server URL [', result.stdout)
        self.assertNotIn(b'Install complete', result.stdout)

    def test_runtime_version_matrix(self):
        result = self.powershell("""
        if (@(Get-AgentRuntimeProblems ([version]'2.0') ([version]'2.0') '').Count -ne 2) { throw 'PS2 must fail' }
        if (@(Get-AgentRuntimeProblems ([version]'4.0') ([version]'4.0') '').Count -ne 1) { throw 'PS4 must fail' }
        if (@(Get-AgentRuntimeProblems ([version]'5.1') ([version]'4.0') 'Desktop').Count -ne 0) { throw 'PS5.1 must pass' }
        if (@(Get-AgentRuntimeProblems ([version]'7.4') ([version]'8.0') 'Core').Count -ne 1) { throw 'Core is not Windows PowerShell' }
        Write-Output 'PASS'
        """)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))

    def test_lifecycle_keys_are_unique_preserved_and_do_not_target_other_processes(self):
        result=self.powershell("""
        . (Join-Path (Split-Path '"""+str(ROOT/'agent/windows_agent_common.ps1').replace("'","''")+"""') 'agent_lifecycle.ps1')
        $first=New-AgentRemoteSettings $null; $second=New-AgentRemoteSettings $null
        if ($first.token -notmatch '^[a-f0-9]{64}$' -or $first.token -eq $second.token -or -not $first.enabled) { throw 'Invalid generated keys' }
        if ((New-AgentRemoteSettings $first).token -ne $first.token) { throw 'Existing key changed' }
        if (-not (Test-AgentOwnedCommand 'powershell.exe -File "C:\\NetGuard-Agent\\netguard_agent.ps1"' 'C:\\NetGuard-Agent')) { throw 'Owned process missing' }
        if (Test-AgentOwnedCommand 'python C:\\Other\\netguard_agent.py' 'C:\\NetGuard-Agent') { throw 'Unrelated path matched' }
        if (Test-AgentOwnedCommand 'python C:\\NetGuard-Agent\\netguard_agent.py.bak' 'C:\\NetGuard-Agent') { throw 'Suffix matched' }
        $bad=$false;try{New-AgentRemoteSettings @{token='bad'}}catch{$bad=$true};if(-not $bad){throw 'Invalid key accepted'}
        Write-Output 'PASS'
        """)
        self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))

    def test_uninstall_elevation_preserves_path_switches_and_child_exit(self):
        helper=str(self.folder/'agent_lifecycle.ps1').replace("'","''")
        script=str(self.folder/'uninstall_agent.ps1').replace("'","''")
        result=self.powershell(". '"+helper+"'; $target='"+script+"'; "+r'''
        function Start-Process {
            param($FilePath,$Verb,$ArgumentList,$WindowStyle,[switch]$Wait,[switch]$PassThru,$ErrorAction)
            if ($FilePath -ne (Join-Path $PSHOME 'powershell.exe') -or $Verb -ne 'RunAs') { throw 'Wrong elevation target' }
            if (-not $Wait -or -not $PassThru) { throw 'Child result must be awaited' }
            if ($ArgumentList[4] -cne ('"{0}"' -f $target) -or $ArgumentList[5] -ne '-Elevated') { throw 'Path/guard lost' }
            $script:arguments=$ArgumentList
            [pscustomobject]@{ExitCode=23}
        }
        $code=Start-AgentUninstallElevated $target -ConfirmRemoval -PurgeData
        if ($code -ne 23 -or $script:arguments -notcontains '-ConfirmRemoval' -or $script:arguments -notcontains '-PurgeData') { throw 'Options/result lost' }
        $code=Start-AgentUninstallElevated $target
        if ($script:arguments -contains '-ConfirmRemoval' -or $script:arguments -contains '-PurgeData') { throw 'Unsafe default' }
        Write-Output 'PASS'
        ''')
        self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))

    def test_uninstall_elevation_cancellation_and_other_failure_are_nonzero(self):
        helper=str(self.folder/'agent_lifecycle.ps1').replace("'","''")
        result=self.powershell(". '"+helper+"'; "+r'''
        function Start-Process { throw ([ComponentModel.Win32Exception]::new(1223)) }
        if ((Start-AgentUninstallElevated 'C:\fixture\uninstall_agent.ps1') -ne 1223) { throw 'Cancel result lost' }
        function Start-Process { throw 'fixture failure' }
        if ((Start-AgentUninstallElevated 'C:\fixture\uninstall_agent.ps1') -ne 1) { throw 'Failure result lost' }
        Write-Output 'PASS'
        ''')
        self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))

    def test_uninstall_non_admin_exits_before_any_removal_or_elevation_loop(self):
        helper=self.folder/'agent_lifecycle.ps1'
        with helper.open('a',encoding='ascii') as file:
            file.write("\nfunction Test-AgentAdministrator { return $false }\n"
                       "function Start-AgentUninstallElevated { return 23 }\n"
                       "function Assert-AgentInstallPath { throw 'MUTATION-REACHED' }\n")
        for flags,expected in (([],23),(['-Elevated'],1)):
            result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',str(self.folder/'uninstall_agent.ps1')]+flags,capture_output=True,timeout=30)
            self.assertEqual(result.returncode,expected,result.stderr.decode(errors='replace'))
            self.assertNotIn(b'MUTATION-REACHED',result.stderr)

    def test_uninstall_bat_propagates_failure_without_real_uninstall(self):
        # Replace only the disposable fixture entrypoint; never touch the installed Agent.
        (self.folder/'uninstall_agent.ps1').write_text('exit 23\n',encoding='ascii')
        command='""'+str(self.folder/'uninstall_agent.bat')+'""'
        result=subprocess.run('cmd.exe /d /s /c '+command,input=b'\n',capture_output=True,timeout=30)
        self.assertEqual(result.returncode,23,result.stderr.decode(errors='replace'))
        self.assertIn(b'cancelled or failed',result.stdout)

    def test_wmi_ipv4_fallback_and_invalid_address_rejection(self):
        result = self.powershell("""
        function Get-Command { param($Name, $ErrorAction) return $null }
        function Get-WmiObject { param($Class, $Filter, $ErrorAction)
            New-Object PSObject -Property @{ Index=1; IPAddress=@('::1','127.0.0.1','169.254.2.3','192.0.2.20') }
        }
        if ((Get-AgentIPv4) -ne '192.0.2.20') { throw 'WMI fallback failed' }
        function Get-WmiObject { New-Object PSObject -Property @{ Index=1; IPAddress=@('::1','127.0.0.1') } }
        $failed=$false
        try { Get-AgentIPv4 | Out-Null } catch { $failed=$true }
        if (-not $failed) { throw 'Loopback must not be registered' }
        Write-Output 'PASS'
        """)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))

    def test_lifecycle_stops_only_owned_process_and_rejects_active_check(self):
        result=self.powershell("""
        . '"""+str(ROOT/'agent/agent_lifecycle.ps1').replace("'","''")+"""'
        function Assert-AgentInstallPath { param($Path) }
        function Get-Service { return $null }
        function Get-AgentTask { return $null }
        function Stop-Process { param($Id,[switch]$Force,$ErrorAction) $script:stopped += $Id }
        $script:stopped=@()
        function Get-CimInstance {
            [pscustomobject]@{ProcessId=123456;CommandLine='python.exe C:\\NetGuard-Agent\\netguard_agent.py'}
            [pscustomobject]@{ProcessId=123457;CommandLine='python.exe C:\\Other\\netguard_agent.py'}
        }
        Stop-AgentInstallation 'C:\\NetGuard-Agent'
        if ($script:stopped.Count -ne 1 -or $script:stopped[0] -ne 123456) { throw 'Wrong process stopped' }
        function Get-CimInstance {
            [pscustomobject]@{ProcessId=123458;CommandLine='powershell.exe -File "C:\\NetGuard-Agent\\check_scripts\\CVE_Check.ps1"'}
        }
        $failed=$false;try{Stop-AgentInstallation 'C:\\NetGuard-Agent'}catch{$failed=$true}
        if (-not $failed -or $script:stopped.Count -ne 1) { throw 'Active check was not protected' }
        Write-Output 'PASS'
        """)
        self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))

    def test_modern_ipv4_path_matches_inventory_and_metrics(self):
        result = self.powershell("""
        function Get-Command { param($Name, $ErrorAction) return 'available' }
        function Get-NetIPAddress { param($AddressFamily, $ErrorAction)
            New-Object PSObject -Property @{ IPAddress='127.0.0.1'; InterfaceAlias='Loopback'; PrefixLength=8 }
            New-Object PSObject -Property @{ IPAddress='192.0.2.10'; InterfaceAlias='Ethernet'; PrefixLength=24 }
        }
        function Get-WmiObject { throw 'WMI must not be needed' }
        if ((Get-AgentIPv4) -ne '192.0.2.10') { throw 'Modern lookup failed' }
        Write-Output 'PASS'
        """)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))

    def test_com_query_missing_task_is_read_only(self):
        result = self.powershell("$task = Get-AgentTask ('NetGuard-Nonexistent-Test-' + [Guid]::NewGuid()); if ($null -ne $task) { throw 'Unexpected task' }; Write-Output 'PASS'")
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))

    def test_com_state_stop_remove_and_permission_errors_with_fakes(self):
        result = self.powershell("""
        $script:stops=0; $script:deletes=0
        $script:fakeTask = New-Object PSObject -Property @{ Name='Fixture'; State=4; LastTaskResult=0 }
        $script:fakeTask | Add-Member ScriptMethod Stop { param($flags) $script:stops++ }
        $script:fakeFolder = New-Object PSObject
        $script:fakeFolder | Add-Member ScriptMethod GetTask { param($name) return $script:fakeTask }
        $script:fakeFolder | Add-Member ScriptMethod DeleteTask { param($name,$flags) $script:deletes++ }
        function Get-AgentTaskFolder { return $script:fakeFolder }
        if ((Get-AgentTask 'Fixture').State -ne 'Running') { throw 'State mapping failed' }
        Stop-AgentTask 'Fixture'; Remove-AgentTask 'Fixture'
        if ($script:stops -ne 1 -or $script:deletes -ne 1) { throw 'Lifecycle calls failed' }
        $script:fakeFolder | Add-Member ScriptMethod GetTask { throw (New-Object Runtime.InteropServices.COMException -ArgumentList 'denied',-2147024891) } -Force
        $failed=$false; try { Get-AgentTask 'Fixture' | Out-Null } catch { $failed=$true }
        if (-not $failed) { throw 'Access denied must not look like a missing task' }
        Write-Output 'PASS'
        """)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))


if __name__ == '__main__':
    unittest.main()
