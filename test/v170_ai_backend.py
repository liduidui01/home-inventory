#!/usr/bin/env python3
"""AI action HTTP contract checks on disposable synthetic households only."""
import base64
import copy
import json
from pathlib import Path
import re
import sqlite3
import api

ROOT=Path(__file__).resolve().parents[1]
COUNT=0


def check(value,message):
    global COUNT
    assert value,message
    COUNT+=1
    print('PASS '+message,flush=True)


def document(items=None,metadata=None):
    return {'format':'household-import','version':1,'metadata':metadata or [],'items':items or []}


class Household:
    def __init__(self,url,client=None):
        self.c=client or api.Client(url)
        self.generation=self.c.call('/ai/context')['generation']
        self.serial=0

    def preview(self,doc,mode='daily',status=200,**extra):
        return self.c.call('/ai/actions/preview',dict(generation=self.generation,mode=mode,document=doc,**extra),status=status)

    def prepare(self,doc,mode='daily',request_id=None):
        preview=self.preview(doc,mode)
        assert preview['can_commit'],preview
        self.serial+=1
        return dict(generation=self.generation,mode=mode,document=doc,request_id=request_id or f'synthetic_{self.serial}',preview_hash=preview['hash'])

    def commit(self,doc,mode='daily',request_id=None):
        body=self.prepare(doc,mode,request_id)
        return self.c.call('/ai/actions/commit',body),body

    def undo(self,request_id,status=200):
        return self.c.call(f'/ai/actions/{request_id}/undo',{'generation':self.generation},status=status)

    def receipt(self,request_id,status=200):
        return self.c.call(f'/ai/actions/{request_id}?generation={self.generation}',status=status)

    def data(self):
        return self.c.call('/backup')['data']


def ordinary_registration():
    with api.server() as (url,directory):
        h=Household(url);c=h.c
        check(bool(re.fullmatch('[a-f0-9]{32}',h.generation)),'AI generation is an opaque versioned household identity')
        c.call('/metadata',{'kind':'location','value':'冰箱 / 冷藏'},status=201)
        fixture=json.loads((ROOT/'test/fixtures/v170/acceptance.json').read_text())
        orange=next(case for case in fixture['cases'] if case['id']=='daily_oranges')['expected']['items'][0]
        doc=document([orange]);before=h.data();preview=h.preview(doc)
        check(h.data()==before and preview['can_commit'] and not preview['duplicate'],'AI preview validates the orange fixture without household writes')
        check(preview['generation']==h.generation and preview['mode']=='daily' and re.fullmatch('[a-f0-9]{64}',preview['hash']),'preview binds its normalized content to generation and mode')
        first,body=h.commit(doc,request_id='orange_first')
        check(first['id']==first['request_id']=='orange_first' and first['generation']==h.generation and first['mode']=='daily' and first['status']=='committed','actual registration returns the action receipt rather than model success text')
        item_id=first['item_ids'][0];row=next(i for i in c.state()['items'] if i['id']==item_id)
        check(len(first['items'])==1 and all(first['items'][0][k]==row[k] for k in ['id','name','quantity','unit','location','category']),'receipt result cards use actual persisted item fields')
        check(first['summary']['items']==1 and first['summary']['total_quantity']==5 and row['quantity']==5 and row['unit']=='个','orange fixture saves the exact actual quantity and unit')
        check(all(row[k] is None for k in ['due_date','purchased_date','shelf_life_days','price']) and row['reminder_time']=='09:00','unknown optional purchase and expiry values stay empty with a default reminder clock')
        check(first['can_undo'] and re.fullmatch('[a-f0-9]{64}',first['document_hash']),'new action exposes one eligible undo and a document digest')
        before=h.data();again=c.call('/ai/actions/commit',body)
        check(again==first and h.data()==before,'lost-response retry returns the original result without a second write')
        check(h.receipt('orange_first')==first,'a fresh HTTP query retrieves the durable receipt')
        check(api.Client(url).call('/ai/actions/orange_first')==first,'another manager session can retrieve a committed action')
        changed=copy.deepcopy(body);changed['document']['items'][0]['quantity']=6
        conflict=c.call('/ai/actions/commit',changed,status=409)
        check(conflict['code']=='AI_REQUEST_CONFLICT' and h.data()==before,'same action id with different purchase content is rejected atomically')
        second,_=h.commit(doc,request_id='orange_second')
        check(len(c.state()['items'])==2 and sum(i['quantity'] for i in c.state()['items'])==10 and second['item_ids']!=first['item_ids'],'two independent identical purchases create two rows rather than merging stock')
        check(not h.receipt('orange_first')['can_undo'] and h.receipt('orange_second')['can_undo'],'only the most recent batch remains eligible for undo')
        check(c.call('/ai/context')['generation']==h.generation,'ordinary registration leaves the data generation stable')
        exported=c.call('/backup')
        with sqlite3.connect(directory/'household.db') as db:
            local=db.execute("SELECT key FROM local_state WHERE key LIKE 'ai:%'").fetchall()
        check(local and 'local_state' not in exported['data'] and 'orange_first' not in json.dumps(exported),'AI local action state is persisted but excluded from complete household backups')
        missing=h.receipt('does_not_exist',status=404)
        check(missing['code']=='AI_ACTION_NOT_FOUND','missing action queries are explicit rather than claiming no previous write')


def normalization_and_metadata():
    with api.server() as (url,_):
        h=Household(url);c=h.c
        config={'kind':'category','value':'合成茶叶','fields':['purchase','price'],'custom_fields':[{'key':'grams','label':'净重','type':'number'},{'key':'warranty','label':'保修日期','type':'date'}]}
        category=c.call('/metadata',config,status=201)['id'];metadata_before=next(m for m in c.state()['metadata'] if m['id']==category)
        doc=document([{'name':'合成茶','quantity':2,'category':'合成茶叶','location':'合成厨房 / 柜子','brand':'合成品牌','state':'合成待用','tags':['合成绿茶'],'unit':'罐','purchased_date':'2026-10-01','due_date':'2026-12-01','shelf_life_days':61,'min_quantity':1,'reminder_days':5,'reminder_time':'18:35','price':20,'note':'第一行\n第二行','custom_values':{'grams':200,'warranty':'2027-10-01'}}],
            [{'kind':'category','value':'合成茶叶','fields':['expiry'],'custom_fields':[]}])
        result,_=h.commit(doc);row=next(i for i in c.state()['items'] if i['id']==result['item_ids'][0])
        check(row['purchased_date']=='2026-10-01' and row['due_date']=='2026-12-01' and row['reminder_time']=='18:35' and row['custom_values']=={'grams':200,'warranty':'2027-10-01'},'AI append reuses the established date, reminder and custom field behavior')
        check(next(m for m in c.state()['metadata'] if m['id']==category)==metadata_before,'AI never overwrites an existing category configuration')
        actual={(m['kind'],m['value']) for m in result['metadata']}
        check(actual=={('location','合成厨房 / 柜子'),('brand','合成品牌'),('state','合成待用'),('tag','合成绿茶')} and len(result['metadata_ids'])==4,'receipt owns every implicitly created location, brand, state and tag')
        check(category not in result['metadata_ids'],'pre-existing category is not claimed by the batch')
        undone=h.undo(result['request_id'])
        check(undone['status']=='undone' and not c.state()['items'] and not any(m['id'] in result['metadata_ids'] for m in c.state()['metadata']),'undo removes only the batch items and its exclusive new metadata')
        check(next(m for m in c.state()['metadata'] if m['id']==category)==metadata_before,'undo preserves the pre-existing category configuration')
        tolerant=document([{'name':'选填错误物品','quantity':0,'category':'未知分类','due_date':'bad','purchased_date':'2026-02-30','price':-1,'reminder_time':'25:90','min_quantity':-2}])
        preview=h.preview(tolerant)
        check(preview['can_commit'] and preview['warnings'],'invalid optional fields warn while valid necessary information remains importable')
        result,_=h.commit(tolerant);row=next(i for i in c.state()['items'] if i['id']==result['item_ids'][0])
        check(row['quantity']==0 and row['category']=='未分类' and row['price'] is None and row['due_date'] is None and row['purchased_date'] is None and row['min_quantity'] is None and row['reminder_time']=='09:00','optional invalid values are ignored without inventing quantities or dates')


def setup_and_stale_preview():
    with api.server() as (url,_):
        h=Household(url);c=h.c
        c.call('/metadata',{'kind':'location','value':'单间'},status=201)
        locations=['单间','单间 / 置物架','单间 / 置物架 / 第1层','单间 / 置物架 / 第2层']
        doc=document(metadata=[{'kind':'location','value':v} for v in locations]);before=h.data()
        body=h.prepare(doc,'setup','setup_one')
        check(h.data()==before,'setup remains preview-only until explicit action commit')
        missing=copy.deepcopy(body);missing.pop('preview_hash');c.call('/ai/actions/commit',missing,status=422)
        check(h.data()==before,'setup commit without the application preview hash cannot write')
        result=c.call('/ai/actions/commit',body)
        check(result['summary']['items']==0 and result['summary']['metadata']==3 and not c.state()['items'],'single-room setup appends only the three missing locations, inventing no inventory')
        no_op=h.preview(doc,'setup')
        check(not no_op['can_commit'] and no_op['errors'],'setup consisting solely of existing metadata cannot create an empty undo batch')
        h.undo('setup_one')
        check([m['value'] for m in c.state()['metadata'] if m['kind']=='location']==['单间'],'undo setup retains the location that existed before AI')
        next_doc=document([{'name':'预览后登记','quantity':1}],metadata=[{'kind':'location','value':'会变化的位置'}])
        stale=h.prepare(next_doc,request_id='stale_preview')
        c.call('/metadata',{'kind':'location','value':'会变化的位置'},status=201);before=h.data()
        changed=c.call('/ai/actions/commit',stale,status=409)
        check(changed['code']=='AI_PREVIEW_CHANGED' and h.data()==before,'changed normalization requires a fresh preview before any registration')
        new_body=h.prepare(next_doc,request_id='stale_preview')
        check(c.call('/ai/actions/commit',new_body)['status']=='committed','a failed stale-preview attempt does not consume its action id')


def file_import_deduplication_is_separate():
    with api.server() as (url,directory):
        h=Household(url);c=h.c;doc=document([{'name':'合成重复购买','quantity':5,'category':'食品'}])
        preview=c.call('/household-import/preview',{'document':doc});c.call('/household-import/commit',{'document':doc,'hash':preview['hash']})
        with sqlite3.connect(directory/'household.db') as db:before=db.execute('SELECT * FROM import_batches').fetchall()
        preview=h.preview(doc)
        check(not preview['duplicate'] and preview['can_commit'],'AI preview does not inherit ordinary file-import duplication refusal')
        result,_=h.commit(doc)
        with sqlite3.connect(directory/'household.db') as db:after=db.execute('SELECT * FROM import_batches').fetchall()
        check(before==after and len(c.state()['items'])==2 and result['summary']['items']==1,'AI has its own request deduplication and leaves file import markers untouched')
        check(c.call('/household-import/preview',{'document':doc})['duplicate'],'ordinary file duplication protection remains intact after AI writes')
    with api.server() as (url,_):
        h=Household(url);doc=document([{'name':'先AI后文件','quantity':1,'category':'食品'}]);h.commit(doc)
        check(not h.c.call('/household-import/preview',{'document':doc})['duplicate'],'an AI action does not mark a matching file as already imported')


def one_undo_point_and_unrelated_work():
    with api.server() as (url,_):
        h=Household(url);c=h.c
        first,first_body=h.commit(document([{'name':'第一批','quantity':1,'category':'食品'}]),request_id='first')
        second,second_body=h.commit(document([{'name':'第二批','quantity':2,'category':'食品'}]),request_id='second')
        replay=c.call('/ai/actions/commit',first_body)
        check(not replay['can_undo'] and h.receipt('second')['can_undo'],'retrying an older committed action cannot steal the newest undo point')
        before=h.data();rejected=h.undo('first',status=409)
        check(rejected['code']=='AI_NOT_LATEST' and h.data()==before,'older action undo is rejected without partial effects')
        unrelated=c.call('/items',{'name':'人工保留物品','quantity':3,'location':'人工抽屉','category':'工具'},status=201)['id']
        undone=h.undo('second')
        check(undone['status']=='undone' and not undone['can_undo'] and {i['id'] for i in c.state()['items']}=={first['item_ids'][0],unrelated},'latest-batch undo keeps older purchases and unrelated manual work')
        before=h.data();again=h.undo('second')
        check(again['status']=='undone' and h.data()==before,'repeated undo is idempotent')
        check(not h.receipt('first')['can_undo'] and h.undo('first',status=409)['code']=='AI_NOT_LATEST','undo never restores an earlier undo level')
        third,_=h.commit(document([{'name':'第三批','quantity':1,'category':'食品'}]),request_id='third')
        check(h.undo('second')['status']=='undone' and h.receipt('third')['can_undo'],'repeated old undo cannot erase the current undo point')
        check(c.call('/ai/actions/commit',second_body)['status']=='undone' and h.receipt('third')['can_undo'],'retrying an undone action does not recreate its deleted items or replace the latest point')


def conflicts_preserve_the_entire_batch():
    for kind in ['item_edit','list_reference','photo','shared_metadata','metadata_edit','consume']:
        with api.server() as (url,_):
            h=Household(url);c=h.c
            doc=document([{'name':'第一件','quantity':2,'location':'AI合成位置','category':'AI合成分类'},{'name':'第二件','quantity':1,'category':'食品'}],
                [{'kind':'category','value':'AI合成分类','fields':['purchase']}])
            receipt,_=h.commit(doc);item=receipt['item_ids'][0]
            if kind=='item_edit':c.call(f'/items/{item}',{'name':'人工改名','quantity':2,'category':'AI合成分类','location':'AI合成位置'},method='PUT')
            elif kind=='list_reference':
                listing=c.call('/lists',{'name':'人工清单'},status=201)['id'];c.call(f'/lists/{listing}/entries',{'item_id':item},status=201)
            elif kind=='photo':
                photo=(ROOT/'web/android/app/src/test/resources/fixtures/plain.jpg').read_bytes()
                c.call(f'/items/{item}/photo',{'mime':'image/jpeg','data':base64.b64encode(photo).decode()},method='PUT')
            elif kind=='shared_metadata':c.call('/items',{'name':'使用AI新位置的人工物品','quantity':1,'location':'AI合成位置','category':'食品'},status=201)
            elif kind=='metadata_edit':
                metadata=next(m for m in receipt['metadata'] if m['kind']=='category')
                c.call(f'/metadata/{metadata["id"]}',{'kind':'category','value':'AI合成分类','fields':['expiry']},method='PUT')
            else:c.call(f'/items/{item}/consume',{'quantity':1})
            before=h.data();result=h.undo(receipt['request_id'],status=409)
            check(result['code']=='AI_UNDO_CONFLICT' and h.data()==before,f'{kind} blocks the whole undo and preserves all manual work')
            check(not h.receipt(receipt['request_id'])['can_undo'],f'{kind} is reflected in the receipt eligibility rather than promising a usable undo')


def strict_inputs_and_permissions():
    with api.server() as (url,_):
        h=Household(url);c=h.c;good=document([{'name':'合法物品','quantity':1}]);before=h.data()
        invalid=[document([{'quantity':1}]),document([{'name':'','quantity':1}]),document([{'name':'x'}]),document([{'name':'x','quantity':-1}]),document([{'name':'x','quantity':'5'}]),document([{'name':'x','quantity':True}]),document(),
            dict(good,items={}),dict(good,metadata={}),dict(good,version=2),dict(good,format='other'),dict(good,members=[]),dict(good,permissions={'owner':True}),
            dict(good,reminders=[{'name':'不在范围','due_date':'2026-12-01'}]),dict(good,lists=[{'name':'不在范围'}]),
            document([{'name':'x','quantity':1,'photo':None}]),document([{'name':'x','quantity':1,'member_id':1}]),document([{'name':'x','quantity':1,'api_key':'synthetic-secret'}]),
            document([{'name':'x','quantity':1,'custom_values':{'nested':{'owner':True}}}]),document([{'name':'x','quantity':1,'custom_values':{'api_key':'synthetic-secret'}}]),
            document([{'name':'x','quantity':1}],metadata=[{'kind':'location','value':'测试','owner':True}]),document([{'name':'x','quantity':1}],metadata=[{'kind':'category','value':'测试','custom_fields':[{'key':'size','label':'大小','type':'text','permissions':True}]}])]
        for doc in invalid:h.preview(doc,status=422)
        check(h.data()==before,'missing required values, invalid structures, unsupported sections and sensitive fields cannot write')
        for extra in [{'owner':True},{'member_id':1},{'api_key':'synthetic-secret'}]:h.preview(good,status=422,**extra)
        check(h.data()==before,'request envelope cannot carry ownership, attribution or credentials')
        optional=document([{'name':'合成选填警告','quantity':1}],metadata=[{'kind':'category','value':'合成错误字段','custom_fields':[{'key':[],'label':'合成','type':'text'}]}])
        preview=h.preview(optional)
        check(preview['can_commit'] and preview['warnings'] and h.data()==before,'malformed optional custom-field keys produce warnings without PHP output corruption or writes')
        oversized=document([{'name':'超大','quantity':1,'note':'中'*(5*1024*1024//3+1)}]);h.preview(oversized,status=422)
        too_many=document([{'name':'x','quantity':1}]*20001);h.preview(too_many,status=422)
        check(h.data()==before,'5 MiB and 20,000-record limits reject the whole document')
        prepared=h.prepare(good,request_id='valid')
        for invalid_id in ['', 'x'*81,'space id','../unsafe']:
            c.call('/ai/actions/commit',dict(prepared,request_id=invalid_id),status=422)
        bad_generation=dict(prepared,generation='0'*32)
        check(c.call('/ai/actions/commit',bad_generation,status=409)['code']=='AI_STALE_GENERATION' and h.data()==before,'invalid action ids and a stale generation never enter the write transaction')
        stranger=api.Client(url,owner=False);stranger.call('/ai/context',status=401);stranger.call('/ai/actions/commit',prepared,status=401)
        invite=c.call('/family/invite',{'name':'合成家人'},status=201);member=api.Client(url,owner=False);member.call('/invitations/'+invite['token'],{})
        mh=Household(url,member);receipt,_=mh.commit(document([{'name':'家人AI物品','quantity':2,'category':'食品'}]),request_id='member_purchase')
        history=c.call(f'/items/{receipt["item_ids"][0]}/history')
        check(history[0]['member_name']=='合成家人' and not member.state()['can_manage_members'],'ordinary family member may register and retains the actual attribution without administrator rights')
        member.call('/family/invite',{'name':'越权'},status=403);member.call('/family/switch',{'member_id':1},status=403);member.call('/family/members/1',method='DELETE',status=403)
        check(not member.state()['can_manage_members'],'AI access cannot promote a member or authorize member management')
        c.call('/family/members/'+str(invite['member_id']),method='DELETE')
        member.call('/ai/context',status=403);member.call('/ai/actions/member_purchase',status=401)
        check(any(i['id']==receipt['item_ids'][0] for i in c.state()['items']),'revoked session is rejected while its household records and history stay retained')


def main():
    ordinary_registration();normalization_and_metadata();setup_and_stale_preview();file_import_deduplication_is_separate();one_undo_point_and_unrelated_work();conflicts_preserve_the_entire_batch();strict_inputs_and_permissions()
    print(f'{COUNT} AI PHP API checks passed using temporary synthetic households only.')


if __name__=='__main__':main()
