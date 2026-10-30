#!/usr/bin/env python3
"""Validate the sync binding inside the actual packaged CEF renderer."""
import argparse
import base64
from pathlib import Path
import subprocess
import windows_desktop as desktop

ROOT=Path(__file__).resolve().parents[1]
JAVASCRIPT=r'''
(async()=>{
 const checks=[],result={done:false,checks,error:''};window.__desktopResult=result;let leaveActiveForClose=false;
 const wait=async(fn,label)=>{const until=Date.now()+25000;while(Date.now()<until){if(fn())return;await new Promise(r=>setTimeout(r,60))}throw Error(label)};
 const check=(value,label)=>{if(!value)throw Error(label);checks.push(label)};
 const button=text=>[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===text);
 const command=async(action,body)=>{const raw=JSON.parse(await householdSync.invoke(JSON.stringify({action,body})));if(!raw.ok)throw Error(raw.error);return raw.data};
 const api=async(path,body,method)=>{const r=await fetch('/api/v1'+path,{method:method||(body?'POST':'GET'),headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});const d=await r.json();if(!r.ok)throw Error(d.error);return d};
 try{
  await wait(()=>button('登记物品'),'initial inventory did not render');
  const initial=await api('/state');check(initial.can_manage_members===true,'installer-native owner initialization grants management in the real renderer');
  await CefSharp.BindObjectAsync('householdSync');
  check(typeof householdSync.invoke==='function','the real CEF renderer resolves the product async sync binding');
  check((await command('status')).enabled===false,'checking sync state through CEF does not open a listener');
  document.querySelector('.main-nav a[href="/settings"]').click();
  await wait(()=>document.querySelector('[data-section="devices"]'),'settings groups did not render');
  document.querySelector('[data-section="devices"]').click();
  await wait(()=>document.querySelector('[data-section="devices"]').getAttribute('aria-current')==='page','devices settings did not open');
  await wait(()=>button('开启本次局域网连接')?.getClientRects().length,'device-link controls did not render');
  button('开启本次局域网连接').click();
  await wait(()=>button('关闭本次局域网连接')&&document.querySelector('#device-sync .sync-qr img')?.src.startsWith('data:image/'),'QR image did not render');
  const active=await command('status');check(active.enabled===true&&JSON.parse(active.qr).format==='home-inventory-pair','clicking the product control starts a separate listener and renders its local QR');
  check(document.documentElement.scrollWidth<=innerWidth+2,'the QR and device-management area fit the native viewport');
  const inv=await api('/family/invite',{name:'CEF合成邀请家人'});
  const invitation=await command('invitationQr',{token:inv.token});
  check(JSON.parse(invitation.qr).invitation_token===inv.token,'member invitation QR creation crosses the real CEF bridge');
  await api('/family/members/'+inv.member_id,undefined,'DELETE');
  let revoked=false;try{await command('invitationQr',{token:inv.token})}catch{revoked=true}
  check(revoked,'revoked invitations cannot obtain a new phone pairing QR');
  await api('/items',{name:'联动开启时仍能保存',quantity:2});
  check((await api('/state')).items.some(i=>i.name==='联动开启时仍能保存'&&i.quantity===2),'normal local item operations remain usable while the sync listener is running');
  await command('stop');
  check((await command('status')).enabled===false,'the real renderer can stop the auxiliary listener');
  await api('/items',{name:'联动停止后仍能保存',quantity:1});
  check((await api('/state')).items.length===2,'stopping sync preserves the local service and family inventory');
  check((await command('start')).enabled===true,'sync can restart before closing the native application window');
  leaveActiveForClose=true;
 }catch(e){result.error=String(e.stack||e)}finally{if(!leaveActiveForClose){try{await command('stop')}catch{}}result.done=true}
})();
'''

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package',nargs='?',type=Path,default=ROOT/'.release/windows/家中物品')
    parser.add_argument('--replacement-exe',type=Path,help='Use a newly compiled EXE only inside the disposable test copy')
    parser.add_argument('--replacement-helper',type=Path,help='Use a newly compiled helper only inside the disposable test copy')
    options=parser.parse_args()
    if not (options.package/'HomeInventory.Sync.exe').is_file():raise SystemExit('Build the v1.4.0 Windows candidate first')
    output=ROOT/'.release/sync-browser';output.mkdir(parents=True,exist_ok=True)
    script=desktop.SCRIPT
    if options.replacement_exe:
        marker=' Copy-Item -LiteralPath $source -Destination $root -Recurse'
        if marker not in script:raise RuntimeError('Desktop harness copy marker changed')
        script=script.replace(marker,marker+"\n Copy-Item -LiteralPath '"+desktop.win(options.replacement_exe)+"' -Destination $exe -Force",1)
    if options.replacement_helper:
        marker=' Copy-Item -LiteralPath $source -Destination $root -Recurse'
        if marker not in script:raise RuntimeError('Desktop harness copy marker changed')
        script=script.replace(marker,marker+"\n Copy-Item -LiteralPath '"+desktop.win(options.replacement_helper)+"' -Destination (Join-Path $root 'HomeInventory.Sync.exe') -Force",1)
    # Reuse the real product-window harness, without its unrelated file-download assertions.
    begin=script.index(" Check (@($result.dialogs")
    end=script.index('} finally {',begin)
    script=script[:begin]+" Write-Output ($script:count.ToString()+' real CEF sync checks passed with synthetic data only.')\n"+script[end:]
    replacements={
        '__PACKAGE__':desktop.win(options.package),'__PROBE_SOURCE__':desktop.win(ROOT/'test/DesktopProbe.cs'),
        '__WINDOW_SOURCE__':desktop.win(ROOT/'desktop/windows/DesktopWindow.cs'),
        '__MANIFEST__':desktop.win(ROOT/'desktop/windows/app.manifest'),'__ICON__':desktop.win(ROOT/'desktop/windows/app.ico'),
        '__OUTPUT__':desktop.win(output),'__JAVASCRIPT__':base64.b64encode(JAVASCRIPT.encode()).decode(),'__WORKBOOK__':desktop.workbook(),
    }
    for token,value in replacements.items():script=script.replace(token,value)
    marker=" Check ($probe.ExitCode -eq 0)"
    cleanup=r'''
 $helperPath=Join-Path $root 'HomeInventory.Sync.exe'
 for($i=0;$i -lt 20;$i++){
  $remaining=@(Get-CimInstance Win32_Process -Filter "name = 'HomeInventory.Sync.exe'"|Where-Object {$_.ExecutablePath -eq $helperPath})
  if($remaining.Count -eq 0){break};Start-Sleep -Milliseconds 150
 }
 Check ($remaining.Count -eq 0) 'closing the actual product window terminates its active sync helper'
'''
    if marker not in script:raise RuntimeError('Desktop harness result marker changed')
    script=script.replace(marker,cleanup+marker,1)
    entry='$ProgressPreference="SilentlyContinue";[Console]::InputEncoding=New-Object Text.UTF8Encoding($false);[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false);try{&([ScriptBlock]::Create([Console]::In.ReadToEnd()))}catch{[Console]::Error.WriteLine($_.Exception.ToString());exit 1}'
    command=base64.b64encode(entry.encode('utf-16le')).decode()
    result=subprocess.run([str(desktop.POWERSHELL),'-NoProfile','-NonInteractive','-EncodedCommand',command],input=script.encode(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=260)
    print(result.stdout.decode('utf-8',errors='replace'),end='')
    if result.returncode:
        report=output/'desktop-report.json'
        if report.exists():print(report.read_text(encoding='utf-8-sig'))
        raise SystemExit(result.returncode)

if __name__=='__main__':main()
