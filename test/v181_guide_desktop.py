#!/usr/bin/env python3
"""Focused real bundled Windows CEF guide saving, with automated CEF chooser callbacks."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess

from windows_desktop import SCRIPT as DESKTOP_SCRIPT, win

ROOT = Path(__file__).resolve().parents[1]
PS = '/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'
JAVASCRIPT = r'''
(async()=>{
 const result={done:false,checks:[],error:''};window.__desktopResult=result;
 const check=(ok,message)=>{if(!ok)throw Error(message);result.checks.push(message)};
 const wait=async(test,message)=>{const end=Date.now()+12000;while(Date.now()<end){if(test())return;await new Promise(r=>setTimeout(r,80))}throw Error(message)};
 const button=text=>[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===text);
 const click=async el=>{if(!el)throw Error('Missing click target');el.scrollIntoView({block:'center',behavior:'instant'});await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));const b=el.getBoundingClientRect();await desktopProbe.clickAt(Math.floor(b.left+b.width/2),Math.floor(b.top+b.height/2))};
 const backup=async()=>(await (await fetch('/api/v1/backup')).json()).data;
 try{
  await wait(()=>button('配置指南'),'AI guide button did not render');await CefSharp.BindObjectAsync('desktopProbe');
  const before=await backup();result.household_tables=Object.keys(before).length;
  check(document.querySelector('[data-section="ai"]').getAttribute('aria-current')==='page','AI section opens in the actual product desktop window');
  let guideLoaded=false;document.addEventListener('load',event=>{if(event.target.matches?.('.ai-guide-frame'))guideLoaded=true},true);
  await click(button('配置指南'));await wait(()=>document.querySelector('.ai-guide-frame'),'Guide modal did not open');
  await wait(()=>guideLoaded,'Bundled offline guide iframe did not load');
  const frame=document.querySelector('.ai-guide-frame');
  check(new URL(frame.src).origin===location.origin&&(await (await fetch(frame.src)).text()).includes('Anthropic'),'configuration guide loads its local bundled HTML iframe in real CEF');
  await click(button('下载离线 HTML'));await wait(()=>window.__guideNative?.html&&window.__guideNative.status.startsWith('已保存：'),'HTML did not save through native handler');
  check(window.__guideNative.dialogs.length===1&&window.__guideNative.dialogs[0].valid,'HTML requests the real product save chooser and completes to an isolated path');
  await wait(()=>!button('下载 Markdown').disabled,'Markdown remained busy');await click(button('下载 Markdown'));
  await wait(()=>window.__guideNative?.markdown&&window.__guideNative.status.includes('saved-guide.md'),'Markdown did not save through native handler');
  check(window.__guideNative.dialogs.length===2&&window.__guideNative.dialogs[1].valid,'Markdown requests the real product save chooser and completes to an isolated path');
  await wait(()=>!button('下载离线 HTML').disabled,'HTML remained busy');await click(button('下载离线 HTML'));
  await wait(()=>window.__guideNative?.dialogs.length===3&&window.__guideNative.status==='已取消保存。','Native cancellation status did not arrive');
  const native=window.__guideNative;result.cancel_native_status=native.status;
  result.cancel_page_status=document.querySelector('.ai-guide-entry [role="status"]')?.textContent||'';
  check(native.dialogs[2].cancelled&&!native.cancelledFile,'cancelling the third native save chooser creates no download file');
  check(!native.status.includes('已保存')&&!/已保存|保存成功/.test(result.cancel_page_status),'native and page statuses make no false saved claim after cancellation');
  check(native.downloadHandler==='HomeInventory.Desktop.DesktopWindow+NativeDownloads'&&native.requestHandler==='HomeInventory.Desktop.DesktopWindow+LocalNavigation','actual product download handler and origin navigation checks remain installed');
  await click(document.querySelector('dialog[open] button[aria-label="关闭"]'));await wait(()=>!document.querySelector('dialog[open]'),'Guide did not close');
  document.querySelector('.main-nav a[href="/items"]').click();await wait(()=>button('登记物品'),'Inventory did not render after cancel');
  check(true,'application remains usable after save chooser cancellation');
  check(JSON.stringify(await backup())===JSON.stringify(before),'guide saves and cancellation preserve every household table');
 }catch(error){result.error=String(error.stack||error)}finally{result.done=true}
})();
'''


def main():
    package = ROOT/'.release/windows/家中物品'
    output = Path(os.environ.get('HOME_INVENTORY_GUIDE_OUTPUT', ROOT/'.release/v181-final-windows-guide')).resolve()
    output.mkdir(parents=True, exist_ok=True)
    assert (package/'.package-build').is_file() and not list((package/'data').iterdir())
    hashes = {}
    for extension, reviewed in [('html',ROOT/'docs/ai-connection-guide.html'),('md',ROOT/'docs/AI-CONNECTION-GUIDE.md')]:
        bundled=package/f'app/public/app/ai-connection-guide.{extension}'
        assert bundled.read_bytes()==reviewed.read_bytes(), 'Bundled guide differs from reviewed guide'
        hashes[extension]=hashlib.sha256(reviewed.read_bytes()).hexdigest()
    script=DESKTOP_SCRIPT[:DESKTOP_SCRIPT.index('try {\n $null=New-Item -ItemType Directory -Path $work')]
    script=script.replace('HomeInventory-DesktopSmoke-','HomeInventory-GuideSmoke-')
    script+=r'''
$defaultData=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'HomeInventory/data/household.db'
$beforeHash=if(Test-Path -LiteralPath $defaultData){(Get-FileHash -LiteralPath $defaultData -Algorithm SHA256).Hash}else{''}
$ownedProcessIds=@();$result=$null;$success=$false
try {
 $null=New-Item -ItemType Directory -Path $work
 Copy-Item -LiteralPath $source -Destination $root -Recurse
 $service=Start-Child $exe '--no-browser';Wait-Healthy $service
 $probeExe=Join-Path $root 'GuideDesktopProbe.exe'
 $compiler=Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
 $args=@('/nologo','/target:winexe','/platform:x64','/optimize+','/codepage:65001',('/win32manifest:'+$manifest),('/out:'+$probeExe))
 foreach($reference in @('System.dll','System.Core.dll','System.Drawing.dll','System.Windows.Forms.dll','System.Web.Extensions.dll')){$args+=('/r:'+$reference)}
 foreach($reference in @('CefSharp.dll','CefSharp.Core.dll','CefSharp.WinForms.dll')){$args+=('/r:'+(Join-Path $root $reference))}
 $args+=('/r:'+$exe);$args+=$probeSource
 & $compiler @args
 if($LASTEXITCODE -ne 0){throw 'Guide CEF probe compilation failed'}
 $js=Join-Path $work 'guide.js';$report=Join-Path $work 'report.json'
 [IO.File]::WriteAllText($js,[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__JAVASCRIPT__')),[Text.UTF8Encoding]::new($false))
 $probe=Start-Child $probeExe ('"'+$script:base+'/settings?section=ai'+$script:ownerFragment+'" "'+(Join-Path $root 'data')+'" "'+$report+'" "'+$js+'"')
 if(-not $probe.WaitForExit(90000)){throw 'Guide CEF probe did not return'}
 if(-not(Test-Path -LiteralPath $report)){throw ('Guide report missing: '+$probe.StandardError.ReadToEnd())}
 Copy-Item -LiteralPath $report -Destination (Join-Path $output 'report.json') -Force
 $result=Get-Content -LiteralPath $report -Raw -Encoding UTF8|ConvertFrom-Json
 foreach($message in $result.checks){Check $true ([string]$message)}
 if($result.error){throw $result.error}
 Check ($probe.ExitCode -eq 0) 'focused real CEF guide probe exits successfully'
 Check (@($result.dialogs|Where-Object {$_.mode -eq 'Save' -and $_.valid}).Count -eq 3 -and @($result.dialogs|Where-Object {$_.cancelled}).Count -eq 1) 'three native save chooser requests comprise two saves and one cancellation'
 foreach($extension in @('html','md')){
  $saved=Join-Path $work ('saved-guide.'+$extension);$bundled=Join-Path $root ('app/public/app/ai-connection-guide.'+$extension)
  Check ((Get-FileHash -LiteralPath $saved -Algorithm SHA256).Hash -eq (Get-FileHash -LiteralPath $bundled -Algorithm SHA256).Hash) ('downloaded '+$extension+' bytes match the reviewed bundled guide exactly')
  Copy-Item -LiteralPath $saved -Destination $output -Force
 }
 Check (-not(Test-Path -LiteralPath (Join-Path $work 'cancelled-guide.html'))) 'cancelled chooser leaves no file'
 $success=$true
} finally {
 foreach($process in @($probe,$service)){if($null -ne $process){try{$ownedProcessIds+=@($process.Id)+@(Descendants $process.Id)}catch{}}}
 Stop-Child $probe;Stop-Child $service
 if($phpId -gt 0){$ownedProcessIds+=$phpId;$php=Get-Process -Id $phpId -ErrorAction SilentlyContinue;if($null -ne $php){$php.Kill();$php.WaitForExit()}}
 for($i=0;$i -lt 50 -and -not(Gone $ownedProcessIds);$i++){Start-Sleep -Milliseconds 100}
 if(Test-Path -LiteralPath $work){
  $full=[IO.Path]::GetFullPath($work)
  if([IO.Path]::GetDirectoryName($full).TrimEnd('\') -ne $tempParent -or [IO.Path]::GetFileName($full) -notmatch '^HomeInventory-GuideSmoke-[a-f0-9]{32}$'){throw 'Unexpected guide cleanup directory'}
  for($i=0;$i -lt 50;$i++){try{Remove-Item -LiteralPath $work -Recurse -Force;break}catch{if($i -eq 49){throw};Start-Sleep -Milliseconds 200}}
 }
 $afterHash=if(Test-Path -LiteralPath $defaultData){(Get-FileHash -LiteralPath $defaultData -Algorithm SHA256).Hash}else{''}
 Check ($beforeHash -eq $afterHash) 'real default household database remains byte-identical'
 Check ((Gone $ownedProcessIds) -and -not(Test-Path -LiteralPath $work)) 'temporary guide app, processes, data, profile and download directory are cleaned'
 $summary=[ordered]@{passed=$success;checks=$script:count;work=$work;work_absent=!(Test-Path -LiteralPath $work);owned_processes_absent=(Gone $ownedProcessIds);default_database_unchanged=($beforeHash -eq $afterHash);default_database_sha256=$afterHash;report=$result;chooser_method='Automated CEF IFileDialogCallback selection/cancellation; not manual Windows OS dialog interaction';product_handlers_replaced=$false}
 [IO.File]::WriteAllText((Join-Path $output 'summary.json'),($summary|ConvertTo-Json -Depth 30),[Text.UTF8Encoding]::new($false))
}
Write-Output ($script:count.ToString()+' focused Windows guide checks passed using disposable local data.')
'''
    values={'PACKAGE':win(package),'PROBE_SOURCE':win(ROOT/'test/GuideDesktopProbe.cs'),'WINDOW_SOURCE':win(ROOT/'desktop/windows/DesktopWindow.cs'),'MANIFEST':win(ROOT/'desktop/windows/app.manifest'),'ICON':win(ROOT/'desktop/windows/app.ico'),'OUTPUT':win(output),'JAVASCRIPT':base64.b64encode(JAVASCRIPT.encode()).decode()}
    for key,value in values.items():script=script.replace('__'+key+'__',value)
    entry='$ProgressPreference="SilentlyContinue";[Console]::InputEncoding=New-Object Text.UTF8Encoding($false);[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false);try{&([ScriptBlock]::Create([Console]::In.ReadToEnd()))}catch{[Console]::Error.WriteLine($_.Exception.ToString());exit 1}'
    result=subprocess.run([PS,'-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(entry.encode('utf-16le')).decode()],input=script.encode(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=200)
    print(result.stdout.decode('utf-8',errors='replace'),end='',flush=True)
    summary=output/'summary.json'
    if summary.is_file():
        saved=json.loads(summary.read_text(encoding='utf-8-sig'));saved['reviewed_guide_sha256']=hashes
        output.with_suffix('.json').write_text(json.dumps(saved,ensure_ascii=False,indent=2)+'\n')
    if result.returncode:
        if (output/'report.json').is_file():print((output/'report.json').read_text(encoding='utf-8-sig'))
        raise SystemExit(result.returncode)


if __name__=='__main__':
    main()
