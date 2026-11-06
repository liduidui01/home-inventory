#!/usr/bin/env python3
"""AI action failure, concurrency and replacement tests; disposable SQLite only."""
import concurrent.futures
import copy
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
PROBE=ROOT/'test/v170_ai_probe.php'
COUNT=0


def check(condition,label):
    global COUNT
    assert condition,label
    COUNT+=1;print('PASS '+label,flush=True)


class Fixture:
    def __enter__(self):
        self.temporary=tempfile.TemporaryDirectory(prefix='household-ai-atomic-')
        self.directory=Path(self.temporary.name)
        (self.directory/'.ai-test-owned').write_text('Synthetic AI transaction test only\n')
        self.generation=self.call('context')['generation']
        return self

    def __exit__(self,*error):self.temporary.cleanup()

    def raw(self,operation,**values):
        r=subprocess.run(['php',str(PROBE)],cwd=ROOT,env=dict(os.environ,HOME_INVENTORY_AI_TEST_DATA=str(self.directory)),input=json.dumps(dict(operation=operation,**values)),capture_output=True,text=True,timeout=15)
        assert r.returncode==0,r.stderr
        try:return json.loads(r.stdout)
        except json.JSONDecodeError:raise AssertionError(r.stdout+'\n'+r.stderr)

    def call(self,operation,**values):
        response=self.raw(operation,**values)
        assert response['ok'],response
        return response['data']

    def document(self,*names,location='',metadata=None):
        return dict(format='household-import',version=1,metadata=metadata or [],items=[dict(name=name,quantity=2,category='食品',location=location) for name in names])

    def prepared(self,identifier,document=None,mode='daily'):
        body=dict(generation=self.generation,mode=mode,document=document or self.document('合成橘子'))
        preview=self.call('preview',body=body)
        assert preview['can_commit'],preview
        return dict(body,request_id=identifier,preview_hash=preview['hash'])

    def commit(self,identifier,document=None):return self.call('commit',body=self.prepared(identifier,document))

    def execute(self,sql,args=()):
        with sqlite3.connect(self.directory/'household.db') as db:db.execute(sql,args)

    def dump(self):
        with sqlite3.connect(self.directory/'household.db') as db:
            names=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
            return {name:sorted(db.execute('SELECT * FROM '+name).fetchall(),key=repr) for name in names}

    def failed(self,operation,code=None,**values):
        response=self.raw(operation,**values)
        assert not response['ok'],response
        if code is not None:assert response['code']==code,response
        return response


def late_commit_failures():
    cases=[
        ('item',"CREATE TRIGGER synthetic_failure BEFORE INSERT ON items WHEN NEW.name='late_fail_second' BEGIN SELECT RAISE(ABORT,'synthetic second item failure'); END",None),
        ('history',"CREATE TRIGGER synthetic_failure BEFORE INSERT ON item_history WHEN NEW.item_id IN (SELECT id FROM items WHERE name='late_fail_second') BEGIN SELECT RAISE(ABORT,'synthetic second history failure'); END",None),
        ('metadata',"CREATE TRIGGER synthetic_failure BEFORE INSERT ON metadata WHEN NEW.value='late_meta_second' BEGIN SELECT RAISE(ABORT,'synthetic second metadata failure'); END",[dict(kind='location',value='late_meta_first'),dict(kind='location',value='late_meta_second')]),
        ('receipt',"CREATE TRIGGER synthetic_failure BEFORE INSERT ON local_state WHEN NEW.key='ai:receipt:fault_receipt' BEGIN SELECT RAISE(ABORT,'synthetic receipt failure'); END",None),
        ('undo point',"CREATE TRIGGER synthetic_failure BEFORE UPDATE ON local_state WHEN NEW.key='ai:undo' BEGIN SELECT RAISE(ABORT,'synthetic undo point failure'); END",None),
        ('latest pointer',"CREATE TRIGGER synthetic_failure BEFORE UPDATE ON local_state WHEN NEW.key='ai:latest' BEGIN SELECT RAISE(ABORT,'synthetic latest pointer failure'); END",None),
    ]
    for label,trigger,metadata in cases:
        with Fixture() as f:
            prior=f.commit('prior');document=f.document('late_fail_first','late_fail_second',metadata=metadata)
            body=f.prepared('fault_receipt',document);f.execute(trigger);before=f.dump()
            f.failed('commit',body=body)
            check(f.dump()==before,'late '+label+' failure rolls back all rows, sequences and local AI state')
            current=f.call('action',id='prior',generation=f.generation)
            check(current['can_undo'] and current['item_ids']==prior['item_ids'],'late '+label+' failure preserves the previous receipt and unique undo eligibility')


def undo_conflicts():
    for mutation in ['edit','consume','archive','photo','checklist','order_source','external_location','external_tag','metadata_edit']:
        with Fixture() as f:
            document=f.document('合成批次甲','合成批次乙',location='合成专属位置')
            document['items'][0]['tags']=['合成专属标签']
            receipt=f.commit('conflict_'+mutation,document);item=receipt['item_ids'][0]
            if mutation=='edit':f.call('saveItem',id=item,body=dict(name='人工改名',quantity=2,category='食品',location='合成专属位置'))
            elif mutation=='consume':f.call('consume',id=item,body=dict(quantity=1))
            elif mutation=='archive':f.call('archive',id=item)
            elif mutation=='photo':f.execute("INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)",(item,'image/jpeg',b'synthetic-photo',secrets.token_hex(32)))
            elif mutation=='checklist':f.call('saveList',body=dict(name='人工清单',entries=[dict(item_id=item,quantity=1)]))
            elif mutation=='order_source':f.execute('INSERT INTO import_sources(source_key,item_id,source_file,source_row) VALUES(?,?,?,?)',(secrets.token_hex(32),item,'synthetic-only.xlsx',1))
            elif mutation=='external_location':f.call('saveItem',body=dict(name='无关人工记录',quantity=1,category='食品',location='合成专属位置'))
            elif mutation=='external_tag':f.call('saveItem',body=dict(name='无关人工记录',quantity=1,category='食品',tags=['合成专属标签']))
            else:
                metadata=next(m for m in receipt['metadata'] if m['kind']=='location')
                f.call('saveMetadata',id=metadata['id'],body=dict(kind='location',value='人工重命名位置'))
            before=f.dump();f.failed('undo','AI_UNDO_CONFLICT',id=receipt['request_id'],body=dict(generation=f.generation))
            check(f.dump()==before,'undo conflict after '+mutation+' deletes no part of the batch or manual work')
    with Fixture() as f:
        receipt=f.commit('late_undo',f.document('撤销甲','撤销乙',location='撤销末尾位置'))
        f.execute("CREATE TRIGGER synthetic_undo_failure BEFORE DELETE ON metadata WHEN OLD.kind='location' AND OLD.value='撤销末尾位置' BEGIN SELECT RAISE(ABORT,'synthetic last delete failure'); END")
        before=f.dump();f.failed('undo',id='late_undo',body=dict(generation=f.generation))
        check(f.dump()==before,'late undo deletion failure rolls back item/history deletion and keeps the restore pointer')
        f.execute('DROP TRIGGER synthetic_undo_failure')
        result=f.call('undo',id='late_undo',body=dict(generation=f.generation))
        check(result['status']=='undone' and not result['can_undo'],'the same undo succeeds after the transient SQLite failure is removed')


def concurrent_actions():
    with Fixture() as f:
        body=f.prepared('same_request',f.document('并发橘子'))
        start=time.time()+.3
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:f.call('commit',body=body,start_at=start),range(4)))
        check(all(r['item_ids']==results[0]['item_ids'] for r in results),'four simultaneous processes replay one request as one batch')
        check(len(f.call('backup')['data']['items'])==1,'concurrent same-ID retries create exactly one inventory record')
        result=f.call('action',id='same_request',generation=f.generation)
        check(result['status']=='committed' and result['can_undo'],'receipt and unique undo survive constructing a new Store process')
        bodies=[f.prepared('independent_'+str(i),f.document('相同的新购买')) for i in range(3)]
        start=time.time()+.3
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            results=list(pool.map(lambda b:f.call('commit',body=b,start_at=start),bodies))
        check(len({r['item_ids'][0] for r in results})==3,'different concurrent request IDs each create a separate identical purchase')
        receipts=[f.call('action',id=b['request_id'],generation=f.generation) for b in bodies]
        check(sum(r['can_undo'] for r in receipts)==1,'only the last concurrent successful batch owns undo eligibility')


def replacement_rules():
    with Fixture() as f:
        original=f.call('backup');receipt=f.commit('before_restore');old=f.generation
        f.call('restore',body=original);new=f.call('context')['generation']
        check(new!=old,'successful complete restore rotates the local AI generation')
        before=f.dump();f.failed('undo','AI_STALE_GENERATION',id='before_restore',body=dict(generation=old))
        f.failed('commit','AI_STALE_GENERATION',body=dict(generation=old,mode='daily',document=f.document('迟到物品'),request_id='late',preview_hash='0'*64))
        check(f.dump()==before,'old commit and undo cannot change restored household data or recovery state')
        f.generation=new;f.commit('after_restore')
        bad=copy.deepcopy(original);bad['data']['items']=[dict(id=999,name='无效引用物品',quantity=1,updated_by=99999)]
        before=f.dump();f.failed('restore',body=bad)
        check(f.dump()==before,'invalid restore keeps the generation, receipt, undo point and all household rows')
        late=copy.deepcopy(original);late['data']['items']=[dict(id=999,name='restore-late-fail',quantity=1,updated_by=1)]
        f.execute("CREATE TRIGGER synthetic_restore_failure BEFORE INSERT ON items WHEN NEW.name='restore-late-fail' BEGIN SELECT RAISE(ABORT,'synthetic restore write failure'); END")
        before=f.dump();f.failed('restore',body=late)
        check(f.dump()==before,'late restore write failure rolls back generation and original AI action state')
        f.execute("CREATE TRIGGER synthetic_generation_failure BEFORE UPDATE ON local_state WHEN NEW.key='ai:generation' BEGIN SELECT RAISE(ABORT,'synthetic generation update failure'); END")
        before=f.dump();f.failed('restore',body=original)
        check(f.dump()==before,'generation update failure rolls back the completed household replacement and preserves AI undo')
        f.execute('DROP TRIGGER synthetic_generation_failure')
        malicious=copy.deepcopy(original);malicious['data']['local_state']=[dict(key='ai:generation',value=old)]
        f.failed('restore',body=malicious)
        check(f.dump()==before,'a backup cannot inject AI generations or receipt state through an unknown table')
    with Fixture() as f:
        f.commit('before_sync');original=f.call('backup');old=f.generation
        native=f.directory/'ai';native.mkdir();secret_file=native/'ai-config.json'
        secret_file.write_text('{"synthetic-only-key":"local-ai-kept-out-of-household"}')
        check('local-ai-kept-out-of-household' not in json.dumps(original) and 'local_state' not in original['data'],'complete family backup excludes local AI receipts and standalone native credentials')
        incoming=copy.deepcopy(original);incoming['data']['items'][0]['name']='合成电脑覆盖物品'
        transfer=dict(transfer_id=secrets.token_hex(16),expected_revision=f.call('revision')['revision'],snapshot=incoming,source='合成电脑')
        f.execute("CREATE TRIGGER synthetic_recovery_failure BEFORE INSERT ON local_state WHEN NEW.key='recovery' BEGIN SELECT RAISE(ABORT,'synthetic recovery save failure'); END")
        before=f.dump();f.failed('apply',body=transfer)
        check(f.dump()==before,'recovery save failure rolls back the snapshot, rotated generation and AI undo invalidation')
        f.execute('DROP TRIGGER synthetic_recovery_failure')
        f.call('apply',body=transfer);new=f.call('context')['generation'];point=f.call('recovery')
        check(new!=old and point is not None,'successful synchronized overwrite rotates AI generation and creates one recovery point')
        f.call('apply',body=transfer)
        check(f.call('context')['generation']==new and f.call('recovery')==point,'replaying a successful sync does not rotate generation or replace the recovery point again')
        f.generation=new;f.commit('after_sync')
        failed_transfer=dict(transfer_id=secrets.token_hex(16),expected_revision='0'*64,snapshot=incoming,source='失败电脑')
        before=f.dump();f.failed('apply',body=failed_transfer)
        check(f.dump()==before,'failed sync confirmation preserves generation, AI undo state and the previous recovery point')
        f.execute("CREATE TRIGGER synthetic_recovery_delete_failure BEFORE DELETE ON local_state WHEN OLD.key='recovery' BEGIN SELECT RAISE(ABORT,'synthetic recovery consume failure'); END")
        before=f.dump();f.failed('undoSnapshot',body=dict(expected_revision=f.call('revision')['revision']))
        check(f.dump()==before,'failed recovery consumption rolls back restored data and generation while retaining both recovery and AI undo')
        f.execute('DROP TRIGGER synthetic_recovery_delete_failure')
        f.call('undoSnapshot',body=dict(expected_revision=f.call('revision')['revision']))
        restored=f.call('context')['generation']
        check(restored!=new and f.call('recovery') is None,'restoring the one pre-overwrite recovery point rotates AI generation and consumes that point')
        check(secret_file.read_text()=='{"synthetic-only-key":"local-ai-kept-out-of-household"}','sync overwrite and recovery leave standalone local AI configuration untouched')
        before=f.dump();f.failed('undo','AI_STALE_GENERATION',id='after_sync',body=dict(generation=new))
        check(f.dump()==before,'old post-sync AI undo cannot remove records after recovery restored earlier IDs')
    with Fixture() as f:
        invite=f.call('invite',body=dict(name='合成历史成员'));f.call('join',body=dict(token=invite['token']))
        original=f.call('backup');f.commit('before_member_restore')
        f.call('removeMember',id=invite['member_id']);f.call('restore',body=original)
        check(not f.call('memberActive',id=invite['member_id'])['active'],'AI invalidation integration does not resurrect membership revoked before an old backup is restored')


def main():
    late_commit_failures();undo_conflicts();concurrent_actions();replacement_rules()
    print(str(COUNT)+' AI atomic/concurrency/replacement checks passed; all databases were temporary.')


if __name__=='__main__':main()
