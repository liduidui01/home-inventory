#!/usr/bin/env python3
"""Compile and run synthetic Windows relay fixtures in an owned temporary folder."""
import base64
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = '/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'


def win(path):
    return subprocess.check_output(['wslpath', '-w', str(path)], text=True).strip()


def quote(value):
    return "'" + value.replace("'", "''") + "'"


def main():
    sources = [ROOT / 'desktop/windows' / name for name in
               ('SyncCommon.cs', 'AiCommon.cs', 'AiStore.cs', 'AiHttp.cs', 'AiBridge.cs')]
    sources.append(ROOT / 'test/v181_WindowsRelayProbe.cs')
    script = r'''
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$work=Join-Path ([IO.Path]::GetTempPath()) ('HomeInventory-RelayV181-'+[Guid]::NewGuid().ToString('N'))
try {
 $null=New-Item -ItemType Directory -Path $work
 $exe=Join-Path $work 'WindowsRelayProbe.exe'
 & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /optimize+ /codepage:65001 /reference:System.Web.Extensions.dll /reference:System.Security.dll /reference:System.Net.Http.dll ('/out:'+$exe) __SOURCES__
 if($LASTEXITCODE -ne 0){throw 'Relay probe compilation failed'}
 & $exe $work __FIXTURE__
 if($LASTEXITCODE -ne 0){throw 'Relay native probe failed'}
} finally {
 if(Test-Path -LiteralPath $work){Remove-Item -LiteralPath $work -Recurse -Force}
}
'''.replace('__SOURCES__', ' '.join(quote(win(path)) for path in sources)).replace(
        '__FIXTURE__', quote(win(ROOT / 'test/fixtures/v181-relay.json')))
    encoded = base64.b64encode(script.encode('utf-16le')).decode()
    subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                   check=True, timeout=120)


if __name__ == '__main__':
    main()
