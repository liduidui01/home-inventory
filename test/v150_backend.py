#!/usr/bin/env python3
"""v1.5.0 transactions, optional-field import, photo snapshots; synthetic data only."""
import base64
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
sys.dont_write_bytecode=True
import api
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
COUNT=0

def check(value,message):
    global COUNT
    assert value,message
    COUNT+=1
    print('PASS '+message,flush=True)

def photo(size=(12,8)):
    output=io.BytesIO();Image.new('RGB',size,(20,90,60)).save(output,'JPEG',quality=75)
    return {'mime':'image/jpeg','data':base64.b64encode(output.getvalue()).decode()}

def cli(directory,operation,**body):
    proc=subprocess.run(['php','server/sync-cli.php'],cwd=ROOT,env=dict(os.environ,HOME_INVENTORY_DATA=str(directory)),input=json.dumps(dict(operation=operation,**body)),text=True,capture_output=True)
    return json.loads(proc.stdout)

def run(url,directory):
    c=api.Client(url)
    check(c.call('/health')['schema']==5,'health reports schema 5')
    item=c.call('/items',{'name':'带主图的食品','quantity':2,'unit':'千克','due_date':'2026-11-30','reminder_time':'19:35','photo':photo()},status=201)['id']
    s=c.state();row=next(x for x in s['items'] if x['id']==item)
    check(row['reminder_time']=='19:35' and row['photo_hash'] and 'data' not in row,'state includes reminder clock/photo hash without image payload')
    got=c.call(f'/items/{item}/photo')
    check(got['data']==photo()['data'] and got['hash']==hashlib.sha256(base64.b64decode(got['data'])).hexdigest(),'stored JPEG byte/hash roundtrip')
    with sqlite3.connect(directory/'household.db') as db:
        check(db.execute('SELECT typeof(data) FROM item_photos WHERE item_id=?',(item,)).fetchone()[0]=='blob','photo bytes use native SQLite BLOB storage')
    before=c.call('/backup')
    c.call('/items',{'name':'must-not-save','quantity':1,'photo':{'mime':'image/jpeg','data':'broken'}},status=422)
    check(c.call('/backup')['data']==before['data'],'invalid attached photo cannot partially save a new item')
    c.call(f'/items/{item}',{'name':'must-not-change','quantity':3,'photo':photo((961,1))},method='PUT',status=422)
    check(c.call('/backup')['data']==before['data'],'oversized dimensions cannot partially update an existing item')
    raw=base64.b64decode(photo()['data']);exif=raw[:2]+b'\xff\xe1\x00\x0aExif\x00\x00xx'+raw[2:]
    c.call(f'/items/{item}/photo',{'mime':'image/jpeg','data':base64.b64encode(exif).decode()},method='PUT',status=422)
    check(c.call('/backup')['data']==before['data'],'raw EXIF metadata is rejected without replacing current photo')
    c.call(f'/items/{item}',{'name':'带主图的食品','quantity':3,'reminder_time':''},method='PUT')
    check(c.call(f'/items/{item}/photo')['data']==got['data'] and c.state()['items'][0]['reminder_time']=='09:00','omitted photo is preserved and empty reminder time defaults to 09:00')
    for time in ['24:00','9:00','12:60',12]:
        c.call('/reminders',{'name':'bad clock','due_date':'2026-12-01','reminder_time':time},status=422)
    check(not c.state()['reminders'],'invalid reminder clocks never write reminders')
    reminder=c.call('/reminders',{'name':'续期测试','due_date':'2026-12-01','reminder_time':'18:45'},status=201)['id']
    c.call(f'/reminders/{reminder}/complete',{'renew_date':'2026-12-02'})
    check(all(x['reminder_time']=='18:45' for x in c.state()['reminders']),'renewed reminder keeps its custom clock')
    c.call('/settings',{'family_name':'测试家','reminder_days':3,'units':['克','毫升','克','捆']},method='PUT')
    check(c.state()['units']==['克','毫升','捆'],'common units are customizable, deduplicated and ordered')
    c.call('/settings',{'family_name':'测试家','reminder_days':7},method='PUT')
    check(c.state()['units']==['克','毫升','捆'],'omitting units does not erase common unit settings')
    c.call('/settings',{'family_name':'测试家','units':['']},method='PUT',status=422)
    check(c.state()['units']==['克','毫升','捆'],'invalid unit setting does not partially update settings')
    second=c.call('/items',{'name':'第二件','quantity':1},status=201)['id']
    original=c.call('/backup')
    c.call('/items/batch',{'operation':'archive','ids':[item,999999]},status=422)
    check(c.call('/backup')['data']==original['data'],'missing member of batch prevents all archive writes')
    c.call('/items/batch',{'operation':'delete','ids':[item,second]},status=422)
    check(c.call('/backup')['data']==original['data'],'permanent batch deletion requires every item archived')
    result=c.call('/items/batch',{'operation':'archive','ids':[item,second,item]})
    check(result['count']==2 and all(x['archived_at'] for x in c.state()['items']),'batch archive deduplicates IDs and archives all selected records')
    c.call('/items/clear-archive',{'expected_ids':[item]},status=422)
    check(len(c.state()['items'])==2,'clear archive rejects stale confirmation rather than deleting unseen records')
    c.call('/items/clear-archive',{'expected_ids':[second,item]})
    check(not c.state()['items'] and not c.call('/backup')['data']['item_photos'],'clear archive cascades item photo and item history cleanup')
    document={'format':'household-import','version':1,'metadata':[{'kind':'location','value':'厨房'},{'kind':'category','value':'茶叶','fields':['purchase'],'custom_fields':[{'key':'grams','label':'净重','type':'number'}]}],
       'items':[{'key':'tea','name':'绿茶','quantity':2,'category':'茶叶','location':'厨房','unit':'罐','due_date':'bad','price':-1,'tags':{'bad':1},'reminder_time':'bad','custom_values':{'grams':'oops','other':'备注'}},{'name':'未知分类物品','quantity':0,'category':'外太空','min_quantity':1,'purchased_date':'2026-10-01'}],
       'reminders':[{'name':'换滤芯','due_date':'2026-12-01','period_unit':'bogus','reminder_time':'15:20'}],
       'lists':[{'name':'厨房补货','entries':[{'title':'绿茶','item_key':'tea','quantity':2,'checked':True},{'title':'抹布','item_key':'absent','quantity':-1}]}]}
    preview=c.call('/household-import/preview',{'document':document})
    check(preview['can_commit'] and not preview['errors'] and len(preview['warnings'])>=7,'optional bad values warn without blocking household import')
    records=preview['records'];check(records['items'][1]['category']=='未分类' and records['items'][0]['custom_values']=={'other':'备注'},'unknown category becomes uncategorized and invalid typed custom value is ignored')
    check(records['items'][0]['due_date'] is None and records['items'][0]['price'] is None and records['items'][0]['reminder_time']=='09:00','invalid optional date/price/clock use safe empty/default values')
    check(not c.state()['items'],'household preview performs no writes')
    c.call('/household-import/commit',{'document':document,'hash':'bad'},status=422)
    check(not c.state()['items'],'changed household preview hash prevents commit')
    # Deliberate late DB failure must roll back metadata, earlier items, and dedup marker.
    with sqlite3.connect(directory/'household.db') as db:db.execute("CREATE TRIGGER fail_household BEFORE INSERT ON reminders WHEN NEW.name='换滤芯' BEGIN SELECT RAISE(ABORT,'fixture write failure'); END")
    before=c.call('/backup')
    c.call('/household-import/commit',{'document':document,'hash':preview['hash']},status=422)
    check(c.call('/backup')['data']==before['data'],'late household import failure rolls back every table and dedup marker')
    with sqlite3.connect(directory/'household.db') as db:db.execute('DROP TRIGGER fail_household')
    result=c.call('/household-import/commit',{'document':document,'hash':preview['hash']})
    check(result['count']==2 and len(c.state()['lists'])==1,'household commit adds items, metadata, reminders and lists together')
    entries=c.state()['lists'][0]['entries'];tea=next(x for x in c.state()['items'] if x['name']=='绿茶')
    check(entries[0]['item_id']==tea['id'] and entries[0]['checked']==1 and entries[1]['item_id'] is None,'file-local keys link checklist items and preserve checks; unknown link becomes plain entry')
    repeat=c.call('/household-import/commit',{'document':document,'hash':preview['hash']})
    check(repeat['duplicate'] and repeat['skipped'] and len(c.state()['items'])==2,'identical household file is skipped on repeat without duplicating records')
    reordered=dict(reversed(list(document.items())))
    check(c.call('/household-import/preview',{'document':reordered})['duplicate'],'JSON object key order does not bypass whole-file deduplication')
    for item_doc in [{'name':'无数量'}, {'quantity':1}, {'name':'负数','quantity':-1}]:
        preview=c.call('/household-import/preview',{'document':{'format':'household-import','version':1,'items':[item_doc]}})
        check(not preview['can_commit'] and preview['errors'],'missing/invalid required inventory field blocks import '+str(item_doc))
    c.call('/household-import/preview',{'document':{'format':'household-import','version':1,'items':{}}},status=422)
    c.call(f'/items/{tea["id"]}/photo',photo(),method='PUT')
    full=c.call('/backup');check(full['version']==4 and {'item_photos','import_batches'}<=set(full['data']),'v4 full snapshot includes photos and household import dedup records')
    c.call(f'/items/{tea["id"]}/photo',method='DELETE')
    c.call('/backup/restore',full)
    check(c.call(f'/items/{tea["id"]}/photo')['data']==photo()['data'] and c.call('/backup')['data']==full['data'],'v4 restore reproduces photo bytes and every family table')
    with sqlite3.connect(directory/'household.db') as db:
        check(db.execute('SELECT typeof(data) FROM item_photos').fetchone()[0]=='blob','v4 restore retains native BLOB affinity for picture bytes')
    corrupt=copy.deepcopy(full);corrupt['data']['item_photos'][0]['hash']='0'*64
    c.call('/backup/restore',corrupt,status=422)
    check(c.call('/backup')['data']==full['data'],'photo hash corruption cannot damage existing family data')
    legacy=copy.deepcopy(full);legacy['version']=2;legacy['data'].pop('item_photos');legacy['data'].pop('import_batches')
    for table in ['items','reminders']:
        for row in legacy['data'][table]:row.pop('reminder_time',None)
    c.call('/backup/restore',legacy)
    check(not c.call('/backup')['data']['item_photos'] and all(x['reminder_time']=='09:00' for x in c.state()['items']),'v2 backup remains readable with empty pictures and default clock')
    # Seed local authorization then restore images through the same sync recovery transaction.
    c.call('/backup/restore',full);original=c.call('/backup');revision=cli(directory,'status')['data']['revision']
    replacement=copy.deepcopy(full);replacement['data']['items'][0]['name']='覆盖后的名称';replacement['data']['item_photos']=[]
    tx=secrets.token_hex(16);applied=cli(directory,'apply',transfer_id=tx,expected_revision=revision,snapshot=replacement,source='合成手机')
    check(applied['ok'] and not c.call('/backup')['data']['item_photos'],'whole-family apply replaces image table with received state')
    recovery=cli(directory,'status')['data']['recovery'];repeat=cli(directory,'apply',transfer_id=tx,expected_revision=revision,snapshot=replacement,source='合成手机')
    check(repeat['ok'] and cli(directory,'status')['data']['recovery']==recovery,'duplicate sync receipt does not rotate single recovery point')
    undone=cli(directory,'undo',expected_revision=cli(directory,'status')['data']['revision'])
    check(undone['ok'] and c.call('/backup')['data']==original['data'] and cli(directory,'status')['data']['recovery'] is None,'undo recovers exact photo snapshot and consumes the sole recovery point')
    # A schema-2 fixture must upgrade in place while retaining business identity.
    check(c.call('/health')['backup_versions']==[1,2,3,4,5],'health advertises readable snapshot versions')

def migration():
    with tempfile.TemporaryDirectory(prefix='household-v150-migration-') as temp:
        directory=Path(temp)
        schema=subprocess.check_output(['git','show','v1.4.0:server/schema.sql'],cwd=ROOT,text=True)
        tables=['settings','members','metadata','items','item_history','reminders','reminder_logs','lists','list_entries','import_sources']
        with sqlite3.connect(directory/'household.db') as db:
            db.executescript(schema)
            db.execute("INSERT INTO settings VALUES('family_name','旧家庭')")
            db.execute("INSERT INTO members(id,name,joined_at) VALUES(1,'原身份','2026-01-01')")
            db.execute("INSERT INTO items(name,quantity,unit,note,updated_by) VALUES('原物品',2.5,'自定量词','旧备注',1)")
            db.execute("INSERT INTO reminders(name,due_date,series_id) VALUES('原事项','2027-01-01','original-series')")
            before={table:db.execute('SELECT * FROM '+table).fetchall() for table in tables}
            columns={table:[row[1] for row in db.execute('PRAGMA table_info('+table+')')] for table in tables}
        check(cli(directory,'status')['ok'],'schema 2 household initializes with v1.5 store')
        with sqlite3.connect(directory/'household.db') as db:
            after={table:db.execute('SELECT '+','.join(columns[table])+' FROM '+table).fetchall() for table in tables}
            check(after==before,'schema 2 migration preserves all existing columns and identities')
            check(db.execute('PRAGMA user_version').fetchone()[0]==5 and db.execute('SELECT reminder_time FROM items').fetchone()[0]=='09:00' and db.execute('SELECT reminder_time FROM reminders').fetchone()[0]=='09:00','schema 5 migration preserves legacy default reminder clocks')

if __name__=='__main__':
    migration()
    with api.server() as (url,directory):run(url,directory)
    print(f'{COUNT} checks passed')
