#!/usr/bin/env python3
"""Run PHP AI action smoke checks with the bundled Windows runtime in owned temp files."""
import argparse
import base64
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=r'''
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$payload='__PAYLOAD__';$server='__SERVER__';$probeSource='__PROBE__'
$parent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$work=Join-Path $parent ('HomeInventory-AiActions-'+[Guid]::NewGuid().ToString('N'))
$phpRoot=Join-Path $work 'runtime/php';$data=Join-Path $work '合成AI数据'
$process=$null;$script:checks=0
function Check([bool]$condition,[string]$message){if(-not $condition){throw ('FAILED '+$message)};$script:checks++;Write-Output ('PASS '+$message)}
function Invoke-Ai([string]$operation,[hashtable]$values=@{},[bool]$expectFailure=$false){
 $request=@{operation=$operation};foreach($key in $values.Keys){$request[$key]=$values[$key]}
 $info=New-Object Diagnostics.ProcessStartInfo
 $info.FileName=Join-Path $phpRoot 'php.exe';$info.Arguments='-c "'+(Join-Path $phpRoot 'php.ini')+'" "'+(Join-Path $work 'test/v170_ai_probe.php')+'"'
 $info.WorkingDirectory=$phpRoot;$info.UseShellExecute=$false;$info.CreateNoWindow=$true
 $info.EnvironmentVariables['HOME_INVENTORY_AI_TEST_DATA']=$data
 $info.RedirectStandardInput=$true;$info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
 $info.StandardOutputEncoding=New-Object Text.UTF8Encoding($false);$info.StandardErrorEncoding=New-Object Text.UTF8Encoding($false)
 $script:process=[Diagnostics.Process]::Start($info)
 try{
  $stdout=$script:process.StandardOutput.ReadToEndAsync();$stderr=$script:process.StandardError.ReadToEndAsync()
  $bytes=(New-Object Text.UTF8Encoding($false)).GetBytes(($request|ConvertTo-Json -Depth 100 -Compress))
  $script:process.StandardInput.BaseStream.Write($bytes,0,$bytes.Length);$script:process.StandardInput.BaseStream.Flush();$script:process.StandardInput.Close()
  if(-not $script:process.WaitForExit(15000)){$script:process.Kill();throw 'Windows PHP AI operation timed out'}
  if($script:process.ExitCode -ne 0){throw ('Windows PHP failed: '+$stderr.Result)}
  $result=$stdout.Result|ConvertFrom-Json
  if($expectFailure){if($result.ok){throw 'Expected AI action rejection'}}elseif(-not $result.ok){throw ('AI action failed: '+$stdout.Result)}
  return $result
 }finally{if(-not $script:process.HasExited){$script:process.Kill();$script:process.WaitForExit()};$script:process.Dispose();$script:process=$null}
}
try{
 $null=New-Item -ItemType Directory -Path $work
 $null=New-Item -ItemType Directory -Path (Join-Path $work 'runtime')
 $null=New-Item -ItemType Directory -Path (Join-Path $work 'test')
 $null=New-Item -ItemType Directory -Path $data
 Copy-Item -LiteralPath (Join-Path $payload 'runtime/php') -Destination $phpRoot -Recurse
 Copy-Item -LiteralPath $server -Destination (Join-Path $work 'server') -Recurse
 Copy-Item -LiteralPath $probeSource -Destination (Join-Path $work 'test/v170_ai_probe.php')
 [IO.File]::WriteAllText((Join-Path $data '.ai-test-owned'),'Synthetic Windows AI action checks only',(New-Object Text.UTF8Encoding($false)))
 $sentinel=Join-Path $data 'synthetic-sentinel.txt';[IO.File]::WriteAllText($sentinel,'Do not change synthetic local files',(New-Object Text.UTF8Encoding($false)))
 $sentinelHash=(Get-FileHash -LiteralPath $sentinel -Algorithm SHA256).Hash
 $context=Invoke-Ai 'context';$generation=[string]$context.data.generation
 Check ($generation -match '^[a-f0-9]{32}$') 'bundled Windows PHP initializes an opaque AI generation'
 $original=(Invoke-Ai 'backup').data
 $document=@{format='household-import';version=1;metadata=@();items=@(@{name='合成橘子';quantity=5;unit='个';category='食品';location='合成冰箱 / 冷藏'})}
 $input=@{generation=$generation;mode='daily';document=$document}
 $preview=Invoke-Ai 'preview' @{body=$input}
 Check ($preview.data.can_commit -and $preview.data.hash -match '^[a-f0-9]{64}$') 'Windows PHP previews the Unicode item document'
 Check (((Invoke-Ai 'backup').data.data|ConvertTo-Json -Depth 100 -Compress) -eq ($original.data|ConvertTo-Json -Depth 100 -Compress)) 'AI preview changes no family table'
 $commit=@{generation=$generation;mode='daily';document=$document;request_id='windows_first';preview_hash=$preview.data.hash}
 $first=(Invoke-Ai 'commit' @{body=$commit}).data
 Check ($first.status -eq 'committed' -and @($first.item_ids).Count -eq 1 -and $first.item_ids[0] -gt 0) 'Windows PHP atomically commits one item and returns its real ID'
 Check ($first.items[0].name -eq '合成橘子' -and $first.items[0].quantity -eq 5 -and $first.items[0].location -eq '合成冰箱 / 冷藏') 'receipt name, quantity and location match the saved Unicode data'
 $saved=(Invoke-Ai 'backup').data
 Check (@($saved.data.items).Count -eq 1 -and $saved.data.items[0].quantity -eq 5) 'actual bundled SQLite contains the committed quantity'
 $retry=(Invoke-Ai 'commit' @{body=$commit}).data
 Check ($retry.item_ids[0] -eq $first.item_ids[0] -and @((Invoke-Ai 'backup').data.data.items).Count -eq 1) 'same-request retry returns the original item without duplicating inventory'
 Check ($retry.can_undo) 'retry preserves the unique undo point'
 $nextPreview=(Invoke-Ai 'preview' @{body=$input}).data
 $secondBody=@{generation=$generation;mode='daily';document=$document;request_id='windows_second';preview_hash=$nextPreview.hash}
 $second=(Invoke-Ai 'commit' @{body=$secondBody}).data
 Check ($second.item_ids[0] -ne $first.item_ids[0] -and @((Invoke-Ai 'backup').data.data.items).Count -eq 2) 'new request ID appends an identical purchase separately'
 Check (-not (Invoke-Ai 'action' @{id='windows_first';generation=$generation}).data.can_undo) 'only the latest Windows AI batch can be undone'
 $undone=(Invoke-Ai 'undo' @{id='windows_second';body=@{generation=$generation}}).data
 Check ($undone.status -eq 'undone' -and @((Invoke-Ai 'backup').data.data.items).Count -eq 1) 'undo removes only the latest batch'
 $afterUndo=(Invoke-Ai 'backup').data.data|ConvertTo-Json -Depth 100 -Compress
 $repeated=(Invoke-Ai 'undo' @{id='windows_second';body=@{generation=$generation}}).data
 Check ($repeated.status -eq 'undone' -and ((Invoke-Ai 'backup').data.data|ConvertTo-Json -Depth 100 -Compress) -eq $afterUndo) 'repeated undo is idempotent'
 $old=Invoke-Ai 'undo' @{id='windows_first';body=@{generation=$generation}} $true
 Check ($old.code -eq 'AI_NOT_LATEST') 'undo does not revive an older batch eligibility'
 $null=Invoke-Ai 'restore' @{body=$original}
 $nextGeneration=(Invoke-Ai 'context').data.generation
 Check ($nextGeneration -ne $generation -and @((Invoke-Ai 'backup').data.data.items).Count -eq 0) 'whole restore rotates AI generation and restores the original empty household'
 $stale=Invoke-Ai 'undo' @{id='windows_first';body=@{generation=$generation}} $true
 Check ($stale.code -eq 'AI_STALE_GENERATION' -and @((Invoke-Ai 'backup').data.data.items).Count -eq 0) 'old-generation undo cannot change restored records'
 Check ((Get-FileHash -LiteralPath $sentinel -Algorithm SHA256).Hash -eq $sentinelHash) 'AI commit, undo and restore leave unrelated local files unchanged'
 Write-Output ($script:checks.ToString()+' bundled Windows PHP AI action checks passed; only synthetic temporary files were used.')
}finally{
 if($null -ne $process -and -not $process.HasExited){$process.Kill();$process.WaitForExit()}
 if((Test-Path -LiteralPath $work) -and ([IO.Path]::GetDirectoryName($work) -eq $parent) -and ([IO.Path]::GetFileName($work) -match '^HomeInventory-AiActions-[a-f0-9]{32}$')){Remove-Item -LiteralPath $work -Recurse -Force}
}
'''


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload',type=Path,default=ROOT/'.release/windows/家中物品')
    args=parser.parse_args()
    win=lambda p:subprocess.check_output(['wslpath','-w',str(p.resolve())],text=True).strip().replace("'","''")
    script=SCRIPT
    for name,path in {'PAYLOAD':args.payload,'SERVER':ROOT/'server','PROBE':ROOT/'test/v170_ai_probe.php'}.items():script=script.replace('__'+name+'__',win(path))
    entry="[Console]::InputEncoding=New-Object Text.UTF8Encoding($false);[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false);try{&([ScriptBlock]::Create([Console]::In.ReadToEnd()))}catch{[Console]::Error.WriteLine($_.Exception.ToString());exit 1}"
    result=subprocess.run(['/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(entry.encode('utf-16le')).decode()],input=script.encode(),capture_output=True,timeout=180)
    print(result.stdout.decode('utf-8',errors='replace'),end='')
    if result.returncode:print(result.stderr.decode('utf-8',errors='replace'));raise SystemExit(result.returncode)


if __name__=='__main__':main()
