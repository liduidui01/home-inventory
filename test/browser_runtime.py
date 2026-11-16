"""Run existing Windows Chrome with a disposable Windows-local profile.

Chrome's crash database and locking are unreliable on WSL UNC shares. Only this
test's GUID-named profile is created and removed; personal profiles are untouched.
"""
import base64
import json
from pathlib import Path
import subprocess

CHROME = '/mnt/c/Program Files/Google/Chrome/Application/chrome.exe'
POWERSHELL = '/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'


def powershell(script, timeout=20):
    encoded=base64.b64encode(script.encode('utf-16le')).decode()
    result=subprocess.run([POWERSHELL,'-NoProfile','-NonInteractive','-EncodedCommand',encoded],capture_output=True,timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8',errors='replace')[-1200:])
    return result.stdout.decode('utf-8-sig').strip()


def chrome_run(arguments, timeout=75):
    if not Path(CHROME).is_file():
        raise RuntimeError('This browser check needs the existing Windows Chrome installation.')
    create=r'''
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$taskProfileDir=Join-Path ([IO.Path]::GetTempPath()) ('HomeInventory-ChromeTest-'+[Guid]::NewGuid().ToString('N'))
$null=New-Item -ItemType Directory -Path $taskProfileDir
[Console]::WriteLine(($taskProfileDir|ConvertTo-Json -Compress))
'''
    last=None
    for attempt in range(2):
        profile=json.loads(powershell(create))
        try:
            local=next((value for value in reversed(arguments) if value.startswith(('http://127.0.0.1:', 'http://localhost:'))),None)
            if local:
                probe=r"""
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
$taskTargetUrl='__URL__';$ok=$false
for($n=0;$n -lt 30;$n++){
 try{$r=[Net.HttpWebRequest]::Create($taskTargetUrl);$r.Proxy=$null;$r.Timeout=1000;$a=$r.GetResponse();$a.Dispose();$ok=$true;break}catch{Start-Sleep -Milliseconds 100}
}
if(-not $ok){throw 'Windows cannot yet reach the local browser-test server'}
"""
                # Thirty bounded network probes can take 33 seconds. The outer
                # timeout must allow them to finish and report the actual cause.
                powershell(probe.replace('__URL__',local.replace("'","''")), timeout=45)
            last=subprocess.run([CHROME,'--user-data-dir='+profile,*arguments],capture_output=True,timeout=timeout)
        finally:
            cleanup=r"""
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
$taskProfileDir='__PROFILE__'
$full=[IO.Path]::GetFullPath($taskProfileDir)
$parent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
if(([IO.Path]::GetDirectoryName($full) -ne $parent) -or ([IO.Path]::GetFileName($full) -notmatch '^HomeInventory-ChromeTest-[a-f0-9]{32}$')){throw 'Refusing to remove an unexpected browser profile'}
for($retry=0;$retry -lt 10;$retry++){
 try{if(Test-Path -LiteralPath $full){Remove-Item -LiteralPath $full -Recurse -Force};break}
 catch{if($retry -eq 9){throw};Start-Sleep -Milliseconds 150}
}
"""
            powershell(cleanup.replace('__PROFILE__',profile.replace("'","''")))
        if '--dump-dom' in arguments and last.returncode==0 and not last.stdout.strip() and attempt==0:
            # No document at all is a CLI startup failure, not an app assertion.
            # Retry once only after that Chrome process has definitely exited.
            print('Chrome returned no document; retrying once with a fresh isolated profile.')
            continue
        return last
    return last
