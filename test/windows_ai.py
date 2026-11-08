#!/usr/bin/env python3
"""Compile native AI sources and probe real DPAPI in an owned Windows temp folder.

No real provider, credentials, installed application, household data or trust changes.
"""
import argparse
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=['all', 'store', 'http', 'bridge', 'streaming', 'assistant'], default='all')
    args = parser.parse_args()
    files = [ROOT/'desktop/windows'/name for name in ('SyncCommon.cs', 'AiCommon.cs', 'AiStore.cs', 'AiHttp.cs', 'AiBridge.cs')]
    files += [ROOT/'test'/name for name in ('WindowsAiProbe.cs', 'AiStoreProbe.cs', 'AiHttpProbe.cs', 'AiBridgeProbe.cs', 'AiStreamingProbe.cs', 'AiAssistantStoreProbe.cs')]
    script = r'''
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$work=Join-Path ([IO.Path]::GetTempPath()) ('HomeInventory-AiNative-'+[Guid]::NewGuid().ToString('N'))
try {
 $null=New-Item -ItemType Directory -Path $work
 $exe=Join-Path $work 'WindowsAiProbe.exe'
 & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /optimize+ /codepage:65001 /reference:System.Web.Extensions.dll /reference:System.Security.dll /reference:System.Net.Http.dll ('/out:'+$exe) __SOURCES__
 if($LASTEXITCODE -ne 0){throw 'AI probe compilation failed'}
 & $exe $work __SUITE__
 if($LASTEXITCODE -ne 0){throw 'AI native probe failed'}
} finally {
 if(Test-Path -LiteralPath $work){Remove-Item -LiteralPath $work -Recurse -Force}
}
'''.replace('__SOURCES__', ' '.join(quote(win(path)) for path in files)).replace('__SUITE__', quote(args.suite))
    encoded = base64.b64encode(script.encode('utf-16le')).decode()
    subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded], check=True, timeout=120)


if __name__ == '__main__':
    main()
