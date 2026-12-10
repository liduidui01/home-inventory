#!/usr/bin/env python3
"""Exercise the real WinForms/CEF desktop package using isolated synthetic data.

Requires WSL and the existing Windows PowerShell/C# compiler. A disposable copy is
created on the Windows local temporary disk and removed in finally. No personal
database, browser profile, execution policy, or remote debug port is used.
"""
import argparse
import base64
import os
from pathlib import Path
import subprocess

from windows_package import workbook

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = Path('/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe')


JAVASCRIPT = r'''
(async () => {
  const checks = [], result = {done:false, checks, error:''};
  window.__desktopResult = result;
  const wait = async (test, message, timeout = 15000) => {
    const end = Date.now()+timeout;
    while(Date.now()<end) { if(test())return; await new Promise(r=>setTimeout(r,80)); }
    throw Error(message);
  };
  const check = (value,message) => { if(!value)throw Error(message); checks.push(message); };
  const button = text => [...document.querySelectorAll('button')].find(b=>b.textContent.trim()===text);
  const field = (name,value) => { const el=document.querySelector(`[name="${name}"]`); if(!el)throw Error('Missing '+name); el.value=value; el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true})); };
  const realClick = async element => {
    element.scrollIntoView({block:'center',behavior:'instant'});
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    const bounds=element.getBoundingClientRect();
    await desktopProbe.clickAt(Math.floor(bounds.left+bounds.width/2),Math.floor(bounds.top+bounds.height/2));
  };
  const getState = async () => (await fetch('/api/v1/state')).json();
  try {
    await wait(()=>document.querySelector('.page-add'),'Inventory page did not render in embedded CEF');
    await CefSharp.BindObjectAsync('desktopProbe');
    result.viewport={width:innerWidth,height:innerHeight,scale:devicePixelRatio};
    check(innerWidth>=700&&innerHeight>=400,'embedded renderer fills a usable desktop viewport');
    check(!!document.querySelector('.sidebar-profile[href="/settings"]'),'embedded Chromium renders the household navigation');
    check(document.documentElement.scrollWidth<=window.innerWidth+2,'desktop page fits its window without horizontal overflow');
    const dark=window.householdSystemDark, reduced=window.householdReduceMotion;
    window.householdSystemDark=true;window.householdReduceMotion=true;
    window.dispatchEvent(new Event('household-theme'));
    const primary=getComputedStyle(document.querySelector('.page-add'));
    check(document.documentElement.dataset.systemTheme==='dark'&&primary.color==='rgb(53, 16, 26)','the host theme signal switches the real renderer to readable dark controls');
    check(document.documentElement.dataset.reducedMotion==='true','the host accessibility signal disables optional animation');
    window.householdSystemDark=dark;window.householdReduceMotion=reduced;
    window.dispatchEvent(new Event('household-theme'));
    document.querySelector('.page-add').click();
    await wait(()=>document.querySelector('dialog[open] [name="name"]'),'Item form did not open');
    field('name','桌面合成旅行杯'); field('quantity','2'); field('location','测试柜子');
    document.querySelector('dialog[open] form').requestSubmit();
    await wait(()=>[...document.querySelectorAll('.item-card h2,.compact-item h2')].some(n=>n.textContent==='桌面合成旅行杯'),'Saved item did not appear');
    check((await getState()).items.some(i=>i.name==='桌面合成旅行杯'&&i.quantity===2),'desktop item form persists Chinese name and quantity');
    await wait(()=>!document.querySelector('dialog[open]'),'Saved inventory form did not close');
    const search=document.querySelector('[name="item-search"]');search.focus();
    check(document.activeElement===search,'embedded search accepts keyboard focus');
    document.querySelector('.sidebar-profile[href="/settings"]').click();
    await wait(()=>document.querySelector('[data-section="data"]'),'Settings did not render');
    document.querySelector('[data-section="data"]').click();
    await wait(()=>document.querySelector('[data-section="data"]').getAttribute('aria-current')==='page','Data settings did not open');
    check(button('下载完整备份').getClientRects().length>0,'backup export is visible in the selected data settings group');
    check(!!document.querySelector('[name="restore-file"]'),'desktop settings expose backup restore selection');

    await wait(()=>!button('下载完整备份').disabled,'Backup action remained disabled');
    await realClick(button('下载完整备份'));
    await wait(()=>window.__desktopFiles?.backup,'JSON backup was not saved through CEF download handler');
    check(true,'JSON backup download completes through the product download handler and CEF save chooser');
    await wait(()=>!button('导出 CSV').disabled,'CSV action remained disabled');
    await realClick(button('导出 CSV'));
    await wait(()=>window.__desktopFiles?.csv,'CSV was not saved through CEF download handler');
    check(true,'CSV export completes through the product download handler and CEF save chooser');

    const details=document.querySelector('input[name="order-import-files"]').closest('details');details.open=true;
    await realClick(document.querySelector('input[name="order-import-files"]').closest('label'));
    await wait(()=>document.querySelector('.order-import-files')?.textContent.includes('合成订单'),'XLSX file chooser did not select the fixture');
    button('预览并自动分类').click();
    await wait(()=>document.querySelector('.order-import-commit button')?.textContent.includes('3 条物品'),'XLSX preview did not include all rows');
    check(document.querySelector('.order-import-table').innerText.includes('棉质衬衫'),'embedded file input reads XLSX and renders all-row preview');
    document.querySelector('.order-import-commit button').click();
    await wait(()=>document.body.innerText.includes('已导入 3 条物品'),'Desktop full import did not finish');
    check((await getState()).items.length===4,'desktop import commits all XLSX rows without losing existing item');

    await wait(()=>!document.querySelector('[name="restore-file"]').disabled,'Restore action remained disabled');
    await realClick(document.querySelector('[name="restore-file"]').closest('label'));
    await wait(()=>[...document.querySelectorAll('dialog[open]')].some(d=>d.textContent.includes('从完整备份恢复')),'Application restore confirmation did not open');
    const confirmation=[...document.querySelectorAll('dialog[open]')].pop();
    [...confirmation.querySelectorAll('button')].find(b=>b.textContent.trim()==='替换并恢复').click();
    await wait(()=>document.body.innerText.includes('备份已恢复'),'Desktop backup restore did not finish');
    const restored=(await getState()).items;
    check(restored.length===1&&restored[0].name==='桌面合成旅行杯','desktop JSON file picker restores the previously saved complete backup');
    check(true,'embedded JavaScript remains usable after native file selections and downloads');

    document.querySelector('.main-nav a[href="/reminders"]').click();
    await wait(()=>button('日历'),'Desktop calendar entry is missing');
    button('日历').click();
    await wait(()=>document.querySelector('.calendar-day[aria-pressed="false"]'),'Calendar dates did not render');
    const day=document.querySelector('.calendar-day[aria-pressed="false"]');
    const chosen=day.getAttribute('aria-label').slice(0,10);
    day.click();
    document.querySelector('.page-add').click();
    await wait(()=>document.querySelector('dialog[open] [name="due_date"]'),'Calendar add form did not open');
    check(document.querySelector('dialog[open] [name="due_date"]').value===chosen,'creating a reminder uses the day selected in the real calendar');
    const name=document.querySelector('dialog[open] [name="name"]');
    name.focus();
    const focusStyle=getComputedStyle(name);
    check(focusStyle.outlineStyle==='none'&&focusStyle.borderTopWidth==='0px'&&focusStyle.boxShadow.includes('inset'),'embedded renderer uses a subtle underline on input focus');
    field('name','桌面合成日历待办');
    document.querySelector('dialog[open] form').requestSubmit();
    await wait(()=>document.querySelector('.calendar-detail li')?.textContent.includes('桌面合成日历待办'),'The new reminder did not appear on its selected calendar date');
    check((await getState()).reminders.some(row=>row.name==='桌面合成日历待办'&&row.due_date===chosen&&row.reminder_time===''),'calendar quick creation persists the date without adding a time');
  } catch(error) { result.error=String(error.stack||error); }
  finally { result.done=true; }
})();
'''


SCRIPT = r'''
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false)
$source='__PACKAGE__'
$probeSource='__PROBE_SOURCE__'
$windowSource='__WINDOW_SOURCE__'
$manifest='__MANIFEST__'
$icon='__ICON__'
$output='__OUTPUT__'
$tempParent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$work=Join-Path $tempParent ('HomeInventory-DesktopSmoke-'+[Guid]::NewGuid().ToString('N'))
$root=Join-Path $work '家中物品 独立窗口'
$env:HOME_INVENTORY_DATA=Join-Path $root 'data'
$exe=Join-Path $root '家中物品.exe'
$main=$null;$service=$null;$probe=$null;$phpId=0;$descendantIds=@();$script:count=0

Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class DesktopNative {
 [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr window,int command);
 [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr window);
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}
'@
function Check([bool]$condition,[string]$message) {
 if(-not $condition){throw ('FAILED '+$message)}
 $script:count++;Write-Output ('PASS '+$message)
}
function Start-Child([string]$file,[string]$arguments) {
 $info=New-Object Diagnostics.ProcessStartInfo
 $info.FileName=$file;$info.Arguments=$arguments;$info.WorkingDirectory=$root
 $info.UseShellExecute=$false;$info.CreateNoWindow=$true
 $info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
 $info.StandardOutputEncoding=[Text.Encoding]::UTF8;$info.StandardErrorEncoding=[Text.Encoding]::UTF8
 $p=New-Object Diagnostics.Process;$p.StartInfo=$info;$null=$p.Start();return $p
}
function Wait-Healthy($process) {
 $stateFile=Join-Path $root 'data/.launcher-state'
 for($i=0;$i -lt 400;$i++) {
  if($process.HasExited){throw ('App exited before health check: '+$process.ExitCode+' '+$process.StandardError.ReadToEnd())}
  if(Test-Path -LiteralPath $stateFile) {
   $lines=[IO.File]::ReadAllLines($stateFile)
   if($lines.Length -ge 3) {
    $script:phpId=[int]$lines[0];$script:base='http://127.0.0.1:'+([int]$lines[2])
    $ownerLine=@($lines|Where-Object {$_.StartsWith('owner_token=')});$script:ownerFragment=if($ownerLine.Count -eq 1){'#owner='+$ownerLine[0].Substring(12)}else{''}
    try { $r=[Net.HttpWebRequest]::Create($script:base+'/api/v1/health');$r.Proxy=$null;$r.Timeout=1500;$a=$r.GetResponse();$a.Dispose();return } catch{}
   }
  }
  Start-Sleep -Milliseconds 100
 }
 $process.Refresh()
 throw ('No healthy app within 40 seconds; window title: '+$process.MainWindowTitle)
}
function Descendants([int]$parent) {
 $ids=@()
 foreach($child in @(Get-CimInstance Win32_Process -Filter ('ParentProcessId = '+$parent))) {
  $ids+=[int]$child.ProcessId;$ids+=@(Descendants ([int]$child.ProcessId))
 }
 return $ids
}
function Gone([int[]]$ids) {
 foreach($id in $ids) { if(Get-Process -Id $id -ErrorAction SilentlyContinue){return $false} };return $true
}
function Stop-Child($p) {
 if($null -ne $p -and -not $p.HasExited){$p.Kill();$p.WaitForExit()}
}
try {
 $null=New-Item -ItemType Directory -Path $work
 Copy-Item -LiteralPath $source -Destination $root -Recurse
 $aiStub=Join-Path $root 'data/ai'
 $null=New-Item -ItemType Directory -Force -Path $aiStub
 [IO.File]::WriteAllBytes((Join-Path $aiStub 'ai-defaults-v1.applied'),[byte[]]@(1))
 $null=New-Item -ItemType Directory -Path (Join-Path $root 'data') -Force
 # Do not launch the user's browser: the default entry must create its own form.
 $main=Start-Child $exe ''
 Wait-Healthy $main
 for($i=0;$i -lt 400;$i++) {
  $main.Refresh()
  if($main.MainWindowHandle -ne [IntPtr]::Zero -and $main.MainWindowTitle -eq '家中物品'){break}
  if($main.HasExited){throw ('Desktop exited: '+$main.StandardError.ReadToEnd())}
  Start-Sleep -Milliseconds 100
 }
 $main.Refresh()
 Check ($main.MainWindowHandle -ne [IntPtr]::Zero -and $main.MainWindowTitle -eq '家中物品') 'default EXE creates its own titled native desktop window'
 $ownWindow=$main.MainWindowHandle
 $descendantIds=@(Descendants $main.Id)
 $cefChildren=@(Get-Process -Id $descendantIds -ErrorAction SilentlyContinue | Where-Object {$_.ProcessName -eq 'CefSharp.BrowserSubprocess'})
 Check ($cefChildren.Count -ge 1) 'independent window starts its bundled Chromium rendering subprocess'
 $null=[DesktopNative]::ShowWindow($ownWindow,6)
 Start-Sleep -Milliseconds 250
 $duplicate=Start-Child $exe ''
 try {
  if(-not $duplicate.WaitForExit(12000)){throw 'Repeated desktop launch did not return'}
  for($i=0;$i -lt 50 -and [DesktopNative]::IsIconic($ownWindow);$i++){Start-Sleep -Milliseconds 100}
  $main.Refresh()
  Check ($duplicate.ExitCode -eq 0 -and -not $main.HasExited -and $main.MainWindowHandle -eq $ownWindow -and -not [DesktopNative]::IsIconic($ownWindow)) 'repeated launch restores the existing desktop window instead of starting another instance'
 } finally {Stop-Child $duplicate;$duplicate.Dispose()}
 $descendantIds=@(Descendants $main.Id)
 Check ($main.CloseMainWindow()) 'native close request is delivered to the desktop form'
 if(-not $main.WaitForExit(20000)){throw 'Closing desktop window did not stop the application'}
 for($i=0;$i -lt 80 -and -not (Gone $descendantIds);$i++){Start-Sleep -Milliseconds 100}
 Check (Gone $descendantIds) 'closing the window stops its PHP server and Chromium subprocesses'

 $service=Start-Child $exe '--no-browser'
 Wait-Healthy $service
 $probeCs=Join-Path $work 'DesktopProbe.cs';$windowCs=Join-Path $work 'DesktopWindow.cs'
 Copy-Item -LiteralPath $probeSource -Destination $probeCs
 Copy-Item -LiteralPath $windowSource -Destination $windowCs
 $probeExe=Join-Path $root 'DesktopProbe.exe'
 $compiler=Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
 $refs=@('System.dll','System.Core.dll','System.Drawing.dll','System.Windows.Forms.dll','System.Web.Extensions.dll')
 $args=@('/nologo','/target:winexe','/platform:x64','/optimize+','/codepage:65001',('/win32manifest:'+$manifest),('/win32icon:'+$icon),('/resource:'+$icon+',HomeInventory.AppIcon'),('/out:'+$probeExe))
 foreach($reference in $refs){$args+=('/r:'+$reference)}
 foreach($reference in @('CefSharp.dll','CefSharp.Core.dll','CefSharp.WinForms.dll')){$args+=('/r:'+(Join-Path $root $reference))}
 $args+=('/r:'+$exe);$args+=$probeCs
 & $compiler @args
 if($LASTEXITCODE -ne 0){throw 'Desktop probe C# compilation failed'}
 $js=Join-Path $work 'probe.js';$fixture=Join-Path $work '合成订单 空格.xlsx';$report=Join-Path $work 'report.json'
 [IO.File]::WriteAllText($js,[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__JAVASCRIPT__')),[Text.Encoding]::UTF8)
 [IO.File]::WriteAllBytes($fixture,[Convert]::FromBase64String('__WORKBOOK__'))
 $probeArguments='"'+$script:base+'/items'+$script:ownerFragment+'" "'+(Join-Path $root 'data')+'" "'+$report+'" "'+$js+'" "'+$fixture+'"'
 $probe=Start-Child $probeExe $probeArguments
 if(-not $probe.WaitForExit(125000)){throw 'Embedded browser probe did not return'}
 if(-not (Test-Path -LiteralPath $report)){throw ('No browser report: '+$probe.StandardError.ReadToEnd())}
 $result=[IO.File]::ReadAllText($report,[Text.Encoding]::UTF8)|ConvertFrom-Json
 [IO.File]::WriteAllText((Join-Path $output 'desktop-report.json'),([IO.File]::ReadAllText($report,[Text.Encoding]::UTF8)),[Text.Encoding]::UTF8)
 if(Test-Path -LiteralPath (Join-Path $work 'desktop.png')){Copy-Item -LiteralPath (Join-Path $work 'desktop.png') -Destination $output}
 if($result.error){throw $result.error}
 Check ($probe.ExitCode -eq 0) 'the actual product DesktopWindow completes embedded UI interactions'
 foreach($message in $result.checks){Check $true ([string]$message)}
 Check (@($result.dialogs|Where-Object {$_.mode -eq 'Save'}).Count -eq 2) 'both JSON and CSV downloads request the native CEF save chooser'
 Check (@($result.dialogs|Where-Object {$_.mode -ne 'Save'}).Count -eq 2) 'XLSX import and JSON restore request native CEF file selection'
 $backup=[IO.File]::ReadAllText((Join-Path $work 'download-backup.json'),[Text.Encoding]::UTF8)|ConvertFrom-Json
 $csv=[IO.File]::ReadAllText((Join-Path $work 'download-current.csv'),[Text.Encoding]::UTF8)
 Check ($backup.format -eq 'household-backup' -and @($backup.data.items).Count -eq 1 -and @($backup.data.items)[0].name -eq '桌面合成旅行杯') 'saved JSON is a complete parseable backup of the synthetic desktop data'
 Check ($csv.Contains('桌面合成旅行杯')) 'saved CSV contains the Unicode inventory data'
 Write-Output ($script:count.ToString()+' standalone desktop checks passed using synthetic data only.')
} finally {
 Stop-Child $probe;Stop-Child $main;Stop-Child $service
 if(Test-Path -LiteralPath $work) {
  $full=[IO.Path]::GetFullPath($work)
  if([IO.Path]::GetDirectoryName($full).TrimEnd('\') -ne $tempParent -or [IO.Path]::GetFileName($full) -notmatch '^HomeInventory-DesktopSmoke-[a-f0-9]{32}$'){throw 'Refusing unexpected temporary cleanup path'}
  # Only test logs/reports are retained. Program data and profiles are destroyed.
  Get-ChildItem -LiteralPath $work -Filter '*.log' -File|ForEach-Object {Copy-Item -LiteralPath $_.FullName -Destination $output}
  for($i=0;$i -lt 50;$i++) {
   try {Remove-Item -LiteralPath $work -Recurse -Force;break} catch {if($i -eq 49){throw};Start-Sleep -Milliseconds 200}
  }
 }
}
'''


def win(path):
    return subprocess.check_output(['wslpath', '-w', str(path.resolve())], text=True).strip().replace("'", "''")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', nargs='?', type=Path, default=ROOT/'.release/windows/家中物品')
    options = parser.parse_args()
    if not (options.package/'CefSharp.WinForms.dll').is_file():
        raise SystemExit('Build the standalone desktop package first')
    output = Path(os.environ.get('HOME_INVENTORY_DESKTOP_OUTPUT', ROOT/'.release/desktop-test')).resolve()
    output.mkdir(parents=True, exist_ok=True)
    script = SCRIPT.replace('__PACKAGE__', win(options.package))
    replacements = {
        '__PROBE_SOURCE__': win(ROOT/'test/DesktopProbe.cs'),
        '__WINDOW_SOURCE__': win(ROOT/'desktop/windows/DesktopWindow.cs'),
        '__MANIFEST__': win(ROOT/'desktop/windows/app.manifest'),
        '__ICON__': win(ROOT/'desktop/windows/app.ico'),
        '__OUTPUT__': win(output),
        '__JAVASCRIPT__': base64.b64encode(JAVASCRIPT.encode()).decode(),
        '__WORKBOOK__': workbook(),
    }
    for token, value in replacements.items():
        script = script.replace(token, value)
    entry = '$ProgressPreference="SilentlyContinue";[Console]::InputEncoding=New-Object System.Text.UTF8Encoding($false);[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false);try{&([ScriptBlock]::Create([Console]::In.ReadToEnd()))}catch{[Console]::Error.WriteLine($_.Exception.ToString());exit 1}'
    command = base64.b64encode(entry.encode('utf-16le')).decode()
    process = subprocess.Popen([str(POWERSHELL), '-NoProfile', '-NonInteractive', '-EncodedCommand', command], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    process.stdin.write(script.encode())
    process.stdin.close()
    for line in iter(process.stdout.readline, b''):
        print(line.decode('utf-8', errors='replace'), end='', flush=True)
    process.wait(timeout=260)
    if process.returncode:
        report = output/'desktop-report.json'
        if report.exists():
            print(report.read_text(encoding='utf-8-sig'))
        raise SystemExit(process.returncode)


if __name__ == '__main__':
    main()
