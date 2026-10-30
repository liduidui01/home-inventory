#!/usr/bin/env python3
"""v1.6 item views and outfit/outing flows with a disposable household."""
import base64
import json
from pathlib import Path
import tempfile
import sqlite3
import api
from browser_runtime import chrome_run
ROOT=Path(__file__).resolve().parents[1]

def seed(client):
    for n in range(61):client.call('/items',{'name':f'分页物品{n+1:02}','quantity':2,'purchased_date':'2025-01-01'},status=201)
    for name,date in [('购买最新','2026-10-20'),('购买最旧','2020-01-01'),('购买缺失',None)]:client.call('/items',{'name':name,'quantity':1,'purchased_date':date},status=201)
    photo={'mime':'image/jpeg','data':base64.b64encode((ROOT/'web/android/app/src/test/resources/fixtures/plain.jpg').read_bytes()).decode()}
    for name,tag in [('合成衬衫','上身'),('合成外套','上身'),('合成长裤','下身'),('合成鞋子','鞋子'),('合成围巾','配饰'),('待标记衣物','')]:
        client.call('/items',{'name':name,'quantity':2,'category':'衣物','location':'卧室 / 衣柜','tags':([tag,'NAVY'] if name=='合成衬衫' else [tag]) if tag else [],**({'photo':photo} if name=='合成衬衫' else {})},status=201)
    archived=client.call('/items',{'name':'归档定位目标','quantity':1,'purchased_date':'2023-01-01'},status=201)['id'];client.call(f'/items/{archived}/archive',{})
    legacy=client.call('/lists',{'name':'旧关联清单','note':'保留旧关联和勾选'},status=201)['id']
    item=next(x for x in client.state()['items'] if x['name']=='合成衬衫')
    entry=client.call(f'/lists/{legacy}/entries',{'item_id':item['id'],'quantity':2},status=201)['id'];client.call(f'/list-entries/{entry}',{'checked':True},method='PUT')
    client.call(f'/lists/{legacy}/entries',{'title':'检查门窗','quantity':1},status=201)
    other=client.call('/items',{'name':'混合格式晚归档','quantity':1},status=201)['id'];client.call(f'/items/{other}/archive',{})
    return archived,other

def main():
    with tempfile.TemporaryDirectory(prefix='household-v160-ui-') as temporary:
        router=Path(temporary)/'router.php';router.write_text('<?php\nif(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__v160_test"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(ROOT/'test/v160_browser.html'))+');return;}return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,data):
            archived,other=seed(api.Client(url))
            with sqlite3.connect(data/'household.db') as db:
                db.execute("UPDATE items SET archived_at='2026-01-02T10:00:00+08:00' WHERE id=?",(archived,))
                db.execute("UPDATE items SET archived_at='2026-01-02 13:00:00' WHERE id=?",(other,))
                db.execute("UPDATE items SET updated_at='2000-01-02T10:00:00+08:00' WHERE name='购买最新'")
                db.execute("UPDATE items SET updated_at='2000-01-02 03:00:00' WHERE name='购买最旧'")
            result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=95000','--window-size=1440,1100','--dump-dom',url+'/__v160_test'],timeout=120)
            dom=result.stdout.decode('utf-8',errors='replace');Path('/tmp/household-v160-browser.html').write_text(dom)
            start=dom.find('<pre id="result"');report=dom[start:dom.find('</pre>',start)];print(report)
            if 'data-status="passed"' not in report:raise SystemExit('v1.6 browser check failed; see /tmp/household-v160-browser.html')
if __name__=='__main__':main()
