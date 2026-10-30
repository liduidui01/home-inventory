#!/usr/bin/env python3
"""Typed household lists, atomic saves and schema4 compatibility; synthetic data only."""
import copy
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
import api

ROOT=Path(__file__).resolve().parents[1]
COUNT=0

def check(value,label):
    global COUNT
    assert value,label
    COUNT+=1
    print('PASS '+label,flush=True)

def cli(directory,operation,**body):
    r=subprocess.run(['php','server/sync-cli.php'],cwd=ROOT,env=dict(os.environ,HOME_INVENTORY_DATA=str(directory)),input=json.dumps(dict(operation=operation,**body)),capture_output=True,text=True)
    return json.loads(r.stdout)

def migration():
    with tempfile.TemporaryDirectory(prefix='home-v160-migration-') as temp:
        directory=Path(temp)
        schema=subprocess.check_output(['git','show','v1.5.0:server/schema.sql'],cwd=ROOT,text=True)
        tables=['settings','members','metadata','items','item_history','reminders','reminder_logs','lists','list_entries','import_sources','item_photos','import_batches']
        with sqlite3.connect(directory/'household.db') as db:
            db.executescript(schema)
            db.execute("INSERT INTO settings VALUES('family_name','旧家庭')")
            db.execute("INSERT INTO members(id,name,joined_at) VALUES(1,'原成员','2026-01-01')")
            db.execute("INSERT INTO items(id,name,quantity,note,updated_by) VALUES(23,'原有衬衫',2,'旧备注',1)")
            db.execute("INSERT INTO lists(id,name,note) VALUES(8,'旧关联清单','原备注')")
            db.execute("INSERT INTO list_entries(id,list_id,item_id,title,quantity,checked) VALUES(12,8,23,'原项目',2.5,1)")
            before={t:db.execute('SELECT * FROM '+t).fetchall() for t in tables}
            columns={t:[r[1] for r in db.execute('PRAGMA table_info('+t+')')] for t in tables}
        status=cli(directory,'status')
        check(status['ok'] and status['data']['schema']==4,'schema3 household migrates in place to schema4')
        with sqlite3.connect(directory/'household.db') as db:
            check(before=={t:db.execute('SELECT '+','.join(columns[t])+' FROM '+t).fetchall() for t in tables},'migration preserves every original column, ID, relation and check')
            check(db.execute('SELECT kind,scene FROM lists').fetchone()==('outing','custom') and db.execute('SELECT slot FROM list_entries').fetchone()==(None,),'legacy lists receive only outing/custom and null slot defaults')
        check(cli(directory,'status')['ok'],'reopening schema4 is idempotent')

def run(url,directory):
    c=api.Client(url)
    full=lambda:c.call('/backup')
    lists=lambda:c.state()['lists']
    check(c.call('/health')['schema']==4 and full()['version']==4,'health and whole backup advertise schema4/version4')
    item=c.call('/items',{'name':'衬衫','quantity':2,'tags':['上身']},status=201)['id']
    pants=c.call('/items',{'name':'长裤','quantity':1,'tags':['下身']},status=201)['id']
    outgoing=c.call('/lists',{'name':'旧接口清单'},status=201)['id']
    old_entry=c.call(f'/lists/{outgoing}/entries',{'item_id':item,'quantity':2},status=201)['id']
    c.call(f'/list-entries/{old_entry}',{'checked':True},method='PUT')
    check(lists()[0]['kind']=='outing' and lists()[0]['scene']=='custom' and lists()[0]['entries'][0]['checked']==1,'old outgoing APIs preserve links, amounts and checks')
    original=full()
    c.call('/lists',{'name':'不能部分保存','kind':'outfit','entries':[{'item_id':item,'slot':'upper'},{'item_id':999999,'slot':'lower'}]},status=422)
    check(full()['data']==original['data'],'missing inventory reference rejects entire new outfit')
    outfit=c.call('/lists',{'name':'通勤','kind':'outfit','entries':[{'item_id':item,'slot':'upper'},{'item_id':pants,'slot':'lower'},{'title':'待补图丝巾','item_id':None,'slot':'accessory'}]},status=201)['id']
    current=lambda:next(x for x in lists() if x['id']==outfit)
    check(current()['kind']=='outfit' and current()['scene'] is None and len(current()['entries'])==3,'atomic outfit save retains every part including text-only fallback')
    check({i['id']:i['quantity'] for i in c.state()['items']}=={item:2,pants:1},'creating an outfit never consumes inventory')
    before=full();entry=current()['entries'][0]['id']
    c.call(f'/list-entries/{entry}',{'checked':True},method='PUT',status=422)
    c.call(f'/lists/{outfit}/reset',{},status=422)
    check(full()['data']==before['data'],'outfit toggle/reset is rejected in the backend without changing family data')
    for bad in [{'slot':'unknown'},{'checked':True},{'quantity':0}]:
        c.call(f'/lists/{outfit}/entries',dict(item_id=item,slot='upper',**({k:v for k,v in bad.items() if k!='slot'})) if 'slot' not in bad else {'item_id':item,**bad},status=422)
    check(full()['data']==before['data'],'invalid part, checked state and zero quantity cannot append partial outfit entries')
    c.call(f'/lists/{outfit}',{'name':'通勤改名','note':'保留类型与项目'},method='PUT')
    check(current()['kind']=='outfit' and current()['scene'] is None and len(current()['entries'])==3,'editing name without kind/scene/entries preserves existing combination')
    before=full()
    c.call(f'/lists/{outfit}',{'name':'不应清空','entries':{}},method='PUT',status=422)
    check(full()['data']==before['data'],'object-shaped entries cannot be mistaken for an empty array and erase an outfit')
    c.call(f'/lists/{outfit}',{'name':'不应改名','entries':[{'item_id':item,'slot':'upper'},{'item_id':999999,'slot':'shoes'}]},method='PUT',status=422)
    check(full()['data']==before['data'],'invalid replacement rolls back both list metadata and all original entries')
    with sqlite3.connect(directory/'household.db') as db:
        db.execute("CREATE TRIGGER fail_list BEFORE INSERT ON list_entries WHEN NEW.title='后写失败' BEGIN SELECT RAISE(ABORT,'synthetic late failure'); END")
    c.call(f'/lists/{outfit}',{'name':'不应保存','entries':[{'item_id':item,'slot':'upper'},{'title':'后写失败','slot':'accessory'}]},method='PUT',status=422)
    check(full()['data']==before['data'],'late write failure restores deleted entries and old list name in one transaction')
    with sqlite3.connect(directory/'household.db') as db:db.execute('DROP TRIGGER fail_list')
    c.call(f'/lists/{outgoing}',{'name':'不可猜成穿搭','kind':'outfit'},method='PUT',status=422)
    check(full()['data']==before['data'],'type changes cannot silently guess slots or discard old checked items')
    c.call(f'/items/{item}/archive',{})
    check(current()['entries'][0]['archived_at'] is not None,'archiving clothing keeps the existing outfit reference')
    c.call(f'/items/{item}',method='DELETE')
    missing=current()['entries'][0]
    check(missing['item_id'] is None and missing['title']=='衬衫' and missing['slot']=='upper','deleting clothing keeps outfit title and slot while safely nulling its reference')
    c.call(f'/lists/{outfit}',{'name':'删除后仍可编辑','entries':current()['entries']},method='PUT')
    check(current()['entries'][0]['title']=='衬衫','saved outfit can retain missing clothing as text-only fallback')
    snapshot=full();c.call('/backup/restore',snapshot)
    check(full()['data']==snapshot['data'],'backup4 roundtrip preserves typed lists and all household tables')
    for field,value in [('kind','invalid'),('scene','travel')]:
        bad=copy.deepcopy(snapshot);row=next(x for x in bad['data']['lists'] if x['id']==outfit);row[field]=value
        c.call('/backup/restore',bad,status=422)
    bad=copy.deepcopy(snapshot);next(x for x in bad['data']['list_entries'] if x['list_id']==outfit)['slot']='invalid'
    c.call('/backup/restore',bad,status=422)
    check(full()['data']==snapshot['data'],'invalid typed backup fields cannot damage current family data')
    for version in [3,2,1]:
        legacy=copy.deepcopy(snapshot);legacy['version']=version
        for row in legacy['data']['lists']:row.pop('kind');row.pop('scene')
        for row in legacy['data']['list_entries']:row.pop('slot')
        if version<3:
            legacy['data'].pop('item_photos');legacy['data'].pop('import_batches')
            for table in ['items','reminders']:
                for row in legacy['data'][table]:row.pop('reminder_time',None)
        if version==1:legacy['data'].pop('import_sources')
        c.call('/backup/restore',legacy)
        check(all(x['kind']=='outing' and x['scene']=='custom' for x in lists()) and all(e['slot'] is None for x in lists() for e in x['entries']),f'legacy backup v{version} restores existing lists without guessing outfit roles')
    c.call('/backup/restore',snapshot)
    document={'format':'household-import','version':1,'items':[{'key':'shoe','name':'新运动鞋','quantity':1,'tags':['鞋子']}],'lists':[{'name':'AI运动穿搭','kind':'outfit','scene':'travel','entries':[{'title':'运动鞋','item_key':'shoe','slot':'shoes'},{'title':'围巾','checked':True},{'title':'手表','slot':'bad'}]},{'name':'旧式导入清单','entries':[{'title':'鞋子','item_key':'shoe','checked':True}]}]}
    preview=c.call('/household-import/preview',{'document':document})
    records=preview['records']['lists']
    check(preview['can_commit'] and len(preview['warnings'])>=4 and records[0]['entries'][1]['slot']=='accessory' and not records[0]['entries'][1]['checked'],'optional outfit mistakes warn and normalize before commit')
    result=c.call('/household-import/commit',{'document':document,'hash':preview['hash']})
    imported=next(x for x in lists() if x['name']=='AI运动穿搭')
    check(result['count']==1 and len(imported['entries'])==3 and imported['entries'][0]['item_id'] is not None,'AI import links clothing and writes each outfit entry exactly once')
    old_import=next(x for x in lists() if x['name']=='旧式导入清单')
    check(old_import['kind']=='outing' and old_import['entries'][0]['checked']==1,'old AI list format retains its link and checked state')
    repeat=c.call('/household-import/commit',{'document':document,'hash':preview['hash']})
    check(repeat['duplicate'] and len(next(x for x in lists() if x['id']==imported['id'])['entries'])==3,'duplicate AI document does not add repeated outfits or entries')
    original=full();replacement=copy.deepcopy(original);next(x for x in replacement['data']['lists'] if x['id']==outfit)['name']='手机覆盖穿搭'
    revision=cli(directory,'status')['data']['revision'];transfer=secrets.token_hex(16)
    applied=cli(directory,'apply',transfer_id=transfer,expected_revision=revision,snapshot=replacement,source='合成手机')
    check(applied['ok'] and current()['name']=='手机覆盖穿搭','whole-family replacement applies typed lists atomically')
    point=cli(directory,'status')['data']['recovery'];cli(directory,'apply',transfer_id=transfer,expected_revision=revision,snapshot=replacement,source='合成手机')
    check(cli(directory,'status')['data']['recovery']==point,'duplicate transfer does not rotate the only restoration point')
    undone=cli(directory,'undo',expected_revision=cli(directory,'status')['data']['revision'])
    check(undone['ok'] and full()['data']==original['data'],'one-step recovery restores exact typed family state')
    caps=cli(directory,'capabilities')['data']
    check(caps['schema']==4 and caps['backup_versions']==[1,2,3,4],'private sync capabilities advertise readable version4 snapshots')

if __name__=='__main__':
    migration()
    with api.server() as (url,directory):run(url,directory)
    print(f'{COUNT} schema4/list checks passed')
