#!/usr/bin/env python3
"""Importer behavior plus bounded, optional validation of the four private reference workbooks.
Only aggregate results are printed. Source workbooks are never changed or copied into the repo.
"""
import base64
import copy
import datetime as dt
import hashlib
import http.cookiejar
import importlib.util
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('api_checks',ROOT/'test/api.py')
checks=importlib.util.module_from_spec(spec);spec.loader.exec_module(checks)
count=0

def check(value,message):
    global count
    if not value:raise AssertionError(message)
    count+=1;print('PASS '+message,flush=True)

class Client:
    def __init__(self,url):
        self.url=url;self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        if url in checks.TOKENS:self.call('/auth/owner',{'token':checks.TOKENS[url]})
    def call(self,path,body=None,method=None,status=200):
        request=urllib.request.Request(self.url+'/api/v1'+path,data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None,method=method or ('POST' if body is not None else 'GET'),headers={'Content-Type':'application/json'})
        try:r=self.opener.open(request,timeout=120)
        except urllib.error.HTTPError as e:r=e
        data=json.loads(r.read())
        assert r.status==status,f'{path}: wanted {status}, got {r.status}: {data.get("error", "unexpected response")}'
        return data

def file_body(paths):return {'files':[{'name':p.name,'content_base64':base64.b64encode(p.read_bytes()).decode()} for p in paths]}

def synthetic(c):
    csv='订单号,订单提交时间,商品名称,型号款式,商品数量,实付金额\nTEST-A,2025-10-01 10:00:00,洗衣液4瓶装,仅用于内部哈希不应保存,2,100\nTEST-B,2025-11-02 12:00:00,洗衣液4瓶装,同款,1,80\nTEST-C,2026-01-03 09:00:00,羽绒服冬季款,XXL,1,300\nTEST-D,2026-01-04 09:00:00,未识别的记录,不应存备注,1,50'
    p=c.call('/imports/preview',{'format':'csv','content':csv})
    check(p['can_commit'] and len(p['records'])==4,'all order item rows are preserved including unmatched names')
    check(p['records'][0]['quantity']==2,'SKU pack sizes do not multiply the order quantity')
    check(p['records'][0]['category']=='日用品' and p['records'][0]['_expiry_policy']=='needs_expiry' and p['records'][0]['due_date'] is None,'consumables are classified and missing actual expiry is left pending')
    check(p['records'][2]['category']=='衣物' and p['records'][2]['purchased_date']=='2026-01-03' and p['records'][2]['_expiry_policy']=='purchase_only','clothing records keep their purchase date without guessed expiry')
    check(p['records'][3]['category']=='未分类','unmatched orders stay in the unclassified bucket')
    check(all(r['price'] is None for r in p['records']),'order-level paid amounts are not duplicated across products')
    serialized=json.dumps(p,ensure_ascii=False)
    check('仅用于内部哈希不应保存' not in serialized and 'TEST-A' not in serialized,'raw SKU and order identity never enter the normalized preview')
    check(not c.call('/state')['items'],'preview has no inventory or history side effects')
    c.call('/imports/commit',{'records':p['records'],'hash':p['hash']})
    state=c.call('/state');check(len(state['items'])==4 and len([i for i in state['items'] if i['name']=='洗衣液4瓶装'])==2,'different orders of the same product remain separate')
    check(all(i['state']=='待核对' for i in state['items']),'historical purchase quantities are explicitly marked for remaining-stock review')
    repeat=c.call('/imports/preview',{'format':'csv','content':csv})
    check(repeat['summary']['already_imported']==4 and not repeat['can_commit'],'reimport preview identifies previously imported order lines')
    result=c.call('/imports/commit',{'records':p['records'],'hash':p['hash']})
    check(result=={'count':0,'skipped':4,'total':4} and len(c.call('/state')['items'])==4,'repeated commit is idempotent and does not double quantities')
    same_batch=c.call('/imports/preview',{'files':[{'name':'same.csv','content_base64':base64.b64encode(csv.encode()).decode()},{'name':'same-again.csv','content_base64':base64.b64encode(csv.encode()).decode()}]})
    check(same_batch['summary']['duplicates']==4 and same_batch['summary']['already_imported']==4,'within-batch duplicates and existing imports are accounted separately')
    json_order=c.call('/imports/preview',{'records':[{'订单号':'JSON-ORDER','商品名称':'棉质衬衫','商品数量':2,'订单提交时间':'2026-05-06 10:00:00','型号款式':'只参与来源标识'}]})
    check(json_order['records'][0]['purchased_date']=='2026-05-06' and json_order['records'][0].get('_source_key') and 'JSON-ORDER' not in json.dumps(json_order),'JSON order aliases use the same minimal-field and provenance rules')
    before=c.call('/backup')
    c.call('/backup/restore',before)
    check(c.call('/imports/preview',{'format':'csv','content':csv})['summary']['already_imported']==4,'backup restore retains import deduplication identity')
    legacy=copy.deepcopy(before);legacy['version']=1;legacy['data'].pop('import_sources')
    c.call('/backup/restore',legacy)
    check(len(c.call('/state')['items'])==4,'original version-1 backups remain restorable')
    explicit=c.call('/imports/preview',{'records':[{'name':'牙膏','quantity':1,'purchased_date':'2026-01-01','shelf_life_days':90,'produced_date':'2026-02-01'},{'name':'牙膏','quantity':1,'purchased_date':'2026-01-01','shelf_life_days':90},{'name':'棉质衬衫','quantity':1,'purchased_date':'2026-01-01','due_date':'2026-12-01'}]})
    check(explicit['records'][0]['due_date']=='2026-05-02' and explicit['records'][1]['due_date'] is None,'expiry may use explicit production date plus shelf life, never purchase date alone')
    check(explicit['records'][2]['due_date'] is None,'clothing import does not treat a date as a shelf-life deadline')
    bad=c.call('/imports/preview',{'files':[{'name':'broken.xlsx','content_base64':base64.b64encode(b'not-a-workbook').decode()},{'name':'valid.csv','content_base64':base64.b64encode('名称,数量\n未知物品,1'.encode()).decode()}]})
    check(not bad['can_commit'] and bad['errors'] and len(bad['records'])==1,'a broken workbook blocks the entire selected batch rather than silently importing the rest')
    rollback_rows=[{'name':'必须回滚','quantity':1,'category':'未分类','_source_key':'a'*64,'_source_file':'synthetic','_row':1},{'name':'错误','quantity':-1}]
    wire=json.dumps(rollback_rows,ensure_ascii=True,separators=(',',':'))
    c.call('/imports/commit',{'records':rollback_rows,'hash':hashlib.sha256(wire.encode()).hexdigest()},status=422)
    check(not any(i['name']=='必须回滚' for i in c.call('/state')['items']) and not any(r['source_key']=='a'*64 for r in c.call('/backup')['data']['import_sources']),'failed import rolls back both inventory and its source ledger')


def assistant(c):
    def preview(text):
        return c.call('/imports/preview',{'assistant_inspect':True,'files':[{'name':'合成.csv','content_base64':base64.b64encode(text.encode()).decode()}]})
    generation=c.call('/ai/context')['generation']
    unknown=preview('货品信息,购入件数\n模拟零食,2')
    invalid=preview('名称,数量\n合成物品,-2')
    check(not unknown['recognized'] and invalid['recognized'] and invalid['errors'][0]['row']==2,
          'assistant distinguishes unknown layout from an invalid row in a recognized file')
    p=preview('名称,数量\n合成回执物品,2')
    body={'request_id':'test-import-receipt','generation':generation,'records':p['records'],'hash':p['hash'],'revision':p['revision']}
    check(not any(i['name']=='合成回执物品' for i in c.call('/state')['items']),'assistant preview has no side effects')
    c.call('/items',{'name':'并发变动','quantity':1},status=201)
    check(c.call('/imports/commit',body,status=409)['code']=='AI_PREVIEW_CHANGED','changed inventory rejects the old approval')
    p=preview('名称,数量\n合成回执物品,2')
    body.update({'records':p['records'],'hash':p['hash'],'revision':p['revision']})
    receipt=c.call('/imports/commit',body)
    check(receipt['count']==1 and receipt==c.call('/imports/commit',body)==c.call('/imports/receipts/test-import-receipt?generation='+generation),
          'retried import returns the original database receipt, even for a table without order numbers')
    body['request_id']='test-import-cancelled'
    check(c.call('/imports/receipts/test-import-cancelled/cancel',{'generation':generation})['cancelled'] and
          c.call('/imports/commit',body,status=409)['code']=='AI_REQUEST_CANCELLED','closing an uncommitted request prevents late writes')

def real(c,paths):
    body=file_body(paths);p=c.call('/imports/preview',body);s=p['summary']
    check(not p['errors'] and s['source_rows']==1018 and len(p['records'])==1018,'all 1,018 real workbook item rows are recognized without filtering statuses or item types')
    check(s['total_quantity']==1035,'real order quantities total 1,035 without multiplying package descriptions')
    check([f['records'] for f in s['files']]==[290,277,278,173],'all four workbook row totals reconcile to their source files')
    check(all(r['purchased_date'] for r in p['records']),'declared merged order dates are inherited for every item line')
    check(all(r['due_date'] is None and r['shelf_life_days'] is None and r['price'] is None for r in p['records']),'real imports do not invent expiry, shelf life or paid product totals')
    check(len({r['_source_key'] for r in p['records']})==1018,'all distinct order lines have distinct provenance identities')
    check(not c.call('/state')['items'],'real-file preview leaves temporary inventory empty')
    result=c.call('/imports/commit',{'records':p['records'],'hash':p['hash']})
    check(result['count']==1018 and result['skipped']==0,'full real-file import writes every recognized record atomically')
    state=c.call('/state');check(len(state['items'])==1018 and sum(i['quantity'] for i in state['items'])==1035,'persisted inventory count and quantities exactly reconcile')
    check(len(c.call('/backup')['data']['import_sources'])==1018,'every imported real item has a persisted source entry')
    repeated=c.call('/imports/preview',body)
    check(repeated['summary']['already_imported']==1018 and not repeated['can_commit'],'all four real files can be recognized as already imported')
    again=c.call('/imports/commit',{'records':p['records'],'hash':p['hash']})
    check(again['count']==0 and again['skipped']==1018 and len(c.call('/state')['items'])==1018,'a second full real import adds zero duplicate records')
    print('Real reference summary:',json.dumps(s,ensure_ascii=False),flush=True)

if __name__=='__main__':
    with checks.server() as (url,_):synthetic(Client(url));assistant(Client(url))
    paths=[ROOT.parent/f'交易成功订单数据 ({n}).xlsx' for n in range(1,5)]
    if all(p.exists() for p in paths):
        with checks.server() as (url,_):real(Client(url),paths)
    else:print('Reference workbooks not present; synthetic behavior checks completed.')
    print(f'{count} importer checks passed; all temporary databases removed.')
