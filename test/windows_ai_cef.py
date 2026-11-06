#!/usr/bin/env python3
"""Real CEF/Windows AI integration, using a disposable copy of the existing runtime."""
import base64,os
from pathlib import Path
import subprocess
from windows_desktop import SCRIPT as DESKTOP_SCRIPT, win

ROOT=Path(__file__).resolve().parents[1]
PS='/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'
FRAME='''<!doctype html><meta charset="utf-8"><script>
let received=false;window.addEventListener('household-ai-response',()=>received=true);
const available=typeof CefSharp?.PostMessage==='function';
if(available){for(const [action,body] of [['config.get',{}],['config.save',{version:1,active_profile_id:null,profiles:[]}]])CefSharp.PostMessage(JSON.stringify({channel:'household-ai-v1',id:'child_'+action.replace('.','_'),request:JSON.stringify({action,body})}));}
setTimeout(()=>parent.postMessage({aiFrameProbe:true,origin:location.origin,postMessageAvailable:available,received},'*'),700);
</script>'''


def main():
    output=Path(os.environ.get('HOME_INVENTORY_CEF_OUTPUT',ROOT/'.release/v170-stage3-cef')).resolve();output.mkdir(exist_ok=True)
    package=Path(os.environ.get('HOME_INVENTORY_TEST_PACKAGE',ROOT/'.release/windows/家中物品')).resolve()
    replacement=Path(os.environ.get('HOME_INVENTORY_TEST_EXE',package/'家中物品.exe')).resolve()
    assert (package/'.package-build').is_file() and not list((package/'data').iterdir())
    # Reuse only the process/health-check helpers from the established desktop runner.
    script=DESKTOP_SCRIPT[:DESKTOP_SCRIPT.index('try {\n $null=New-Item -ItemType Directory -Path $work')]
    script+=r'''
try {
 $null=New-Item -ItemType Directory -Path $work
 Copy-Item -LiteralPath $source -Destination $root -Recurse
 Copy-Item -LiteralPath '__REPLACEMENT__' -Destination $exe -Force
 Remove-Item -LiteralPath (Join-Path $root 'app/public/app') -Recurse -Force
 Copy-Item -LiteralPath '__WEB__' -Destination (Join-Path $root 'app/public/app') -Recurse
 Remove-Item -LiteralPath (Join-Path $root 'app/server') -Recurse -Force
 Copy-Item -LiteralPath '__SERVER__' -Destination (Join-Path $root 'app/server') -Recurse
 Copy-Item -LiteralPath '__INDEX__' -Destination (Join-Path $root 'app/public/index.php') -Force
 [IO.File]::WriteAllText((Join-Path $root 'app/public/__ai_frame.html'),[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__FRAME__')),[Text.Encoding]::UTF8)
 $service=Start-Child $exe '--no-browser';Wait-Healthy $service
 $probeExe=Join-Path $root 'DesktopProbe.exe'
 $compiler=Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
 $args=@('/nologo','/target:winexe','/platform:x64','/optimize+','/codepage:65001',('/win32manifest:'+$manifest),('/win32icon:'+$icon),('/resource:'+$icon+',HomeInventory.AppIcon'),('/out:'+$probeExe))
 foreach($reference in @('System.dll','System.Core.dll','System.Drawing.dll','System.Windows.Forms.dll','System.Web.Extensions.dll')){$args+=('/r:'+$reference)}
 foreach($reference in @('CefSharp.dll','CefSharp.Core.dll','CefSharp.WinForms.dll')){$args+=('/r:'+(Join-Path $root $reference))}
 $args+=('/r:'+$exe);$args+=$probeSource
 & $compiler @args
 if($LASTEXITCODE -ne 0){throw 'AI CEF probe compilation failed'}
 $js=Join-Path $work 'probe.js';[IO.File]::WriteAllText($js,[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__JAVASCRIPT__')),[Text.Encoding]::UTF8)
 foreach($phase in @('first','restart')){
  $report=Join-Path $work ($phase+'.json')
  $probeArguments='"'+$script:base+'/settings?phase='+$phase+$script:ownerFragment+'" "'+(Join-Path $root 'data')+'" "'+$report+'" "'+$js+'" "unused" --ai-frame-probe'
  $probe=Start-Child $probeExe $probeArguments
  if(-not $probe.WaitForExit(110000)){throw 'AI CEF probe timed out'}
  if(-not(Test-Path -LiteralPath $report)){throw ('AI CEF report missing: '+$probe.StandardError.ReadToEnd())}
  Copy-Item -LiteralPath $report -Destination (Join-Path $output ($phase+'.json')) -Force
  if(Test-Path -LiteralPath (Join-Path $work 'desktop.png')){Copy-Item -LiteralPath (Join-Path $work 'desktop.png') -Destination (Join-Path $output ($phase+'.png')) -Force}
  $result=[IO.File]::ReadAllText($report,[Text.Encoding]::UTF8)|ConvertFrom-Json
  foreach($message in $result.checks){Check $true ([string]$message)}
  if($result.error){throw $result.error}
  Check ($probe.ExitCode -eq 0) ('actual CEF '+$phase+' process completes successfully')
  $probe.Dispose();$probe=$null
 }
 $ai=Join-Path $root 'data/ai'
 $plain=[IO.File]::ReadAllText((Join-Path $ai 'ai-config.json'))
 Check (-not $plain.Contains('synthetic-cef-key-only')) 'native config file contains no plaintext key'
 $files=@(Get-ChildItem -LiteralPath $ai -File)
 Check (@($files|Where-Object {$_.Name -like 'key-*.bin'}).Count -eq 1) 'native key has its own protected blob'
 foreach($file in $files){
  $text=[Text.Encoding]::UTF8.GetString([IO.File]::ReadAllBytes($file.FullName))
  Check (-not $text.Contains('synthetic-cef-key-only') -and -not $text.Contains('合成聊天')) ('AI file has no plaintext key or chat: '+$file.Name)
 }
 Write-Output ($script:count.ToString()+' actual Windows AI CEF checks passed (no provider network).')
} finally {
 Stop-Child $probe;Stop-Child $service
 if($phpId -gt 0){$php=Get-Process -Id $phpId -ErrorAction SilentlyContinue;if($null -ne $php){$php.Kill();$php.WaitForExit()}}
 if(Test-Path -LiteralPath $work){Remove-Item -LiteralPath $work -Recurse -Force}
}
'''
    values={'PACKAGE':win(package),'PROBE_SOURCE':win(ROOT/'test/DesktopProbe.cs'),'WINDOW_SOURCE':win(ROOT/'desktop/windows/DesktopWindow.cs'),'MANIFEST':win(ROOT/'desktop/windows/app.manifest'),'ICON':win(ROOT/'desktop/windows/app.ico'),'OUTPUT':win(output),'REPLACEMENT':win(replacement),'WEB':win(Path(os.environ.get('HOME_INVENTORY_TEST_WEB',package/'app/public/app')).resolve()),'SERVER':win(ROOT/'server'),'INDEX':win(ROOT/'public/index.php'),'FRAME':base64.b64encode(FRAME.encode()).decode(),'JAVASCRIPT':base64.b64encode((ROOT/'test/v170_ai_cef.js').read_bytes()).decode()}
    for key,value in values.items():script=script.replace('__'+key+'__',value.replace("'","''"))
    entry='$ProgressPreference="SilentlyContinue";[Console]::InputEncoding=New-Object Text.UTF8Encoding($false);[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false);try{&([ScriptBlock]::Create([Console]::In.ReadToEnd()))}catch{[Console]::Error.WriteLine($_.Exception.ToString());exit 1}'
    subprocess.run([PS,'-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(entry.encode('utf-16le')).decode()],input=script.encode(),check=True,timeout=250)


if __name__=='__main__':main()
