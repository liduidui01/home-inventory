"""Run Windows Chrome in a disposable local profile under WSL."""

import base64
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess

CHROME = '/mnt/c/Program Files/Google/Chrome/Application/chrome.exe'
POWERSHELL = '/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'


def powershell(script):
    encoded = base64.b64encode(script.encode('utf-16le')).decode()
    result = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                            capture_output=True, timeout=30, check=True)
    return result.stdout.decode('utf-8-sig').strip()


@contextmanager
def chrome(url):
    if not Path(CHROME).is_file():
        raise FileNotFoundError('Windows Chrome is needed for this WSL test.')
    profile, pid = json.loads(powershell(r'''
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$dir=New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ('Shijian-ChromeTest-'+[Guid]::NewGuid().ToString('N')))
$chrome=Start-Process -FilePath 'C:\Program Files\Google\Chrome\Application\chrome.exe' -PassThru -ArgumentList @(
 '--headless=new','--disable-gpu','--no-first-run','--no-proxy-server','--disable-background-networking','--window-size=1280,900',
 ('--user-data-dir="' + $dir.FullName + '"'),'__URL__'
)
ConvertTo-Json -Compress -InputObject @($dir.FullName,$chrome.Id)
'''.replace('__URL__', url)))
    try:
        yield
    finally:
        powershell(r'''
$ErrorActionPreference='Stop'
$dir='__PROFILE__'
if ([IO.Path]::GetFileName($dir) -notmatch '^Shijian-ChromeTest-[a-f0-9]{32}$') { throw 'Unexpected profile' }
$testProcess=Get-Process -Id __PID__ -ErrorAction SilentlyContinue
if ($testProcess -and $testProcess.ProcessName -eq 'chrome') { Stop-Process -InputObject $testProcess -Force }
for ($retry=0; $retry -lt 20; $retry++) {
  try { if (Test-Path -LiteralPath $dir) { Remove-Item -LiteralPath $dir -Recurse -Force }; break }
  catch { if ($retry -eq 19) { throw }; Start-Sleep -Milliseconds 150 }
}
'''.replace('__PROFILE__', profile.replace("'", "''")).replace('__PID__', str(pid)))
