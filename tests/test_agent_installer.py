"""Read-only Windows installer checks; never installs or restarts a real agent."""
import base64
import json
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

    def test_management_ipv4_rejects_apipa_and_special_addresses(self):
        result = self.powershell("""
        foreach($ip in @('169.254.200.184','0.0.0.0','127.0.0.1','224.0.0.1','255.255.255.255','::1','not-an-ip')) {
            if(Test-AgentIPv4 $ip) { throw ('Invalid IP accepted: '+$ip) }
        }
        foreach($ip in @('10.60.8.199','192.0.2.10','172.16.1.1')) {
            if(-not (Test-AgentIPv4 $ip)) { throw ('Valid IP rejected: '+$ip) }
        }
        'PASS'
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

    def test_config_validation_preserves_fields_and_redacts_parse_errors(self):
        path=self.folder/'fixture_config.json'
        valid={'server_url':'http://192.0.2.1:8000','api_key':'SECRET_SENTINEL_CONFIG','interval':60,
               'hostname':'fixture-server','agent_id':'a'*64,'custom':{'preserve':True}}
        helper=str(self.folder/'agent_lifecycle.ps1').replace("'","''")
        quoted=str(path).replace("'","''")
        path.write_text(json.dumps(valid),encoding='utf-8-sig')
        result=self.powershell(". '"+helper+"'; $cfg=Read-AgentInstallConfig '"+quoted+"'; if ($cfg.agent_id -ne ('a'*64) -or -not $cfg.custom.preserve) {throw 'Fields changed'}; 'PASS'")
        self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))
        for invalid in ('{"api_key":"SECRET_SENTINEL_CONFIG",','{"remote_checks":{"enabled":true,"token":"SECRET_SENTINEL_CONFIG"}}','[]','null','42'):
            path.write_text(invalid,encoding='utf-8')
            result=self.powershell(". '"+helper+"'; $null=Read-AgentInstallConfig '"+quoted+"'")
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn(b'SECRET_SENTINEL_CONFIG',result.stderr+result.stdout)
            self.assertEqual(path.read_text(encoding='utf-8'),invalid)

    def test_config_manager_restores_only_selected_backup_and_merges_key(self):
        live=self.folder/'installed'; live.mkdir()
        config=live/'agent_config.json'; config.write_text('{broken-live',encoding='ascii')
        selected=self.folder/'selected.json'
        original={'server_url':'http://192.0.2.1:8000','api_key':'fixture','interval':90,'hostname':'fixture-server',
                  'agent_id':'a'*64,'report_ip':'192.0.2.20','custom':{'keep':True}}
        selected.write_text(json.dumps(original),encoding='utf-8')
        saved=self.folder/'preserved.json'
        script=self.folder/'manage_agent_config.ps1'
        literal=lambda p:str(p).replace("'","''")
        script.write_text(script.read_text(encoding='utf-8').replace("$folder='C:\\NetGuard-Agent'","$folder='"+literal(live)+"'"),encoding='utf-8-sig')
        with (self.folder/'agent_lifecycle.ps1').open('a',encoding='utf-8') as file:
            file.write("\nfunction Test-AgentAdministrator { return $true }\n"
                       "function Assert-AgentInstallPath { param($Path) if($Path -ne '"+literal(live)+"'){throw 'Unsafe fixture target'} }\n"
                       "function Backup-AgentInstallation { param($Path) Copy-Item -LiteralPath (Join-Path $Path 'agent_config.json') -Destination '"+literal(saved)+"'; return 'fixture-backup' }\n"
                       "function Read-Host { param($Prompt,[switch]$AsSecureString) if($AsSecureString){$s=New-Object Security.SecureString;1..64 | ForEach-Object {$s.AppendChar([char]'f')};return $s};return 'RESTORE' }\n")
        # Mark the helper as UTF-8 for Korean fixture paths under Windows PowerShell 5.1.
        helper=self.folder/'agent_lifecycle.ps1'
        helper.write_text(helper.read_text(encoding='utf-8-sig'),encoding='utf-8-sig')
        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',str(script),'-BackupPath',str(selected),'-SetRemoteKey'],capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))
        restored=json.loads(config.read_text(encoding='utf-8-sig'))
        self.assertEqual(restored.pop('remote_checks'),{'enabled':True,'token':'f'*64})
        self.assertEqual(restored,original)
        self.assertEqual(saved.read_text(encoding='utf-8'),'{broken-live')
        self.assertNotIn(b'f'*64,result.stdout+result.stderr)
        before=config.read_bytes()
        selected.write_text('{bad-backup',encoding='ascii')
        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',str(script),'-BackupPath',str(selected)],capture_output=True,timeout=30)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(config.read_bytes(),before)

    def test_admin_preflight_rejects_broken_installed_config_before_success(self):
        path=self.folder/'installed_config.json'
        literal=str(path).replace("'","''")
        preflight=self.folder/'check_agent_environment.ps1'
        source=preflight.read_text(encoding='utf-8-sig').replace("$installedConfig='C:\\NetGuard-Agent\\agent_config.json'","$installedConfig='"+literal+"'")
        preflight.write_text(source,encoding='utf-8-sig')
        with (self.folder/'agent_lifecycle.ps1').open('a',encoding='ascii') as file:
            file.write('\nfunction Test-AgentAdministrator { return $true }\n')
        for raw in ('{"api_key":"SECRET_SENTINEL_CONFIG",','{"remote_checks":{"token":"SECRET_SENTINEL_CONFIG"}}'):
            path.write_text(raw,encoding='ascii')
            result=self.batch()
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn(b'Preflight passed',result.stdout)
            self.assertNotIn(b'SECRET_SENTINEL_CONFIG',result.stderr+result.stdout)
            self.assertEqual(path.read_text(encoding='ascii'),raw)

    def test_report_ip_tool_preserves_identity_tokens_and_readonly_status(self):
        live=self.folder/'installed'; live.mkdir()
        config=live/'agent_config.json'
        original=dict(server_url='http://192.0.2.1:8000',hostname='fixture',api_key='SECRET_SENTINEL',interval=60,
                      agent_id='b'*64,remote_checks=dict(enabled=True,token='c'*64),report_ip='169.254.1.1')
        config.write_text(json.dumps(original),encoding='utf-8')
        literal=lambda p:str(p).replace("'","''")
        script=self.folder/'manage_agent_config.ps1'
        script.write_text(script.read_text(encoding='utf-8').replace("$folder='C:\\NetGuard-Agent'","$folder='"+literal(live)+"'"),encoding='utf-8-sig')
        with (self.folder/'agent_lifecycle.ps1').open('a',encoding='utf-8-sig') as f:
            f.write("\nfunction Test-AgentAdministrator { $true }\nfunction Assert-AgentInstallPath {}\nfunction Backup-AgentInstallation { 'fixture-only-backup' }\n")
        with (self.folder/'windows_agent_common.ps1').open('a',encoding='ascii') as f:
            f.write("\nfunction Get-AgentIPv4 { param($ServerUrl,$ReportIP) if($ReportIP -eq '192.0.2.199'){return $ReportIP};throw 'bad route fixture' }\nfunction Get-WmiObject { [pscustomobject]@{Description='fixture';IPAddress='192.0.2.199'} }\n")
        args=['powershell.exe','-NoProfile','-NonInteractive','-File',str(script)]
        before=config.read_bytes()
        status=subprocess.run(args+['-ShowStatus'],capture_output=True,timeout=20)
        self.assertEqual(status.returncode,0,status.stderr)
        self.assertEqual(config.read_bytes(),before)
        for secret in (b'SECRET_SENTINEL',b'c'*64,b'b'*64):self.assertNotIn(secret,status.stdout+status.stderr)
        bad=subprocess.run(args+['-ReportIP','169.254.1.1'],capture_output=True,timeout=20)
        self.assertNotEqual(bad.returncode,0)
        self.assertEqual(config.read_bytes(),before)
        changed=subprocess.run(args+['-ReportIP','192.0.2.199'],capture_output=True,timeout=20)
        self.assertEqual(changed.returncode,0,changed.stderr)
        original['report_ip']='192.0.2.199'
        self.assertEqual(json.loads(config.read_text(encoding='utf-8-sig')),original)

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

    def startup_fixture(self):
        folder = self.folder / 'installed'
        folder.mkdir()
        (folder / 'agent_config.json').write_text(json.dumps({
            'server_url': 'http://192.0.2.1:8000', 'api_key': 'SECRET_SENTINEL_CONFIG', 'interval': 60,
        }), encoding='utf-8')
        (folder / 'agent.log').write_text('original log\n', encoding='ascii')
        return folder

    def lifecycle_source(self):
        return ". '" + str(self.folder / 'agent_lifecycle.ps1').replace("'", "''") + "'; "

    def test_startup_access_preserves_contents_and_rejects_encryption_and_acl(self):
        folder = self.startup_fixture()
        quoted = str(folder).replace("'", "''")
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.iterdir()}
        # ACLs are simulated; do not change this PC's files/permissions or services.
        acl_mock = r'''
        function Get-Acl {
            $acl = New-Object Security.AccessControl.DirectorySecurity
            foreach ($sid in @('S-1-5-18', 'S-1-5-32-544')) {
                $identity = New-Object Security.Principal.SecurityIdentifier($sid)
                $acl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($identity, 'FullControl', 'Allow')))
            }
            return $acl
        }
        '''
        result = self.powershell(self.lifecycle_source() + acl_mock + "Assert-AgentStartupAccess '" + quoted + "'; 'PASS'")
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.iterdir()})
        result = self.powershell(self.lifecycle_source() + "function Get-Item { [pscustomobject]@{Attributes=[IO.FileAttributes]::Encrypted} }; Assert-AgentStartupAccess '" + quoted + "'")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'EFS-encrypted', result.stderr)
        result = self.powershell(self.lifecycle_source() + "function Get-Acl { New-Object Security.AccessControl.DirectorySecurity }; Assert-AgentStartupAccess '" + quoted + "'")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'FullControl is missing', result.stderr)
        for invalid in ('{"api_key":"SECRET_SENTINEL_CONFIG",', '{"remote_checks":{}}'):
            (folder / 'agent_config.json').write_text(invalid, encoding='ascii')
            result = self.powershell(self.lifecycle_source() + acl_mock + "Assert-AgentStartupAccess '" + quoted + "'")
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b'SECRET_SENTINEL_CONFIG', result.stderr + result.stdout)

    def test_log_verification_fails_on_stale_missing_or_locked_log(self):
        folder = self.startup_fixture()
        quoted = str(folder).replace("'", "''")
        code = "function Start-Sleep {} ; $folder='" + quoted + "'; " + r'''
        if ((Format-AgentTaskResult 267009) -notmatch 'delivery is not verified') { throw 'Running treated as delivery' }
        $log = Join-Path $folder 'agent.log'
        Wait-AgentLogActivity $folder ([datetime]'2000-01-01') -TimeoutSeconds 5
        $failed=$false
        try { Wait-AgentLogActivity $folder ([datetime]'2099-01-01') -TimeoutSeconds 5 } catch { $failed=$true }
        if (-not $failed) { throw 'Stale log accepted' }
        $lock=[IO.File]::Open($log,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None)
        try {
            $failed=$false
            try { Wait-AgentLogActivity $folder ([datetime]'2000-01-01') -TimeoutSeconds 5 } catch { $failed=$true }
            if (-not $failed) { throw 'Unreadable log accepted' }
        } finally { $lock.Dispose() }
        Remove-Item -LiteralPath $log
        $failed=$false
        try { Wait-AgentLogActivity $folder ([datetime]'2000-01-01') -TimeoutSeconds 5 } catch { $failed=$true }
        if (-not $failed) { throw 'Missing log accepted' }
        'PASS'
        '''
        result = self.powershell(code)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))

    def test_launchers_fail_before_task_changes_on_failed_preflight(self):
        with (self.folder / 'agent_lifecycle.ps1').open('a', encoding='ascii') as file:
            file.write("\nfunction Test-AgentAdministrator { return $true }\n"
                       "function Assert-AgentStartupAccess { throw 'FIXTURE-PREFLIGHT-FAILED' }\n"
                       "function Test-Path { return $true }\n"
                       "function Get-Service { throw 'MUTATION-REACHED' }\n"
                       "function Get-AgentTask { throw 'MUTATION-REACHED' }\n")
        for name in ('restart_agent.ps1', 'start_agent_background.ps1'):
            result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-File', str(self.folder / name)], capture_output=True, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'FIXTURE-PREFLIGHT-FAILED', result.stderr)
            self.assertNotIn(b'MUTATION-REACHED', result.stderr + result.stdout)

    def test_background_launcher_reports_nonzero_when_running_but_no_log_activity(self):
        folder = self.startup_fixture()
        launcher = self.folder / 'start_agent_background.ps1'
        launcher.write_text(launcher.read_text(encoding='utf-8-sig').replace('C:\\NetGuard-Agent', str(folder)), encoding='utf-8-sig')
        with (self.folder / 'agent_lifecycle.ps1').open('a', encoding='ascii') as file:
            file.write("\nfunction Test-AgentAdministrator { return $true }\n"
                       "function Assert-AgentStartupAccess {}\n"
                       "function Get-Service { [pscustomobject]@{Status='Running'} }\n"
                       "function Disable-AgentServiceDuplicateTask {}\n"
                       "function Start-Sleep {}\n"
                       "function Wait-AgentLogActivity { throw 'FIXTURE-NO-LOG-ACTIVITY' }\n")
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-File', str(launcher)], capture_output=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'FIXTURE-NO-LOG-ACTIVITY', result.stderr)
        self.assertIn(b'Service already running', result.stdout)

    def test_launcher_elevation_preserves_flags_and_propagates_failure(self):
        result = self.powershell(self.lifecycle_source() + r'''
        function Start-Process {
            param($FilePath,$Verb,$ArgumentList,$WindowStyle,[switch]$Wait,[switch]$PassThru,$ErrorAction)
            if ($Verb -ne 'RunAs' -or $WindowStyle -ne 'Hidden' -or -not $Wait -or -not $PassThru) { throw 'Bad elevation' }
            if ($ArgumentList[4] -ne '"C:\fixture with spaces\launcher.ps1"' -or $ArgumentList -notcontains '-Elevated' -or $ArgumentList -notcontains '-Restart') { throw 'Options lost' }
            [pscustomobject]@{ExitCode=23}
        }
        if ((Start-AgentLauncherElevated 'C:\fixture with spaces\launcher.ps1' @('-Restart')) -ne 23) { throw 'Exit lost' }
        function Start-Process { throw 'cancelled' }
        if ((Start-AgentLauncherElevated 'C:\fixture\launcher.ps1') -ne 1) { throw 'Cancellation lost' }
        'PASS'
        ''')
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        with (self.folder / 'agent_lifecycle.ps1').open('a', encoding='ascii') as file:
            file.write("\nfunction Test-AgentAdministrator { return $false }\n"
                       "function Start-AgentLauncherElevated { return 23 }\n"
                       "function Assert-AgentStartupAccess { throw 'MUTATION-REACHED' }\n")
        for name in ('restart_agent.ps1', 'start_agent_background.ps1'):
            for flags, expected in (([], 23), (['-Elevated'], 1)):
                result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-File', str(self.folder / name)] + flags, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, expected, result.stderr.decode(errors='replace'))
                self.assertNotIn(b'MUTATION-REACHED', result.stderr + result.stdout)

    def test_launcher_batch_files_propagate_child_failure(self):
        for name in ('restart_agent', 'start_agent_background'):
            (self.folder / (name + '.ps1')).write_text('exit 23\n', encoding='ascii')
            command = '""' + str(self.folder / (name + '.bat')) + '""'
            result = subprocess.run('cmd.exe /d /s /c ' + command, input=b'\n', capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 23, result.stderr.decode(errors='replace'))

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
