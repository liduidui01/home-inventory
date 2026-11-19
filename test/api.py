#!/usr/bin/env python3
"""Behavior checks on a temporary, empty household database. Standard library only."""
import contextlib
import copy
import datetime as dt
import hashlib
import http.cookiejar
import json
import os
import secrets
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
COUNT=0
TOKENS={}
DATABASES={}

def check(value,message):
    global COUNT
    if not value: raise AssertionError(message)
    COUNT+=1
    print('PASS '+message,flush=True)

@contextlib.contextmanager
def server(router=None):
    frontend=os.environ.get('HOME_INVENTORY_TEST_WEB')
    if frontend:
        frontend=Path(frontend).resolve()
        if not (frontend/'index.html').is_file():raise RuntimeError('Test frontend build is missing: '+str(frontend))
        router=router or ROOT/'router.php'
    with tempfile.TemporaryDirectory(prefix='household-test-') as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        log=open(Path(directory)/'server.log','w+')
        token=secrets.token_hex(32)
        if router:
            wrapper=Path(directory)/'fixture-router.php'
            frontend_router=''
            if frontend:
                frontend_router='''
$testBuild=__BUILD__;
if(str_starts_with($path,"/app/")){
 $asset=realpath($testBuild.($path==="/app/"?"/index.html":substr($path,4)));
 if(!$asset||!str_starts_with($asset,$testBuild.DIRECTORY_SEPARATOR)||!is_file($asset)){http_response_code(404);return;}
 $types=["js"=>"text/javascript","mjs"=>"text/javascript","css"=>"text/css","svg"=>"image/svg+xml","json"=>"application/json","html"=>"text/html","zip"=>"application/zip","png"=>"image/png","webp"=>"image/webp"];
 header("Content-Type:".($types[pathinfo($asset,PATHINFO_EXTENSION)]??"application/octet-stream"));readfile($asset);return;
}
if(in_array($path,["/","/app/","/items","/reminders","/lists","/settings","/assistant","/ai","/ai/setup"],true)||str_starts_with($path,"/join/")){header("Content-Type:text/html;charset=utf-8");readfile($testBuild."/index.html");return;}
'''.replace('__BUILD__',json.dumps(str(frontend)))
            wrapper.write_text('<?php\n$path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);if(!str_starts_with($path,"/api/")&&!str_starts_with($path,"/join/")){session_save_path(getenv("HOME_INVENTORY_DATA"));session_name("HOUSEHOLDSID");session_start();if(!isset($_SESSION["principal_id"]))$_SESSION=["owner"=>true,"owner_issuer"=>hash("sha256",getenv("HOME_INVENTORY_OWNER_TOKEN")),"principal_id"=>1,"member_id"=>1];session_write_close();}'+frontend_router+'return require '+json.dumps(str(router))+';')
            router=wrapper
        process=subprocess.Popen(['php','-S',f'127.0.0.1:{port}','-t','public',str(router or ROOT/'router.php')],cwd=ROOT,env=dict(os.environ,HOME_INVENTORY_DATA=directory,HOME_INVENTORY_OWNER_TOKEN=token),stdout=log,stderr=log)
        url=f'http://127.0.0.1:{port}'
        TOKENS[url]=token
        DATABASES[url]=directory
        local=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            for _ in range(100):
                try:
                    local.open(url+'/api/v1/health',timeout=2).read();break
                except (urllib.error.URLError,TimeoutError):time.sleep(.05)
            else:raise RuntimeError('Server did not start')
            yield url,Path(directory)
        except Exception:
            log.flush();print((Path(directory)/'server.log').read_text()[-5000:]);raise
        finally:process.terminate();process.wait(timeout=10);log.close();TOKENS.pop(url,None);DATABASES.pop(url,None)

def seed_legacy_invite(url, name):
    """Prepare a pre-upgrade membership in the temporary server database."""
    program = r'''require 'server/Store.php';
    $s=new Household\Store($argv[1]);echo json_encode($s->invite(['name'=>$argv[2]]),JSON_THROW_ON_ERROR);'''
    return json.loads(subprocess.check_output(['php', '-r', program, DATABASES[url], name], cwd=ROOT))

def seed_legacy_member(url, name):
    invite=seed_legacy_invite(url,name)
    session=secrets.token_hex(24)
    program = r'''require 'server/Store.php';
    $s=new Household\Store($argv[1]);$member=$s->join($argv[2])['member_id'];
    session_save_path($argv[1]);session_id($argv[3]);session_start();
    $_SESSION=['principal_id'=>$member,'member_id'=>$member,'owner'=>false];session_write_close();'''
    subprocess.run(['php','-r',program,DATABASES[url],invite['token'],session],cwd=ROOT,check=True)
    member=Client(url,owner=False)
    member.opener.addheaders=[('Cookie','HOUSEHOLDSID='+session)]
    return invite,member

class Client:
    def __init__(self,url,owner=True):
        self.url=url;self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        if owner and url in TOKENS:self.call('/auth/owner',{'token':TOKENS[url]})
    def call(self,path,body=None,method=None,status=200,headers=None):
        request=urllib.request.Request(self.url+('/api/v1'+path if not path.startswith('/api/') else path),data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None,method=method or ('POST' if body is not None else 'GET'),headers={'Content-Type':'application/json',**(headers or {})})
        try:r=self.opener.open(request,timeout=10)
        except urllib.error.HTTPError as e:r=e
        text=r.read().decode()
        assert r.status==status,f'{request.method} {path}: {r.status}, expected {status}: {text[:800]}'
        return json.loads(text)
    def state(self):return self.call('/state')

def run(url):
    c=Client(url);today=dt.date.today();date=lambda n:str(today+dt.timedelta(days=n))
    s=c.state();check(not s['items'] and len(s['metadata'])>=6,'fresh household has no fabricated inventory')
    ids={}
    for kind in ['location','state','tag','brand']:
        ids[kind]=c.call('/metadata',{'kind':kind,'value':'测试'+kind},status=201)['id']
    category=c.call('/metadata',{'kind':'category','value':'测试分类','fields':['expiry','purchase','price','daily_cost','season','state','tags','brand','note'],'custom_fields':[{'key':'size','label':'尺寸','type':'number'},{'key':'warranty','label':'保修日期','type':'date'}]},status=201)['id']
    check(len([m for m in c.state()['metadata'] if m['value'].startswith('测试')])==5,'all five kinds of storage metadata can be created')
    data={'name':'旅行杯','location':'测试location','category':'测试分类','state':'测试state','brand':'测试brand','quantity':2,'unit':'个','min_quantity':1,'due_date':date(5),'reminder_days':7,'purchased_date':date(-9),'price':100,'tags':['测试tag','旅行'],'season':'四季','note':'第一行\n第二行','custom_values':{'size':500,'warranty':date(365)}}
    item=c.call('/items',data,status=201)['id']
    current=lambda:next(i for i in c.state()['items'] if i['id']==item)
    check(current()['tags']==['测试tag','旅行'] and current()['custom_values']['size']==500,'item keeps classification, tags, brand, state and category-specific values')
    check(current()['daily_cost']==10,'daily cost uses total purchase price and inclusive elapsed days')
    check(current()['attention'] and not current()['low_stock'],'expiry threshold and stock minimum are independently computed')
    c.call('/items/'+str(item),dict(data,reminder_days=0),'PUT');check(not current()['attention'],'each item can have its own reminder threshold')
    c.call('/items/'+str(item)+'/consume',{'quantity':1});check(current()['quantity']==1 and current()['low_stock'],'consumption triggers the configured low-stock warning')
    c.call('/items/'+str(item)+'/consume',{'quantity':2},status=422);check(current()['quantity']==1,'over-consumption cannot partially change quantity')
    c.call('/items/'+str(item)+'/consume',{'quantity':1});check(current()['quantity']==0 and current()['low_stock'],'zero-stock record remains available for replenishment')
    for invalid in [{'quantity':-1},{'due_date':'2026-02-30'},{'price':-1},{'reminder_days':-1},{'custom_values':{'size':'not-number'}}]:c.call('/items',dict(data,**invalid),status=422)
    check(len(c.state()['items'])==1,'invalid fields never create partial records')
    for kind in ['location','state','tag','brand']:
        c.call('/metadata/'+str(ids[kind]),{'kind':kind,'value':'新'+kind},'PUT')
    check(current()['location']=='新location' and current()['brand']=='新brand' and current()['state']=='新state' and current()['tags'][0]=='新tag','renaming metadata updates existing item references including tags')
    c.call('/metadata/'+str(category),{'kind':'category','value':'新的分类','fields':['purchase','price','daily_cost'],'custom_fields':[{'key':'size','label':'尺寸','type':'number'}]},'PUT')
    check(current()['category']=='新的分类' and current()['custom_values']['size']==500,'category rename/configuration preserves custom values')
    list_id=c.call('/lists',{'name':'出门必带','note':'旅行用'},status=201)['id']
    linked=c.call(f'/lists/{list_id}/entries',{'item_id':item,'quantity':1},status=201)['id']
    manual=c.call(f'/lists/{list_id}/entries',{'title':'出门关窗','quantity':1},status=201)['id']
    c.call('/list-entries/'+str(linked),{'checked':True},'PUT')
    listing=lambda:next(l for l in c.state()['lists'] if l['id']==list_id)
    check(len(listing()['entries'])==2 and listing()['entries'][0]['checked']==1,'combined checklist links inventory and supports manually written tasks')
    c.call(f'/lists/{list_id}/reset',{})
    check(not any(e['checked'] for e in listing()['entries']),'checklist reset preserves entries and clears checks')
    check(c.call('/family/invite',{'name':'小林'},status=410)['code']=='INVITATION_RETIRED','new invitations are retired')
    invite,other=seed_legacy_member(url,'旧成员')
    check(other.state()['current_member_id']!=c.state()['current_member_id'],'an existing member session still has its original identity')
    other.call('/items',{'name':'家人新增的钥匙','quantity':1},status=201)
    check(any(i['name']=='家人新增的钥匙' for i in c.state()['items']),'family members see and edit the same inventory')
    other.call('/items/'+str(item),dict(data,category='新的分类'),'PUT')
    check(other.call('/family/me',{'name':'小林'},'PUT')['id']==invite['member_id'],'a member can change their own nickname')
    other.call('/family/me',{'id':1,'name':'错误的目标'},'PUT',status=422)
    check(current()['updated_by_name']=='小林' and c.call(f'/items/{item}/history')[0]['member_name']=='小林','changes record the actual family member')
    once=c.call('/reminders',{'name':'保险续期','due_date':date(0),'period_unit':'none'},status=201)['id']
    c.call(f'/reminders/{once}/complete',{'renew_date':date(365)})
    r=c.state()['reminders'];check(next(r for r in r if r['id']==once)['done']==1 and len([r for r in r if r['name']=='保险续期'])==2,'renewal retains the completed original and creates a future record')
    for unit in ['day','week','month','year']:
        rid=c.call('/reminders',{'name':'周期-'+unit,'due_date':date(0),'period_unit':unit,'period_interval':1},status=201)['id']
        result=c.call(f'/reminders/{rid}/complete',{})
        check(result['next_date']>date(0),unit+' recurring task advances to its next date')
    check(subprocess.check_output(['php','-r',"require 'server/Store.php'; echo Household\\Store::nextDate('2028-02-29','year',1).' '.Household\\Store::nextDate('2027-01-31','month',1);"],cwd=ROOT,text=True)=='2029-02-28 2027-02-28','recurrence handles leap days and month-end dates without overflowing')
    preview=c.call('/imports/preview',{'format':'csv','content':'\ufeff名称,位置,数量,备注\r\n手电筒,抽屉,1,"两行\n含逗号,和""引号"""'})
    check(preview['can_commit'] and len(c.state()['items'])==2,'CSV preview validates without writing inventory')
    c.call('/imports/commit',{'records':preview['records'],'hash':preview['hash']});check(any(i['name']=='手电筒' and '\n' in i['note'] for i in c.state()['items']),'CSV accepts BOM, multiline notes, commas and quotes')
    bad=c.call('/imports/preview',{'records':[{'name':'错误价格','price':-1}]});check(not bad['can_commit'] and bad['errors'],'preview catches optional-field validation errors')
    rows=[{'name':'应当回滚','quantity':1},{'name':'坏数据','quantity':-1}]
    # Reproduce a stale/tampered preview; commit must still validate all rows atomically.
    wire=json.dumps(rows,ensure_ascii=True,separators=(',',':'))
    c.call('/imports/commit',{'records':rows,'hash':hashlib.sha256(wire.encode()).hexdigest()},status=422)
    check(not any(i['name']=='应当回滚' for i in c.state()['items']),'late import failure rolls back earlier rows too')
    c.call(f'/items/{item}',method='DELETE',status=422);c.call(f'/items/{item}/archive',{})
    check(current()['archived_at'] is not None,'archive preserves records and history')
    c.call(f'/items/{item}/restore',{});check(current()['archived_at'] is None,'archive can be restored')
    backup=c.call('/backup');check(set(backup['data'])=={'settings','members','metadata','items','item_history','reminders','reminder_logs','lists','list_entries','import_sources','item_photos','import_batches'},'complete backup includes every household data table')
    c.call(f'/items/{item}/archive',{});c.call(f'/items/{item}',method='DELETE')
    check(listing()['entries'][0]['item_id'] is None,'permanent deletion preserves the checklist title without a dangling item reference')
    c.call('/backup/restore',backup)
    check(current()['name']=='旅行杯' and listing()['entries'][0]['item_id']==item,'complete backup restore recovers items, relationships and shared family data')
    before=c.call('/backup')['data'];bad=copy.deepcopy(backup);bad['data']['items'][0]['quantity']=-99
    c.call('/backup/restore',bad,status=422)
    check(c.call('/backup')['data']==before,'failed restore rolls back the entire replacement')
    c.call('/settings',{'family_name':'测试小家','reminder_days':3},'PUT');check(c.state()['family_name']=='测试小家','household name and default reminder settings are editable')
    for path in ['/stockoverview','/purchase','/api/objects/products']:
        try:c.opener.open(url+path)
        except urllib.error.HTTPError as e:check(e.code==404,'old management route is absent: '+path)
        else:raise AssertionError(path+' is still exposed')
    c.call('/items',{'name':'跨站写入'},headers={'Origin':'https://example.invalid'},status=403)
    check(not any(i['name']=='跨站写入' for i in c.state()['items']),'cross-origin writes are rejected')

if __name__=='__main__':
    with server() as (url,_):run(url)
    print(f'\n{COUNT} checks passed; temporary databases removed.')
