#!/usr/bin/env python3
"""Check the Windows runtime in a temporary Unicode path with a public PCM WAV."""
import argparse
import base64
from pathlib import Path
import subprocess

from windows_desktop import win

ROOT = Path(__file__).resolve().parents[1]
PS = '/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'
SCRIPT = r'''
$ErrorActionPreference = 'Stop'
$source = '__PAYLOAD__'
$fixture = '__WAV__'
$work = Join-Path ([IO.Path]::GetTempPath()) ('HomeInventory-SpeechProbe-' + [Guid]::NewGuid().ToString('N'))
try {
    $null = New-Item -ItemType Directory -Path $work
    $speech = Join-Path $work '中文路径'
    Copy-Item -LiteralPath $source -Destination $speech -Recurse
    $test = Join-Path $speech 'Probe.exe'
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    $facade = Join-Path ${env:ProgramFiles(x86)} 'Reference Assemblies/Microsoft/Framework/.NETFramework/v4.8/Facades/netstandard.dll'
    $arguments = @('/nologo', '/platform:x64', '/codepage:65001', ('/out:' + $test),
       '/main:HomeInventory.Desktop.WindowsDictationProbe', '/reference:System.Web.Extensions.dll',
       ('/reference:' + $facade))
    foreach ($name in @('Vosk.dll','NAudio.Core.dll','NAudio.Wasapi.dll')) {
        $arguments += '/reference:' + (Join-Path $speech $name)
    }
    & $compiler @arguments '__HOST__' '__COMMON__' '__PROBE__'
    if ($LASTEXITCODE -ne 0) { throw 'Speech probe compilation failed.' }
    Push-Location -LiteralPath $speech
    try {
        $result = @(& $test $fixture)
        if ($LASTEXITCODE -ne 0) { throw ('Speech decoding failed with code ' + $LASTEXITCODE) }
        $result | Write-Output
        if ($result -contains 'MICROPHONE_UNVERIFIED HRESULT 0x80070490') {
            $start = New-Object Diagnostics.ProcessStartInfo
            $start.FileName = Join-Path $speech 'HomeInventory.Speech.exe'
            $start.WorkingDirectory = $speech
            $start.UseShellExecute = $false
            $start.CreateNoWindow = $true
            $start.RedirectStandardInput = $true
            $start.RedirectStandardOutput = $true
            $worker = [Diagnostics.Process]::Start($start)
            try {
                if (-not $worker.WaitForExit(20000)) { throw 'Speech worker did not return a device error.' }
                $reply = $worker.StandardOutput.ReadToEnd() | ConvertFrom-Json
                if ($worker.ExitCode -ne 0 -or $reply.code -ne 'no_device') { throw 'Expected the worker to report no_device.' }
                Write-Output 'PASS packaged speech worker returns the friendly no-device code'
            } finally {
                if (-not $worker.HasExited) { $worker.Kill() }
                $worker.Dispose()
            }
        }
    } finally { Pop-Location }
} finally {
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
}
'''

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wav', type=Path)
    args = parser.parse_args()
    replacements = {
        'PAYLOAD': ROOT/'.release/windows/家中物品/speech',
        'WAV': args.wav.resolve(),
        'HOST': ROOT/'desktop/windows/SpeechHost.cs',
        'COMMON': ROOT/'desktop/windows/SyncCommon.cs',
        'PROBE': ROOT/'test/WindowsDictationProbe.cs',
    }
    script = SCRIPT
    for slot, path in replacements.items():
        script = script.replace('__'+slot+'__', win(path).replace("'", "''"))
    encoded = base64.b64encode(script.encode('utf-16le')).decode()
    subprocess.run([PS, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded], check=True, timeout=80)

if __name__ == '__main__':
    main()
