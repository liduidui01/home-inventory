#!/usr/bin/env python3
"""Exercise the actual Windows bridge/TLS helper with disposable synthetic data."""
import argparse
import base64
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=r'''
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$source='__PAYLOAD__';$compiled='__COMPILED__';$common='__COMMON__';$probe='__PROBE__';$server='__SERVER__'
$parent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$work=Join-Path $parent ('HomeInventory-SyncSmoke-'+[Guid]::NewGuid().ToString('N'))
$process=$null
try{
 $null=New-Item -ItemType Directory -Path $work
 $null=New-Item -ItemType Directory -Path (Join-Path $work 'runtime')
 $null=New-Item -ItemType Directory -Path (Join-Path $work 'app')
 Copy-Item -LiteralPath (Join-Path $source 'runtime/php') -Destination (Join-Path $work 'runtime/php') -Recurse
 Copy-Item -LiteralPath $server -Destination (Join-Path $work 'app/server') -Recurse
 foreach($name in @('家中物品.exe','HomeInventory.Sync.exe')){Copy-Item -LiteralPath (Join-Path $compiled $name) -Destination (Join-Path $work $name)}
 foreach($name in @('CefSharp.dll','CefSharp.Core.dll','CefSharp.WinForms.dll')){Copy-Item -LiteralPath (Join-Path $source $name) -Destination (Join-Path $work $name)}
 $fixture=@'
<?php
require __DIR__.'/app/server/Store.php';
$store=new Household\Store(getenv('HOME_INVENTORY_DATA'));
if($argv[1]==='add')$store->saveItem(['name'=>'本机确认期间新增','quantity'=>1]);
elseif($argv[1]==='remove')foreach($store->all('SELECT id FROM members WHERE id<>1') as $m)$store->removeMember((int)$m['id']);
elseif($argv[1]==='removeLatest')$store->removeMember((int)$store->one('SELECT MAX(id) AS id FROM members')['id']);
'@
 [IO.File]::WriteAllText((Join-Path $work 'fixture.php'),$fixture,(New-Object Text.UTF8Encoding($false)))
 $compiler=Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
 $exe=Join-Path $work 'SyncProbe.exe'
 & $compiler /nologo /target:exe /platform:x64 /codepage:65001 ('/out:'+$exe) /reference:System.Web.Extensions.dll /reference:System.Drawing.dll ('/reference:'+(Join-Path $work '家中物品.exe')) $common $probe
 if($LASTEXITCODE -ne 0){throw 'TLS probe compilation failed'}
 $info=New-Object Diagnostics.ProcessStartInfo;$info.FileName=$exe;$info.Arguments='"'+(Join-Path $work '合成数据')+'"';$info.WorkingDirectory=$work
 $info.UseShellExecute=$false;$info.CreateNoWindow=$true;$info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
 $info.StandardOutputEncoding=New-Object Text.UTF8Encoding($false);$info.StandardErrorEncoding=New-Object Text.UTF8Encoding($false)
 $process=[Diagnostics.Process]::Start($info)
 $stdout=$process.StandardOutput.ReadToEndAsync();$stderr=$process.StandardError.ReadToEndAsync()
 if(-not $process.WaitForExit(240000)){$process.Kill();throw 'TLS test timed out'}
 Write-Output $stdout.Result
 if($process.ExitCode -ne 0){Write-Output $stderr.Result;throw ('TLS test failed: '+$process.ExitCode)}
}finally{
 if($null -ne $process -and -not $process.HasExited){$process.Kill();$process.WaitForExit()}
 Start-Sleep -Milliseconds 700
 if((Test-Path -LiteralPath $work) -and ([IO.Path]::GetDirectoryName($work) -eq $parent) -and ([IO.Path]::GetFileName($work) -match '^HomeInventory-SyncSmoke-[a-f0-9]{32}$')){Remove-Item -LiteralPath $work -Recurse -Force}
}
'''

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload',type=Path,default=ROOT/'.release/windows/家中物品')
    parser.add_argument('--compiled',type=Path,help='Optional separately compiled binaries; defaults to the tested payload')
    args=parser.parse_args()
    win=lambda p:subprocess.check_output(['wslpath','-w',str(p.resolve())],text=True).strip().replace("'","''")
    script=SCRIPT
    for name,path in {'PAYLOAD':args.payload,'COMPILED':args.compiled or args.payload,'COMMON':ROOT/'desktop/windows/SyncCommon.cs','PROBE':ROOT/'test/WindowsSyncProbe.cs','SERVER':ROOT/'server'}.items():script=script.replace('__'+name+'__',win(path))
    entry="[Console]::InputEncoding=New-Object Text.UTF8Encoding($false);[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false);try{&([ScriptBlock]::Create([Console]::In.ReadToEnd()))}catch{[Console]::Error.WriteLine($_.Exception.ToString());exit 1}"
    command=base64.b64encode(entry.encode('utf-16le')).decode()
    result=subprocess.run(['/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-NonInteractive','-EncodedCommand',command],input=script.encode(),capture_output=True,timeout=300)
    print(result.stdout.decode('utf-8',errors='replace'),end='')
    if result.returncode:print(result.stderr.decode('utf-8',errors='replace'));raise SystemExit(result.returncode)

if __name__=='__main__':main()
