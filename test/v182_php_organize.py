#!/usr/bin/env python3
"""Full organizer PHP contract, atomicity and undo checks on disposable data only."""
import concurrent.futures
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

import api
from v170_ai_atomic import Fixture

ROOT = Path(__file__).resolve().parents[1]
COUNT = 0


def check(value, label):
    global COUNT
    assert value, label
    COUNT += 1
    print('PASS ' + label, flush=True)


def document():
    return dict(format='household-import', version=1,
        metadata=[dict(kind='category', value='合成整理类别', fields=['note'], custom_fields=[dict(key='color', label='颜色', type='text')])],
        items=[dict(key='coat', name='合成外套', quantity=2, category='合成整理类别', location='合成玄关', note='保留备注\n第二行', custom_values={'color': '蓝'})],
        reminders=[dict(name='合成续费事项', due_date='2027-01-15', reminder_days=3, reminder_time='18:30', period_unit='month', period_interval=2, note='合成事项备注')],
        lists=[dict(name='合成出门清单', kind='outing', scene='travel', note='合成清单备注', entries=[dict(title='带外套', quantity=1, checked=False, item_key='coat'), dict(title='关窗', checked=True)]),
               dict(name='合成穿搭', kind='outfit', entries=[dict(title='外套', item_key='coat', slot='upper')])])


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


class OrganizeFixture(Fixture):
    def raw(self, operation, **values):
        result = subprocess.run(['php', str(ROOT/'test/v182_organize_probe.php')], cwd=ROOT,
            env=dict(os.environ, HOME_INVENTORY_AI_TEST_DATA=str(self.directory)),
            input=json.dumps(dict(operation=operation, **values)), capture_output=True, text=True, timeout=25)
        assert result.returncode == 0, result.stderr
        assert not result.stderr, result.stderr
        return json.loads(result.stdout)

    def plan(self, doc=None):
        return dict(version=3, generation=self.generation, mode='organize', document=doc if doc is not None else document())

    def organize(self, identifier, doc=None):
        plan = self.plan(doc)
        preview = self.call('preview', body=plan)
        assert preview['can_commit'], preview
        body = dict(plan, request_id=identifier, preview_hash=preview['hash'])
        return self.call('commit', body=body), body, preview


def full_save_replay_undo():
    with OrganizeFixture() as f:
        context = f.call('context')
        check(context['intent_version'] == 2 and context['supported_operations'] == ['ask', 'query', 'add_items', 'setup_draft', 'update_items', 'archive_items'] and context['features'] == ['organizer_full'], 'context advertises organizer through an optional feature without changing old operations')
        original = f.call('saveItem', body=dict(name='原有物品', quantity=4, category='食品', note='原有备忘保留'))['id']
        original_data = f.call('backup')['data']
        stable = f.dump(); preview = f.call('preview', body=f.plan())
        check(f.dump() == stable and preview['version'] == 3 and preview['mode'] == 'organize', 'full preview is read only and explicitly versioned')
        receipt, body, preview = f.organize('full_save')
        check(receipt['version'] == 3 and receipt['can_undo'] and receipt['summary'] == dict(metadata=2, items=1, reminders=1, lists=2, list_entries=3, total_quantity=2), 'one transaction saves all four sections with exact persisted counts')
        check(all(len(receipt[k+'_ids']) == receipt['summary'][k+'s' if k != 'metadata' else k] for k in ['item', 'reminder', 'list']) and len(receipt['metadata_ids']) == receipt['summary']['metadata'], 'receipt identifiers and visible section totals agree')
        check(receipt['lists'][0]['entries'][0]['item_id'] == receipt['item_ids'][0] == receipt['lists'][1]['entries'][0]['item_id'] and receipt['lists'][0]['entries'][1]['item_id'] is None, 'both outing and outfit lists link only to the imported keyed item')
        check(receipt['lists'][0]['entries'][1]['checked'] == 1 and receipt['lists'][1]['entries'][0]['slot'] == 'upper' and receipt['lists'][1]['scene'] is None, 'receipt contains persisted checklist and outfit entry shapes')
        check(receipt['items'][0]['custom_values'] == {'color':'蓝'} and receipt['items'][0]['note'] == '保留备注\n第二行' and receipt['reminders'][0]['period_interval'] == 2, 'actual item, reminder and memo fields survive append')
        check(receipt['document_hash'] == hashlib.sha256(canonical(preview['records'])).hexdigest(), 'document digest describes preview records before internal IDs are added')
        stable = f.dump(); replay = f.call('commit', body=dict(body, preview_hash='0'*64))
        check(replay == receipt and f.dump() == stable and f.call('action', id='full_save', generation=f.generation) == receipt, 'original request replays its durable receipt across PHP processes despite stale preview hash')
        changed = copy.deepcopy(body); changed['document']['lists'][0]['name'] = '不同清单'
        f.failed('commit', 'AI_REQUEST_CONFLICT', body=changed)
        check(f.dump() == stable, 'changing content cannot reuse a committed request ID')
        unrelated = f.call('saveItem', body=dict(name='后续人工物品', quantity=1, category='食品'))['id']
        manual_reminder = f.call('saveReminder', body=dict(name='人工事项', due_date='2028-01-01'))['id']
        manual_list = f.call('saveList', body=dict(name='人工清单', entries=[dict(title='人工项目')]))['id']
        undone = f.call('undo', id='full_save', body=dict(generation=f.generation))
        data = f.call('backup')['data']
        check(undone['status'] == 'undone' and not undone['can_undo'] and {row['id'] for row in data['items']} == {original, unrelated}, 'full undo allows its own list references and removes only the batch items')
        check({row['id'] for row in data['reminders']} == {manual_reminder} and {row['id'] for row in data['lists']} == {manual_list} and len(data['list_entries']) == 1, 'full undo preserves all unrelated reminders, lists and entries')
        check(next(row for row in data['items'] if row['id'] == original) == original_data['items'][0] and data['item_history'][:1] == original_data['item_history'], 'original personal memo and history rows remain byte for byte intact')
        stable = f.dump()
        check(f.call('undo', id='full_save', body=dict(generation=f.generation))['status'] == 'undone' and f.call('commit', body=body)['status'] == 'undone' and f.dump() == stable, 'repeated undo and original commit never recreate a completed batch')


def subsets_normalization_and_file_contract():
    for section, rows in [('metadata', [dict(kind='location', value='仅位置')]), ('items', [dict(name='仅物品', quantity=1)]), ('reminders', [dict(name='仅事项', due_date='2027-01-01')]), ('lists', [dict(name='仅清单')])]:
        with OrganizeFixture() as f:
            doc = dict(format='household-import', version=1, **{section: rows})
            plan = f.plan(doc); preview = f.call('preview', body=plan)
            expanded = dict(format='household-import', version=1, metadata=[], items=[], reminders=[], lists=[]); expanded[section] = rows
            if section == 'lists': expanded['lists'] = [dict(name='仅清单', entries=[])]
            check(f.call('preview', body=f.plan(expanded))['hash'] == preview['hash'], 'omitted arrays normalize consistently for '+section+' only input')
            result, body, _ = f.organize('subset', doc)
            body['document'] = expanded
            check(f.call('commit', body=body)['id'] == result['id'] and f.call('undo', id='subset', body=dict(generation=f.generation))['status'] == 'undone', section+' only action replays normalized input and fully undoes')
    with OrganizeFixture() as f:
        doc = document(); preview = f.call('filePreview', body=dict(document=doc))
        committed = f.call('fileCommit', body=dict(document=doc, hash=preview['hash']))
        check(set(committed) == {'count', 'summary', 'skipped', 'duplicate'} and committed['count'] == 1, 'ordinary file import keeps its public response shape')
        check(f.call('filePreview', body=dict(document=doc))['duplicate'] and f.call('preview', body=f.plan(doc))['can_commit'], 'ordinary file deduplication remains separate from AI request deduplication')
        for mode in ['daily', 'setup']:
            f.failed('preview', body=dict(generation=f.generation, mode=mode, document=doc))
        legacy = dict(format='household-import', version=1, items=[dict(name='老协议', quantity=1)])
        preview = f.call('preview', body=dict(generation=f.generation, mode='daily', document=legacy))
        result = f.call('commit', body=dict(generation=f.generation, mode='daily', document=legacy, request_id='legacy', preview_hash=preview['hash']))
        check(not any(k in result for k in ['version', 'reminder_ids', 'list_ids', 'reminders', 'lists']), 'legacy daily receipt keeps its existing public keys')


def validation():
    with OrganizeFixture() as f:
        baseline = f.dump(); cases = []
        for section, key in [('items', 'member_id'), ('items', 'image'), ('metadata', 'id'), ('reminders', 'id'), ('reminders', 'done'), ('reminders', 'series_id'), ('reminders', 'photo'), ('lists', 'id'), ('lists', 'owner')]:
            doc = document(); doc[section][0][key] = 1; cases.append(doc)
        for key in ['id', 'item_id', 'list_id', 'photo', 'permission']:
            doc = document(); doc['lists'][0]['entries'][0][key] = 1; cases.append(doc)
        doc = document(); doc['metadata'][0]['custom_fields'][0]['permissions'] = True; cases.append(doc)
        doc = document(); doc['items'][0]['custom_values'] = {'api_key':'private'}; cases.append(doc)
        doc = document(); doc['items'][0]['custom_values'] = {'nested':{'x':1}}; cases.append(doc)
        for section, key in [('items','note'), ('items','location'), ('reminders','note'), ('reminders','reminder_days'), ('lists','kind')]:
            doc = document(); doc[section][0][key] = {'hidden':'value'}; cases.append(doc)
        doc = document(); doc['metadata'][0]['custom_fields'][0]['key'] = {'hidden':'value'}; cases.append(doc)
        doc = document(); doc['metadata'][0]['fields'] = [['nested']]; cases.append(doc)
        doc = document(); doc['items'][0]['tags'] = [True]; cases.append(doc)
        doc = document(); doc['items'][0]['custom_values'] = {'checked':True}; cases.append(doc)
        doc = document(); doc['lists'][0]['entries'][0]['checked'] = []; cases.append(doc)
        doc = document(); doc['members'] = []; cases.append(doc)
        for doc in cases: f.failed('preview', body=f.plan(doc))
        check(f.dump() == baseline, 'exact field allowlists reject privileged IDs, image fields, unknown top-level and nested fields without writes')
        for body in [dict(f.plan(), version=1), dict(f.plan(), version=2), dict(f.plan(), mode='daily'), {k:v for k,v in f.plan().items() if k!='version'}, dict(f.plan(), operation='organize'), dict(f.plan(), request_id='extra')]:
            f.failed('preview', body=body)
        check(f.dump() == baseline, 'organize mode requires its explicit version and strict envelope')
        for section, field, value in [('items','quantity',True), ('items','quantity','2'), ('items','quantity',-1), ('reminders','name',''), ('reminders','due_date',''), ('lists','name','')]:
            doc = document(); doc[section][0][field] = value; f.failed('preview', body=f.plan(doc))
        doc = document(); doc['reminders'][0]['due_date'] = '2027-02-30'
        preview = f.call('preview', body=f.plan(doc))
        check(not preview['can_commit'] and preview['errors'], 'invalid required reminder dates block the whole action')
        doc = document(); doc['reminders'][0].update(reminder_days=-1, reminder_time='25:00', period_unit='invalid', period_interval=0); doc['lists'][0]['entries'][0].update(item_key='missing', quantity=-2)
        preview = f.call('preview', body=f.plan(doc))
        check(preview['can_commit'] and len(preview['warnings']) >= 6 and preview['records']['reminders'][0]['reminder_time'] == '09:00' and 'item_key' not in preview['records']['lists'][0]['entries'][0], 'invalid optional importer fields warn and normalize without inventing an item link')
        doc = document(); doc['reminders'][0].update(reminder_days='bad', period_unit=22, note=33); doc['lists'][0]['entries'][0]['checked']='invalid'
        preview = f.call('preview', body=f.plan(doc))
        check(preview['can_commit'] and preview['records']['reminders'][0]['note']=='33' and len(preview['warnings'])>=3, 'primitive optional errors keep existing importer coercion and warning behavior')
        doc = dict(format='household-import', version=1, lists=[dict(name='超限', entries=[dict(title='项目')]*20000)])
        f.failed('preview', body=f.plan(doc))
        doc = dict(format='household-import', version=1, reminders=[dict(name='超大', due_date='2027-01-01', note='x'*(5*1024*1024))])
        f.failed('preview', body=f.plan(doc))
        check(f.dump() == baseline, 'nested records count toward the 20,000 limit and canonical documents enforce 5 MiB')
        existing = dict(format='household-import', version=1, metadata=[dict(kind='category', value='食品')])
        preview = f.call('preview', body=f.plan(existing))
        check(not preview['can_commit'] and preview['errors'] and f.dump()==baseline, 'organize with only existing metadata cannot replace the undo point with an empty batch')


def rollback():
    triggers = {
        'metadata': "BEFORE INSERT ON metadata WHEN NEW.value='合成玄关'",
        'item': "BEFORE INSERT ON items WHEN NEW.name='合成外套'",
        'history': "BEFORE INSERT ON item_history WHEN NEW.item_id IN (SELECT id FROM items WHERE name='合成外套')",
        'reminder': "BEFORE INSERT ON reminders WHEN NEW.name='合成续费事项'",
        'list': "BEFORE INSERT ON lists WHEN NEW.name='合成穿搭'",
        'entry': "BEFORE INSERT ON list_entries WHEN NEW.title='关窗'",
        'receipt': "BEFORE INSERT ON local_state WHEN NEW.key='ai:receipt:failure'",
        'undo': "BEFORE UPDATE ON local_state WHEN NEW.key='ai:undo'",
        'latest': "BEFORE UPDATE ON local_state WHEN NEW.key='ai:latest'",
    }
    for kind, trigger in triggers.items():
        with OrganizeFixture() as f:
            f.organize('prior', dict(format='household-import', version=1, reminders=[dict(name='原撤销点', due_date='2028-01-01')]))
            preview = f.call('preview', body=f.plan()); body = dict(f.plan(), request_id='failure', preview_hash=preview['hash'])
            f.execute("CREATE TRIGGER synthetic_failure " + trigger + " BEGIN SELECT RAISE(ABORT,'synthetic organizer failure'); END")
            baseline = f.dump(); f.failed('commit', body=body)
            check(f.dump() == baseline and f.call('action', id='prior', generation=f.generation)['can_undo'], 'late '+kind+' failure rolls back all business rows, sequences, receipt and prior undo point')
    with OrganizeFixture() as f:
        f.organize('undo_failure')
        f.execute("CREATE TRIGGER synthetic_failure BEFORE DELETE ON metadata WHEN OLD.value='合成整理类别' BEGIN SELECT RAISE(ABORT,'synthetic organizer undo failure'); END")
        baseline = f.dump(); f.failed('undo', id='undo_failure', body=dict(generation=f.generation))
        check(f.dump() == baseline, 'late undo deletion failure restores lists, entries, reminders, items, history and local pointers atomically')
        f.execute('DROP TRIGGER synthetic_failure')
        check(f.call('undo', id='undo_failure', body=dict(generation=f.generation))['status'] == 'undone', 'transient undo failure does not consume the request')


def undo_conflicts():
    kinds = ['item_edit','item_history','consume','archive','photo','external_list','order_source','shared_metadata','metadata_edit',
             'reminder_edit','complete','renew','reminder_log','series_link','delete_reminder','list_edit','toggle','append_entry','delete_entry','delete_list','entry_relink']
    for kind in kinds:
        with OrganizeFixture() as f:
            receipt, _, _ = f.organize('conflict'); item=receipt['item_ids'][0]; reminder=receipt['reminder_ids'][0]; listing=receipt['list_ids'][0]; entry=receipt['lists'][0]['entries'][0]['id']
            if kind=='item_edit': f.call('saveItem', id=item, body=dict(name='人工改名', quantity=2, category='合成整理类别'))
            elif kind=='item_history': f.execute("INSERT INTO item_history(item_id,action,detail,member_id) VALUES(?,'save','后续历史',1)", (item,))
            elif kind=='consume': f.call('consume', id=item, body=dict(quantity=1))
            elif kind=='archive': f.call('archive', id=item)
            elif kind=='photo': f.execute("INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,'image/jpeg',?,'synthetic')",(item,b'synthetic'))
            elif kind=='external_list': f.call('saveList', body=dict(name='外部清单', entries=[dict(item_id=item)]))
            elif kind=='order_source': f.execute("INSERT INTO import_sources(source_key,item_id,source_file,source_row) VALUES('synthetic',?,'synthetic.xlsx',1)",(item,))
            elif kind=='shared_metadata': f.call('saveItem', body=dict(name='人工物品', quantity=1, location='合成玄关'))
            elif kind=='metadata_edit': f.call('saveMetadata', id=receipt['metadata_ids'][0], body=dict(kind='category', value='人工分类', fields=[]))
            elif kind=='reminder_edit': f.call('saveReminder', id=reminder, body=dict(name='人工事项', due_date='2028-01-01'))
            elif kind=='complete': f.call('completeReminder', id=reminder)
            elif kind=='renew': f.call('completeReminder', id=reminder, body=dict(renew_date='2028-01-15'))
            elif kind=='reminder_log': f.execute("INSERT INTO reminder_logs(reminder_id,scheduled_date,member_id) VALUES(?,'2027-01-15',1)",(reminder,))
            elif kind=='series_link': f.execute("INSERT INTO reminders(name,due_date,series_id) SELECT '后续续期','2028-01-15',series_id FROM reminders WHERE id=?",(reminder,))
            elif kind=='delete_reminder': f.call('deleteReminder', id=reminder)
            elif kind=='list_edit': f.call('saveList', id=listing, body=dict(name='人工改清单'))
            elif kind=='toggle': f.call('toggleEntry', id=entry, body=dict(checked=True))
            elif kind=='append_entry': f.call('saveEntry', id=listing, body=dict(title='新增项目'))
            elif kind=='delete_entry': f.call('deleteEntry', id=entry)
            elif kind=='delete_list': f.call('deleteList', id=listing)
            else:
                other=f.call('saveItem', body=dict(name='人工关联物品', quantity=1))['id']; f.execute('UPDATE list_entries SET item_id=? WHERE id=?',(other,entry))
            baseline=f.dump(); f.failed('undo','AI_UNDO_CONFLICT',id='conflict',body=dict(generation=f.generation))
            check(f.dump()==baseline and not f.call('action',id='conflict',generation=f.generation)['can_undo'], kind+' blocks whole undo and preserves all subsequent rows')


def guards_cancellation_concurrency():
    with OrganizeFixture() as f:
        plan=f.plan(); preview=f.call('preview',body=plan); body=dict(plan,request_id='stale',preview_hash=preview['hash'])
        f.call('saveMetadata',body=dict(kind='category',value='合成整理类别'))
        baseline=f.dump(); f.failed('commit','AI_PREVIEW_CHANGED',body=body)
        check(f.dump()==baseline,'changed preview normalization rejects all four sections before saving')
        body=dict(f.plan(),request_id='cancelled',preview_hash=f.call('preview',body=f.plan())['hash'])
        backup=f.call('backup')['data']; cancelled=f.call('cancel',id='cancelled',body=f.plan())
        check(cancelled==dict(version=3,cancelled=True,request_id='cancelled',generation=f.generation,mode='organize') and f.call('cancel',id='cancelled',body=f.plan())==cancelled and f.call('backup')['data']==backup,'organize cancellation is durable, idempotent and edits no business rows')
        f.failed('commit','AI_REQUEST_CANCELLED',body=body); f.failed('action','AI_REQUEST_CANCELLED',id='cancelled',generation=f.generation)
        changed=f.plan(); changed['document']['lists'][0]['name']='changed'
        f.failed('cancel','AI_REQUEST_CONFLICT',id='cancelled',body=changed)
        check(f.call('backup')['data']==backup,'late cancelled commits and changed-content nonce reuse cannot write')
        receipt,body,_=f.organize('completed')
        cancelled=f.call('cancel',id='completed',body=f.plan())
        check(not cancelled['cancelled'] and cancelled['receipt']==receipt,'cancellation after commit returns the actual saved receipt')
        baseline=f.dump(); bad=copy.deepcopy(body); bad['generation']='0'*32
        f.failed('commit','AI_STALE_GENERATION',body=bad)
        check(f.dump()==baseline,'stale generation cannot replay or mutate the current household')
        old=f.generation; backup=f.call('backup'); f.call('restore',body=backup); f.generation=f.call('context')['generation']
        f.failed('commit','AI_STALE_GENERATION',body=body); f.failed('undo','AI_STALE_GENERATION',id='completed',body=dict(generation=old))
        check(old!=f.generation,'restore invalidates organize generation and undo eligibility without a schema migration')
    with OrganizeFixture() as f:
        plan=f.plan(); body=dict(plan,request_id='same',preview_hash=f.call('preview',body=plan)['hash']); start=time.time()+.3
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:f.call('commit',body=body,start_at=start),range(4)))
        check(all(r==results[0] for r in results) and len(f.call('backup')['data']['reminders'])==1 and len(f.call('backup')['data']['lists'])==2,'four concurrent retries create exactly one complete four-section batch')
    for iteration in range(3):
        with OrganizeFixture() as f:
            plan=f.plan(); body=dict(plan,request_id='race',preview_hash=f.call('preview',body=plan)['hash']); start=time.time()+.3
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                commit=pool.submit(f.raw,'commit',body=body,start_at=start); cancel=pool.submit(f.call,'cancel',id='race',body=plan,start_at=start)
                committed=commit.result(); cancelled=cancel.result()
            data=f.call('backup')['data']
            check((committed['ok'] and not cancelled['cancelled'] and len(data['items'])==1 and len(data['reminders'])==1 and len(data['lists'])==2) or (not committed['ok'] and committed['code']=='AI_REQUEST_CANCELLED' and cancelled['cancelled'] and not data['items'] and not data['reminders'] and not data['lists']), 'commit/cancel race '+str(iteration+1)+' serializes to a complete save or a complete cancellation')


def http_contract():
    with api.server() as (url,_):
        client=api.Client(url); context=client.call('/ai/context'); plan=dict(version=3,generation=context['generation'],mode='organize',document=document())
        original=client.call('/backup')['data']; preview=client.call('/ai/actions/preview',plan)
        check(client.call('/backup')['data']==original and preview['can_commit'],'HTTP organize preview has no family writes')
        invalid=[]
        for section in ['metadata','items','reminders','lists']:
            bad=copy.deepcopy(plan); bad['document'][section]={}; invalid.append(bad)
        for field in ['fields','custom_fields']:
            bad=copy.deepcopy(plan); bad['document']['metadata'][0][field]={}; invalid.append(bad)
        bad=copy.deepcopy(plan); bad['document']['items'][0]['tags']={}; invalid.append(bad)
        bad=copy.deepcopy(plan); bad['document']['items'][0]['custom_values']=[]; invalid.append(bad)
        bad=copy.deepcopy(plan); bad['document']['lists'][0]['entries']={}; invalid.append(bad)
        for bad in invalid:
            client.call('/ai/actions/preview',bad,status=422); client.call('/ai/actions/bad_types/cancel',bad,status=422)
        check(client.call('/backup')['data']==original,'HTTP preview and cancel reject array/object confusion throughout the full document')
        receipt=client.call('/ai/actions/commit',dict(plan,request_id='http_full',preview_hash=preview['hash']))
        check(receipt['version']==3 and receipt['can_undo'] and client.call('/ai/actions/http_full?generation='+context['generation'])==receipt,'HTTP commit and recovery return the same durable full receipt')
        cancelled=client.call('/ai/actions/http_cancel/cancel',plan)
        late=client.call('/ai/actions/commit',dict(plan,request_id='http_cancel',preview_hash=preview['hash']),status=409)
        check(cancelled['cancelled'] and late['code']=='AI_REQUEST_CANCELLED','HTTP cancel blocks a late organizer commit')
        undone=client.call('/ai/actions/http_full/undo',dict(generation=context['generation']))
        check(undone['status']=='undone' and client.call('/backup')['data']==original,'HTTP full undo restores the original household business data')


def golden_hashes():
    golden=json.loads((ROOT/'test/fixtures/v182_organize_golden.json').read_text())
    with OrganizeFixture() as f:
        f.execute("UPDATE local_state SET value=? WHERE key='ai:generation'",(golden['generation'],)); f.generation=golden['generation']
        receipt,_,preview=f.organize('golden',golden['document'])
        check(preview['hash']==golden['preview_hash'] and preview['source_hash']==golden['source_hash'] and receipt['document_hash']==golden['document_hash'],'PHP preview, source and records hashes match the shared Android parity fixture')


def main():
    full_save_replay_undo(); subsets_normalization_and_file_contract(); validation(); rollback(); undo_conflicts(); guards_cancellation_concurrency(); golden_hashes(); http_contract()
    print(f'{COUNT} organizer PHP checks passed using only owned temporary synthetic households.')


if __name__=='__main__': main()
