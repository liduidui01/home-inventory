#!/usr/bin/env python3
"""Measure real CEF interactions on synthetic inventories with the packaged EXE.

Uses normal renderer time, not Chrome's virtual-time budget. No personal data is
read. The package is copied to Windows local temp and removed after the run.
"""
import argparse
import base64
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]

SEED = r'''<?php
require __DIR__.'/app/server/Store.php';
$store=new Household\Store(getenv('HOME_INVENTORY_DATA'));
$count=(int)$argv[1];
$store->transaction(function()use($store,$count){
    $insert=$store->db->prepare('INSERT INTO items(name,category,location,state,quantity,unit,min_quantity,due_date,purchased_date,tags_json,note,archived_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)');
    $categories=['日用品','衣物','食品','家电'];$locations=['厨房 / 储物柜','玄关 / 抽屉','衣柜 / 上层'];
    for($i=1;$i<=$count;$i++){
        $insert->execute(['合成家庭物品 '.str_pad((string)$i,5,'0',STR_PAD_LEFT),$categories[$i%4],$locations[$i%3],'在用',($i%5)+1,'件',1,$i%4===0?date('Y-m-d',strtotime('+3 days')):null,'2024-05-10',json_encode(['常用','合成测试'],JSON_UNESCAPED_UNICODE),'历史购买数量待核对；'.str_repeat('这是一条完全合成的订单说明，包含规格、购买记录与整理备注。',4),$i%20===0?'2026-01-01':null]);
    }
    $store->run("INSERT INTO lists(name,note) VALUES('合成出门清单','只用于性能验证')");$id=(int)$store->db->lastInsertId();
    for($i=1;$i<=180;$i++)$store->run('INSERT INTO list_entries(list_id,item_id,title,quantity,checked) VALUES(?,?,?,?,?)',[$id,$i,'合成准备项目 '.$i,1,$i%3===0?1:0]);
});
echo json_encode(['seeded'=>$count]);
'''

JAVASCRIPT = r'''
(async()=>{
 const result={done:false,checks:[],metrics:{},error:''};window.__desktopResult=result;
 const metrics=result.metrics;
 const paint=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
 const wait=async(fn,label)=>{const end=performance.now()+30000;while(performance.now()<end){if(fn())return;await new Promise(r=>setTimeout(r,20))}throw Error(label)};
 const measure=async(name,run)=>{const start=performance.now();await run();await paint();metrics[name]=Math.round((performance.now()-start)*10)/10};
 const check=(value,label)=>{if(!value)throw Error(label);result.checks.push(label)};
 const round=value=>Math.round(value*10)/10;
 const p95=values=>{const ordered=[...values].sort((a,b)=>a-b);return round(ordered[Math.ceil(ordered.length*.95)-1]||0)};
 const sample=duration=>new Promise(resolve=>{
  const frames=[];const end=performance.now()+duration;
  function tick(time){frames.push(time);if(time<end)requestAnimationFrame(tick);else resolve(frames)}
  requestAnimationFrame(tick);
 });
 const series=async(stimulus,verify)=>{
  const frames=[],feedback=[],shifts=[],long=[];
  const observers=[];
  for(const [type,values] of [['layout-shift',shifts],['longtask',long]]){
   if(!PerformanceObserver.supportedEntryTypes?.includes(type))continue;
   const observer=new PerformanceObserver(list=>values.push(...list.getEntries()));
   observer.observe({type});observers.push(observer);
  }
  for(let index=0;index<10;index++){
   const trace=sample(280),start=performance.now();
   stimulus(index);
   await wait(verify,'interaction did not reach the expected state');
   await new Promise(resolve=>requestAnimationFrame(resolve));
   feedback.push(performance.now()-start);
   const timestamps=await trace;
   frames.push(...timestamps.slice(1).map((time,index)=>time-timestamps[index]));
  }
  observers.forEach(observer=>observer.disconnect());
  let consecutive=0,maxConsecutive=0;
  for(const frame of frames){
   consecutive=frame>metrics.refresh_interval_ms*1.5?consecutive+1:0;
   maxConsecutive=Math.max(maxConsecutive,consecutive);
  }
  return {interactions:10,frames:frames.length,interval_p95_ms:p95(frames),first_feedback_p95_ms:p95(feedback),max_consecutive_misses:maxConsecutive,
   estimated_missed_refreshes:frames.filter(value=>value>metrics.refresh_interval_ms*1.5).length,
   long_frames:frames.filter(value=>value>=50).length,long_tasks:long.length,
   unexpected_layout_shift:Math.round(shifts.filter(shift=>!shift.hadRecentInput).reduce((sum,shift)=>sum+shift.value,0)*1000)/1000};
 };
 try {
  await wait(()=>document.querySelectorAll('.item-card,.compact-item').length===60,'initial inventory did not render');
  await paint();
  check(innerWidth>=700&&innerHeight>=400,'renderer has a usable viewport');
  const resource=performance.getEntriesByType('resource').find(r=>r.name.endsWith('/api/v1/state'));
  if(resource)metrics.initial_state={milliseconds:Math.round(resource.duration*10)/10,body_bytes:resource.encodedBodySize};
  metrics.viewport={width:innerWidth,height:innerHeight};metrics.initial_cards=document.querySelectorAll('.item-card,.compact-item').length;
  const samples=[];
  for(const query of ['__TARGET__','','找不到的物品','','厨房','']){
   const input=document.querySelector('[name="item-search"]');const start=performance.now();
   input.value=query;input.dispatchEvent(new Event('input',{bubbles:true}));
   await wait(()=>query==='找不到的物品'?document.querySelectorAll('.item-card,.compact-item').length===0:query==='__TARGET__'?document.querySelectorAll('.item-card,.compact-item').length===1:document.querySelectorAll('.item-card,.compact-item').length>1,'search did not settle');
   await paint();samples.push({query,milliseconds:Math.round((performance.now()-start)*10)/10});
  }
  metrics.search=samples;check(document.querySelectorAll('.item-card,.compact-item').length===60,'inventory rendering remains bounded at 60 records');
  const next=[...document.querySelectorAll('.item-pagination button')].reverse().find(b=>!b.disabled);
  await measure('next_page_ms',async()=>{const before=document.querySelector('.item-card,.compact-item').dataset.itemId;next.click();await wait(()=>document.querySelector('.item-card,.compact-item')?.dataset.itemId!==before,'pagination did not change items')});
  let refreshes=[];const originalFetch=window.fetch.bind(window);
  window.fetch=async(...args)=>{const response=await originalFetch(...args);if(String(args[0]).endsWith('/api/v1/state'))refreshes.push({status:response.status,bytes:response.headers.get('Content-Length')});return response};
  await measure('unchanged_refresh_ms',async()=>{window.dispatchEvent(new Event('focus'));await wait(()=>refreshes.length>0,'refresh did not complete')});
  metrics.unchanged_refresh=refreshes[0];
  await measure('reminders_navigation_ms',async()=>{document.querySelector('.main-nav a[href="/reminders"]').click();await wait(()=>location.pathname==='/reminders'&&document.querySelector('.reminder-row'),'reminders did not render')});
  metrics.reminder_dom_rows=document.querySelectorAll('.reminder-row').length;
  await measure('checklist_navigation_ms',async()=>{document.querySelector('.main-nav a[href="/lists"]').click();await wait(()=>location.pathname==='/lists'&&document.querySelector('.entry-form'),'checklist did not render')});
  metrics.checklist_dom_rows=document.querySelectorAll('.checklist-entries li').length;
  metrics.inventory_picker_options=document.querySelectorAll('[name="list-item"] option').length;
  const reference=await sample(900);
  const gaps=reference.slice(1).map((time,index)=>time-reference[index]).sort((a,b)=>a-b);
  metrics.refresh_interval_ms=round(gaps[Math.floor(gaps.length/2)]);
  const checklistBox=()=>document.querySelector('.checklist-entries input[type=checkbox]');
  let expected=false;
  metrics.checklist_completion=await series(()=>{const box=checklistBox();expected=!box.checked;box.click()},()=>checklistBox()?.checked===expected);
  const nav=path=>document.querySelector('.main-nav a[href="'+path+'"]');
  let destination='';
  metrics.page_switch=await series(index=>{destination=index%2?'/lists':'/items';nav(destination).click()},()=>location.pathname===destination);
  nav('/items').click();
  await wait(()=>document.querySelector('.item-card,.compact-item'),'item page for panel check');
  const dialog=()=>document.querySelector('dialog[open]');
  let expectDialog=false;
  metrics.panel_toggle=await series(index=>{
   expectDialog=index%2===0;
   if(index%2)dialog()?.querySelector('button[aria-label="关闭"]')?.click();
   else document.querySelector('.page-add').click()
  },()=>!!dialog()===expectDialog);
  const saveTranscript=async()=>{
   const date='2026-11-25T00:00:00Z',id='perf_fixture_'+Date.now();
   const messages=Array.from({length:160},(_,index)=>({id:'perf_message_'+index,
    role:index%2?'assistant':'user',created_at:date,
    content:('合成家庭整理对话 '+index+'。请检查库存和待办。').repeat(5)}));
   const document={version:2,conversations:[{id:'perf_conversation',mode:'daily',title:'合成长对话',updated_at:date,messages}]};
   await new Promise((resolve,reject)=>{
    const listener=event=>{
     if(event.detail?.id!==id)return;
     window.removeEventListener('household-ai-response',listener);
     clearTimeout(timer);
     const reply=JSON.parse(event.detail.reply);
     if(reply.ok)resolve();else reject(Error('Local synthetic transcript seed failed'));
    };
    const timer=setTimeout(()=>{window.removeEventListener('household-ai-response',listener);reject(Error('Local synthetic transcript seed did not reply'))},5000);
    window.addEventListener('household-ai-response',listener);
    CefSharp.PostMessage(JSON.stringify({channel:'household-ai-v1',id,request:JSON.stringify({action:'history.save',body:{document}})}));
   });
  };
  await saveTranscript();
  nav('/assistant').click();
  await wait(()=>document.querySelectorAll('.ai-transcript article').length>=150,'long synthetic conversation did not render');
  const transcript=document.querySelector('.ai-transcript');
  let offset=0;
  metrics.long_transcript=await series(index=>{
   offset=index%2?transcript.scrollHeight-transcript.clientHeight:0;
   transcript.scrollTop=offset;
  },()=>Math.abs(transcript.scrollTop-offset)<=1);
  check(true,'search, paging, refresh, reminders and checklists completed on synthetic inventory');
 }catch(error){result.error=String(error.stack||error)}finally{result.done=true}
})();
'''

SCRIPT = r'''
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$source='__PAYLOAD__';$probeSource='__PROBE__';$manifest='__MANIFEST__';$output='__OUTPUT__'
$parent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$work=Join-Path $parent ('HomeInventory-Performance-'+[Guid]::NewGuid().ToString('N'))
$root=Join-Path $work '家中物品 性能测试';$server=$null;$probe=$null
function Start-Child([string]$exe,[string]$arguments,[string]$working){
 $info=New-Object Diagnostics.ProcessStartInfo;$info.FileName=$exe;$info.Arguments=$arguments;$info.WorkingDirectory=$working
 $info.UseShellExecute=$false;$info.CreateNoWindow=$true;$info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
 $info.EnvironmentVariables['HOME_INVENTORY_DATA']=(Join-Path $root 'data')
 return [Diagnostics.Process]::Start($info)
}
try{
 $null=New-Item -ItemType Directory -Path $work
 Copy-Item -LiteralPath $source -Destination $root -Recurse
 $override='__WEB_ASSETS__'
 if($override){
  $dest=Join-Path $root 'app/public/app'
  Remove-Item -LiteralPath $dest -Recurse -Force
  Copy-Item -LiteralPath $override -Destination $dest -Recurse
 }
 $offlineAI=Join-Path $root 'data/ai'
 $null=New-Item -ItemType Directory -Force -Path $offlineAI
 [IO.File]::WriteAllBytes((Join-Path $offlineAI 'ai-defaults-v1.applied'),[byte[]]@(1))
 $seed=Join-Path $root 'seed.php';$js=Join-Path $work 'performance.js';$report=Join-Path $work 'report.json'
 [IO.File]::WriteAllBytes($seed,[Convert]::FromBase64String('__SEED__'))
 [IO.File]::WriteAllBytes($js,[Convert]::FromBase64String('__JAVASCRIPT__'))
 $runtime=Join-Path $root 'runtime/php';$php=Join-Path $runtime 'php.exe';$ini=Join-Path $runtime 'php.ini'
 $seedProcess=Start-Child $php ('-c "'+$ini+'" "'+$seed+'" __COUNT__') $runtime
 if(-not $seedProcess.WaitForExit(60000)){throw 'synthetic fixture creation timed out'}
 if($seedProcess.ExitCode -ne 0){throw $seedProcess.StandardError.ReadToEnd()};$seedProcess.Dispose()
 $exe=Join-Path $root '家中物品.exe';$server=Start-Child $exe '--no-browser' $root
 $url=''
 for($i=0;$i -lt 250;$i++){
  if($server.HasExited){throw ('performance server exited: '+$server.StandardError.ReadToEnd())}
  $state=Join-Path $root 'data/.launcher-state'
  if(Test-Path -LiteralPath $state){$lines=[IO.File]::ReadAllLines($state);if($lines.Length -ge 3){$url='http://127.0.0.1:'+([int]$lines[2])+'/items';$ownerLine=@($lines|Where-Object {$_.StartsWith('owner_token=')});if($ownerLine.Count -eq 1){$url+='#owner='+$ownerLine[0].Substring(12)};break}}
  Start-Sleep -Milliseconds 100
 }
 if(-not $url){throw 'performance server did not start'}
 $compiler=Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
 $probeExe=Join-Path $root 'PerformanceProbe.exe'
 & $compiler /nologo /target:winexe /platform:x64 /codepage:65001 ('/win32manifest:'+$manifest) ('/out:'+$probeExe) /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll ('/reference:'+$exe) ('/reference:'+(Join-Path $root 'CefSharp.dll')) ('/reference:'+(Join-Path $root 'CefSharp.Core.dll')) ('/reference:'+(Join-Path $root 'CefSharp.WinForms.dll')) $probeSource
 if($LASTEXITCODE -ne 0){throw 'performance host compilation failed'}
 $arguments='"'+$url+'" "'+(Join-Path $root 'data')+'" "'+$report+'" "'+$js+'" "'+(Join-Path $work 'unused-fixture.xlsx')+'"'
 $probe=Start-Child $probeExe $arguments $root
 if(-not $probe.WaitForExit(150000)){throw 'renderer performance test timed out'}
 if(-not (Test-Path -LiteralPath $report)){throw ('no renderer report: '+$probe.StandardError.ReadToEnd())}
 Copy-Item -LiteralPath $report -Destination $output
 $parsed=Get-Content -LiteralPath $report -Raw -Encoding UTF8|ConvertFrom-Json
 if($parsed.error){throw $parsed.error}
 Write-Output ($parsed.metrics|ConvertTo-Json -Depth 20)
}finally{
 foreach($p in @($probe,$server)){if($null -ne $p -and -not $p.HasExited){$p.Kill();$p.WaitForExit()}}
 if((Test-Path -LiteralPath $work) -and ([IO.Path]::GetDirectoryName($work) -eq $parent) -and ([IO.Path]::GetFileName($work) -match '^HomeInventory-Performance-[a-f0-9]{32}$')){Remove-Item -LiteralPath $work -Recurse -Force}
}
'''


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload',type=Path,default=ROOT/'.release/windows/家中物品')
    parser.add_argument('--source',type=Path,default=ROOT)
    parser.add_argument('--items',type=int,default=1000)
    parser.add_argument('--web-assets',type=Path,help='Compare another tagged front-end bundle in the same isolated renderer')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if not 1000<=args.items<=20000:parser.error('use 1000–20000 synthetic items')
    payload=args.payload.resolve()
    if (payload/'data').exists() and any((payload/'data').iterdir()):parser.error('refusing to copy a used database')
    if args.web_assets and not (args.web_assets/'index.html').is_file():parser.error('expected an existing front-end bundle')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    win=lambda p:subprocess.check_output(['wslpath','-w',str(p.resolve())],text=True).strip().replace("'","''")
    replacements={
        '__WEB_ASSETS__':win(args.web_assets) if args.web_assets else '',
        '__PAYLOAD__':win(payload),'__PROBE__':win(args.source/'test/DesktopProbe.cs'),
        '__MANIFEST__':win(args.source/'desktop/windows/app.manifest'),'__OUTPUT__':win(args.output),
        '__COUNT__':str(args.items),'__SEED__':base64.b64encode(SEED.encode()).decode(),
        '__JAVASCRIPT__':base64.b64encode(JAVASCRIPT.replace('__TARGET__',str(args.items-1).zfill(5)).encode()).decode(),
    }
    script=SCRIPT
    for key,value in replacements.items():script=script.replace(key,value)
    entry="[Console]::InputEncoding=New-Object Text.UTF8Encoding($false); [Console]::OutputEncoding=New-Object Text.UTF8Encoding($false); try { & ([ScriptBlock]::Create([Console]::In.ReadToEnd())) } catch { [Console]::Error.WriteLine($_.Exception.ToString()); exit 1 }"
    encoded=base64.b64encode(entry.encode('utf-16le')).decode()
    result=subprocess.run(['/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-NonInteractive','-EncodedCommand',encoded],input=script.encode(),capture_output=True,timeout=240)
    print(result.stdout.decode('utf-8',errors='replace'),end='')
    if result.returncode:print(result.stderr.decode('utf-8',errors='replace'));raise SystemExit(result.returncode)
    report=json.loads(args.output.read_text(encoding='utf-8-sig'));report['items']=args.items
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
