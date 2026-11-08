#!/usr/bin/env python3
"""Real PHP mutation, conflict, rollback, and HTTP checks on owned synthetic data."""
import concurrent.futures
import copy
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time

from v170_ai_atomic import Fixture

ROOT=Path(__file__).resolve().parents[1]
COUNT=0


def check(value,label):
    global COUNT
    assert value,label
    COUNT+=1
    print('PASS '+label,flush=True)


class MutationFixture(Fixture):
    def raw(self,operation,**values):
        result=subprocess.run(['php',str(ROOT/'test/v180_ai_operations_probe.php')],cwd=ROOT,
            env=dict(os.environ,HOME_INVENTORY_AI_TEST_DATA=str(self.directory)),
            input=json.dumps(dict(operation=operation,**values)),capture_output=True,text=True,timeout=20)
        assert result.returncode==0,result.stderr
        return json.loads(result.stdout)

    def seed(self):
        document=self.document('合成充电线','合成充电线',location='合成书房 / 抽屉')
        document['metadata']=[dict(kind='category',value='电子产品',fields=['purchase','brand','note'],custom_fields=[dict(key='warranty',label='保修日期',type='date')])]
        document['items'][0].update(category='电子产品',quantity=2,unit='条',brand='合成品牌',state='待用',tags=['原标签'],purchased_date='2026-10-01',due_date='2027-10-01',min_quantity=1,reminder_days=3,reminder_time='18:30',price=20,note='原备注\n保留',custom_values={'warranty':'2027-10-01','color':'黑色'})
        document['items'][1].update(category='电子产品',location='合成客厅 / 抽屉',quantity=4,unit='条')
        return self.commit('seed',document)['item_ids']

    def plan(self,ids,changes=None):
        if changes is None:return dict(version=2,generation=self.generation,operation='archive_items',ids=ids)
        return dict(version=2,generation=self.generation,operation='update_items',updates=[dict(id=item,changes=changes) for item in ids])

    def prepared_mutation(self,identifier,plan):
        preview=self.call('preview',body=plan)
        assert preview['can_commit'],preview
        return dict(plan,request_id=identifier,preview_hash=preview['hash'])

    def item(self,item):
        return next(row for row in self.call('backup')['data']['items'] if row['id']==item)


def normal_update_and_archive():
    with MutationFixture() as f:
        a,b=f.seed();before=f.item(a);plan=f.plan([a],{'quantity':3})
        f.execute('INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)',(a,'image/jpeg',b'synthetic unchanged image','d'*64))
        listing=f.call('saveList',body=dict(name='原组合',entries=[dict(item_id=a,quantity=1)]))
        before_tables=f.dump();preview=f.call('preview',body=plan)
        check(f.dump()==before_tables,'v2 preview makes zero writes including AI local state')
        check(preview['version']==2 and preview['operation']=='update_items' and preview['summary']['items']==1 and preview['records']['items'][0]['before']['quantity']==2 and preview['records']['items'][0]['after']['quantity']==3,'preview gives the real before/after values of the exact target')
        check(preview['summary']['total_quantity']==3,'update preview quantity summary reflects its proposed after-values')
        body=dict(plan,request_id='quantity_update',preview_hash=preview['hash']);receipt=f.call('commit',body=body);after=f.item(a)
        preserved=[k for k in before if k not in ['quantity','updated_at','updated_by']]
        check(after['quantity']==3 and all(after[k]==before[k] for k in preserved),'sparse quantity update preserves every unspecified field')
        check(receipt['version']==2 and receipt['operation']=='update_items' and receipt['mode']=='daily' and receipt['items'][0]['id']==a and receipt['items'][0]['quantity']==3 and receipt['can_undo'],'v2 receipt remains compatible and describes actual persisted fields')
        check(f.dump()['item_photos']==before_tables['item_photos'] and f.dump()['list_entries']==before_tables['list_entries'],'update preserves photos and list references')
        stable=f.dump();again=f.call('commit',body={**body,'preview_hash':'0'*64})
        check(again['id']==receipt['id'] and again['items']==receipt['items'] and f.dump()==stable,'same request returns receipt before stale preview validation without extra writes')
        conflict=copy.deepcopy(body);conflict['updates'][0]['changes']['quantity']=9
        f.failed('commit','AI_REQUEST_CONFLICT',body=conflict)
        check(f.dump()==stable,'same request id with changed normalized intent is rejected atomically')
        undone=f.call('undo',id='quantity_update',body=dict(generation=f.generation));restored=f.item(a)
        check(undone['status']=='undone' and not undone['can_undo'] and restored['quantity']==2 and all(restored[k]==before[k] for k in preserved),'update undo restores original values while appending audit history')
        stable=f.dump();replayed=f.call('commit',body=body)
        check(replayed['status']=='undone' and f.dump()==stable,'an undone request id can never replay as a new update')
        check(len(f.dump()['item_history'])==len(before_tables['item_history'])+2,'one update and one undo append exactly two operation records')
        archive=f.prepared_mutation('archive_two',f.plan([a,b]));preview=f.call('preview',body=f.plan([a,b]))
        check(all(row['after'] is None for row in preview['records']['items']) and preview['summary']['items']==2,'archive preview distinguishes both exact records and requires confirmation')
        result=f.call('commit',body=archive)
        check(result['operation']=='archive_items' and all(row['archived_at'] for row in result['items']) and f.item(a)['archived_at'],'confirmed archive moves the whole batch in one transaction')
        check(f.dump()['item_photos']==before_tables['item_photos'] and f.dump()['list_entries']==before_tables['list_entries'],'archive retains pictures and list references')
        f.call('undo',id='archive_two',body=dict(generation=f.generation))
        check(f.item(a)['archived_at'] is None and f.item(b)['archived_at'] is None,'archive undo restores both active records without deleting data')


def validation_and_preview_conflicts():
    with MutationFixture() as f:
        a,b=f.seed();before=f.dump()
        invalid=[{'quantity':-1},{'quantity':'3'},{'quantity':None},{'photo':None},{'archived_at':'x'},{'updated_by':1},{'name':''},{'name':None},{'reminder_days':1.5},{'reminder_time':'24:00'},{'due_date':'2026-02-29'},{'tags':[{}]},{'custom_values':{'api_key':'no'}},{'custom_values':{'x':{}}}]
        for changes in invalid:f.failed('preview',body=f.plan([a],changes))
        for plan in [f.plan([]),f.plan([a,a]),f.plan([a]*201),f.plan([0]),{**f.plan([a]),'sql':'DELETE'},f.plan([a],{})]:f.failed('preview',body=plan)
        check(f.dump()==before,'20 forbidden, invalid, empty, repeated and oversized plans leave all tables unchanged')
        nochange=f.plan([a],{'quantity':2});preview=f.call('preview',body=nochange)
        check(not preview['can_commit'] and preview['summary']['items']==0 and f.dump()==before,'no-op update does not create a receipt or replace the existing undo point')
        f.failed('commit',body={**nochange,'request_id':'no_op','preview_hash':preview['hash']})
        check(f.dump()==before,'attempting to commit no changes leaves original data and restore point intact')
        empty_custom=f.call('preview',body=f.plan([a],{'custom_values':{}}))
        check(not empty_custom['can_commit'] and f.dump()==before,'empty custom subfield patch cannot clear existing custom values')
        f.execute('UPDATE items SET custom_json=? WHERE id=?',('{ "color": "黑色", "warranty": "2027-10-01" }',a))
        pretty_before=f.dump();empty_custom=f.call('preview',body=f.plan([a],{'custom_values':{}}))
        check(not empty_custom['can_commit'] and f.dump()==pretty_before,'JSON whitespace and object key order do not turn an empty custom patch into a write')
        mixed=f.plan([a,b],{'quantity':2});mixed_preview=f.call('preview',body=mixed)
        check(mixed_preview['summary']['items']==1 and [row['id'] for row in mixed_preview['records']['items']]==[b],'mixed no-op batch previews only targets with an actual change')
        mixed_result=f.call('commit',body={**mixed,'request_id':'mixed_no_op','preview_hash':mixed_preview['hash']})
        check(mixed_result['item_ids']==[b] and f.item(a)['quantity']==2 and f.item(b)['quantity']==2,'mixed no-op commit does not touch unchanged rows or include them in receipt')
        f.call('undo',id='mixed_no_op',body=dict(generation=f.generation))
        patch={'location':'新位置','tags':[],'custom_values':{'warranty':''},'due_date':None,'min_quantity':'','price':None,'note':''}
        prepared=f.prepared_mutation('clear_and_move',f.plan([a],patch));preview=f.call('preview',body=f.plan([a],patch))
        check(preview['summary']['metadata']==1 and preview['records']['metadata'][0]['value']=='新位置','new related metadata is visible before confirmation')
        result=f.call('commit',body=prepared);item=f.item(a)
        check(item['location']=='新位置' and item['tags_json']=='[]' and json.loads(item['custom_json'])=={'warranty':'','color':'黑色'} and item['due_date'] is None and item['min_quantity'] is None and item['price'] is None and item['note']=='','explicit clearing replaces tags but preserves unspecified custom subfields')
        check(len(result['metadata_ids'])==1 and result['can_undo'],'new location registers atomically without editing existing configuration')
        f.call('undo',id='clear_and_move',body=dict(generation=f.generation))
        check(f.item(a)['location']=='合成书房 / 抽屉' and not any(row[2]=='新位置' for row in f.dump()['metadata']),'undo cleans only the unmodified unshared metadata created by this update')
    for label,mutate in [
        ('quantity',lambda f,a:f.call('consume',id=a,body=dict(quantity=1))),
        ('unrelated item',lambda f,a:f.call('saveItem',body=dict(name='其他物品',quantity=1))),
        ('photo',lambda f,a:f.execute('INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)',(a,'image/jpeg',b'x','e'*64))),
        ('category config',lambda f,a:f.execute("UPDATE metadata SET fields_json='[]' WHERE kind='category' AND value='电子产品'")),
    ]:
        with MutationFixture() as f:
            a,b=f.seed();body=f.prepared_mutation('stale_'+label.replace(' ','_'),f.plan([a],{'quantity':3}));mutate(f,a);before=f.dump()
            f.failed('commit','AI_TARGET_CHANGED',body=body)
            check(f.dump()==before,'preview is invalid after '+label+' changes; no partial update')
    with MutationFixture() as f:
        a,b=f.seed();f.call('archive',id=b);before=f.dump()
        f.failed('preview','AI_TARGET_CHANGED',body=f.plan([a,b],{'quantity':3}))
        f.failed('preview','AI_TARGET_CHANGED',body=f.plan([99999]))
        check(f.dump()==before,'archived and missing targets reject the whole preview')


def rollback_and_undo_conflicts():
    cases=[
        ('second item',"CREATE TRIGGER fault BEFORE UPDATE ON items WHEN OLD.id=2 BEGIN SELECT RAISE(ABORT,'synthetic second item failure'); END"),
        ('history',"CREATE TRIGGER fault BEFORE INSERT ON item_history WHEN NEW.item_id=2 BEGIN SELECT RAISE(ABORT,'synthetic history failure'); END"),
        ('receipt',"CREATE TRIGGER fault BEFORE INSERT ON local_state WHEN NEW.key='ai:receipt:fault_op' BEGIN SELECT RAISE(ABORT,'synthetic receipt failure'); END"),
        ('undo point',"CREATE TRIGGER fault BEFORE UPDATE ON local_state WHEN NEW.key='ai:undo' BEGIN SELECT RAISE(ABORT,'synthetic undo failure'); END"),
        ('new metadata',"CREATE TRIGGER fault BEFORE INSERT ON metadata WHEN NEW.value='新位置' BEGIN SELECT RAISE(ABORT,'synthetic metadata failure'); END"),
    ]
    for label,trigger in cases:
        with MutationFixture() as f:
            a,b=f.seed();body=f.prepared_mutation('fault_op',f.plan([a,b],{'quantity':3,'location':'新位置'}));f.execute(trigger);before=f.dump()
            f.failed('commit',body=body)
            check(f.dump()==before,'late '+label+' failure rolls back target rows, history and AI restore state')
            check(f.call('action',id='seed',generation=f.generation)['can_undo'],'late '+label+' failure preserves the prior batch undo')
    for label,mutate in [
        ('manual edit',lambda f,a:f.call('consume',id=a,body=dict(quantity=1))),
        ('manual same-value save',lambda f,a:f.call('saveItem',id=a,body=dict(name='合成充电线',quantity=3,category='电子产品'))),
        ('history',lambda f,a:f.execute("INSERT INTO item_history(item_id,action,detail,member_id) VALUES(?,'save','人工历史',1)",(a,))),
        ('photo',lambda f,a:f.execute('INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)',(a,'image/jpeg',b'x','f'*64))),
        ('list',lambda f,a:f.call('saveList',body=dict(name='新清单',entries=[dict(item_id=a,quantity=1)]))),
        ('order reference',lambda f,a:f.execute('INSERT INTO import_sources(source_key,item_id,source_file,source_row) VALUES(?,?,?,?)',('new_source',a,'synthetic.xlsx',1))),
        ('related config',lambda f,a:f.execute("UPDATE metadata SET fields_json='[]' WHERE kind='category' AND value='电子产品'")),
        ('new location reused',lambda f,a:f.call('saveItem',body=dict(name='另一件',quantity=1,location='新位置'))),
    ]:
        with MutationFixture() as f:
            a,b=f.seed();body=f.prepared_mutation('undo_conflict',f.plan([a,b],{'quantity':3,'location':'新位置'}));f.call('commit',body=body);mutate(f,a);before=f.dump()
            check(not f.call('action',id='undo_conflict',generation=f.generation)['can_undo'],'receipt reports '+label+' undo conflict')
            f.failed('undo','AI_UNDO_CONFLICT',id='undo_conflict',body=dict(generation=f.generation))
            check(f.dump()==before,'undo after '+label+' never overwrites manual work')
    with MutationFixture() as f:
        a,b=f.seed();body=f.prepared_mutation('undo_fail',f.plan([a,b],{'quantity':3,'location':'新位置'}));f.call('commit',body=body)
        f.execute("CREATE TRIGGER undo_fault BEFORE DELETE ON metadata WHEN OLD.value='新位置' BEGIN SELECT RAISE(ABORT,'synthetic late undo failure'); END");before=f.dump()
        f.failed('undo',id='undo_fail',body=dict(generation=f.generation));check(f.dump()==before,'late undo failure rolls back restored rows and appended audit records')
        f.execute('DROP TRIGGER undo_fault');check(f.call('undo',id='undo_fail',body=dict(generation=f.generation))['status']=='undone','same undo succeeds after transient storage failure is removed')


def concurrency_permissions_and_replacement():
    with MutationFixture() as f:
        a,b=f.seed();body=f.prepared_mutation('parallel_same',f.plan([a,b],{'quantity':3}));start=time.time()+.3
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:f.call('commit',body=body,start_at=start),range(4)))
        check(all(r['id']=='parallel_same' and r['item_ids']==[a,b] for r in results) and f.item(a)['quantity']==3,'four processes replay one update request exactly once')
        check(len([row for row in f.dump()['item_history'] if row[3]=='AI 确认修改物品'])==2,'concurrent retries append exactly one operation per target')
        recovery=json.dumps(dict(source='合成测试电脑',created_at='2026-11-07T09:00:00+08:00',snapshot=f.call('backup')),ensure_ascii=False)
        f.execute("INSERT INTO local_state(key,value) VALUES('recovery',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(recovery,))
        f.call('undo',id='parallel_same',body=dict(generation=f.generation))
        check(any(row==('recovery',recovery) for row in f.dump()['local_state']) and f.call('recovery')['source']=='合成测试电脑','AI undo does not modify the actual independent snapshot recovery point')
        invitation=f.call('invite',body=dict(name='合成成员'));f.call('join',body=dict(token=invitation['token']));f.call('removeMember',id=invitation['member_id'])
        before=f.dump();f.failed('preview','AI_ACCESS_DENIED',body=f.plan([a]),member_id=invitation['member_id'])
        check(f.dump()==before,'revoked member cannot preview a write')
        invitation=f.call('invite',body=dict(name='另一个合成成员'));member=invitation['member_id'];f.call('join',body=dict(token=invitation['token']))
        member_plan=f.plan([a],{'quantity':6});preview=f.call('preview',body=member_plan,member_id=member)
        member_body={**member_plan,'request_id':'member_confirmed','preview_hash':preview['hash']}
        f.call('removeMember',id=member);before=f.dump()
        f.failed('commit','AI_ACCESS_DENIED',body=member_body,member_id=member)
        check(f.dump()==before,'member removed after preview cannot commit its previously valid confirmation')
        newbody=f.prepared_mutation('before_replace',f.plan([a],{'quantity':4}));backup=f.call('backup');f.call('restore',body=backup);before=f.dump()
        f.failed('commit','AI_STALE_GENERATION',body=newbody)
        check(f.dump()==before,'family replacement makes old confirmed plans unusable without altering restored data')


def cancellation_tombstones():
    with MutationFixture() as f:
        a,b=f.seed();plan=f.plan([a],{'quantity':3});body=f.prepared_mutation('cancel_first',plan);before=f.dump()
        cancelled=f.call('cancel',id='cancel_first',body=plan)
        check(cancelled==dict(cancelled=True,request_id='cancel_first',generation=f.generation,operation='update_items'),'cancel acknowledges a durable matching nonce without committing inventory')
        check(all(f.dump()[table]==rows for table,rows in before.items() if table!='local_state'),'cancelling an unknown request changes no family rows or sequences')
        stable=f.dump();f.failed('commit','AI_REQUEST_CANCELLED',body=body)
        check(f.dump()==stable and f.item(a)['quantity']==2,'late commit is blocked by a cancelled nonce before its old preview can write')
        f.failed('action','AI_REQUEST_CANCELLED',id='cancel_first',generation=f.generation)
        check(f.call('cancel',id='cancel_first',body=plan)==cancelled and f.dump()==stable,'cancel status survives new PHP processes and repeated cancel is idempotent')
        other=f.plan([a],{'quantity':4});f.failed('cancel','AI_REQUEST_CONFLICT',id='cancel_first',body=other)
        f.failed('commit','AI_REQUEST_CONFLICT',body={**body,'updates':other['updates']})
        check(f.dump()==stable,'a cancelled request id cannot be reused for a different intent')
        v1=f.prepared('cancel_first',f.document('不能绕过取消的新物品'));f.failed('commit','AI_REQUEST_CONFLICT',body=v1)
        check(f.dump()==stable,'v1 registration cannot bypass a v2 cancelled nonce')
        check('cancelled' not in json.dumps(f.call('backup')) and f.call('action',id='seed',generation=f.generation)['can_undo'],'cancelled local nonce is excluded from backup and preserves the existing undo point')
        revision=f.call('revision')['revision'];temporary=f.call('saveItem',body=dict(name='会彻底清除的临时无关物品',quantity=1))['id'];f.call('archive',id=temporary);f.call('deleteItem',id=temporary)
        check(f.call('revision')['revision']==revision,'ordinary add/archive/permanent-delete can return the family content revision to its previous value')
        f.failed('commit','AI_REQUEST_CANCELLED',body=body)
        check(f.item(a)['quantity']==2,'nonce cancellation remains effective even when the family revision returns to its old value')
    with MutationFixture() as f:
        a,b=f.seed();plan=f.plan([a],{'quantity':3});body=f.prepared_mutation('commit_first',plan);receipt=f.call('commit',body=body);stable=f.dump()
        cancelled=f.call('cancel',id='commit_first',body=plan)
        check(not cancelled['cancelled'] and cancelled['receipt']==receipt and f.dump()==stable,'cancel after a completed commit returns its actual receipt without undoing it')
        f.call('undo',id='commit_first',body=dict(generation=f.generation));cancelled=f.call('cancel',id='commit_first',body=plan)
        check(not cancelled['cancelled'] and cancelled['receipt']['status']=='undone','cancel never turns an undone receipt into a new operation or a false cancelled commit')
    with MutationFixture() as f:
        a,b=f.seed();plan=f.plan([a],{'quantity':3});body=f.prepared_mutation('cancel_storage_fail',plan)
        f.execute("CREATE TRIGGER cancel_fault BEFORE INSERT ON local_state WHEN NEW.key='ai:cancelled:cancel_storage_fail' BEGIN SELECT RAISE(ABORT,'synthetic cancel failure'); END");before=f.dump()
        f.failed('cancel',id='cancel_storage_fail',body=plan)
        check(f.dump()==before,'failed cancellation cannot leave half a tombstone or replace any restore state')
        f.failed('action','AI_ACTION_NOT_FOUND',id='cancel_storage_fail',generation=f.generation)
        f.execute('DROP TRIGGER cancel_fault');f.call('commit',body=body)
        check(f.item(a)['quantity']==3,'unacknowledged failed cancel does not falsely block an otherwise valid operation')
    with MutationFixture() as f:
        a,b=f.seed();plan=f.plan([a],{'quantity':3});body=f.prepared_mutation('cancel_race',plan);start=time.time()+.3
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            committing=pool.submit(f.raw,'commit',body=body,start_at=start)
            cancelling=pool.submit(f.raw,'cancel',id='cancel_race',body=plan,start_at=start)
            committed=committing.result();cancelled=cancelling.result()
        check(cancelled['ok'] and (committed['ok'] and not cancelled['data']['cancelled'] and f.item(a)['quantity']==3 or not committed['ok'] and committed['code']=='AI_REQUEST_CANCELLED' and cancelled['data']['cancelled'] and f.item(a)['quantity']==2),'concurrent cancel and commit are linearized into exactly one acknowledged outcome')


if __name__=='__main__':
    normal_update_and_archive();validation_and_preview_conflicts();rollback_and_undo_conflicts();concurrency_permissions_and_replacement();cancellation_tombstones()
    print(f'{COUNT} PHP mutation checks passed (synthetic households only).')
