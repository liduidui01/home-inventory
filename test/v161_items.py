#!/usr/bin/env python3
"""v1.6.1 item controls: disposable data, real browser geometry and behavior."""
import json
from pathlib import Path
import tempfile
import sqlite3
import api
from browser_runtime import chrome_run
ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory(prefix='household-v161-items-') as temporary:
        router=Path(temporary)/'router.php'
        router.write_text('<?php\nif(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__v161_items"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(ROOT/'test/v161_items.html'))+');return;}return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,data):
            client=api.Client(url)
            for n in range(61):client.call('/items',{'name':f'分页物品{n+1:02}','quantity':2,'purchased_date':'2025-01-01'},status=201)
            for name,date in [('购买最新','2026-10-20'),('购买最旧','2020-01-01'),('购买缺失',None)]:client.call('/items',{'name':name,'quantity':1,'purchased_date':date},status=201)
            client.call('/items',{'name':'这是一个用来检查手机页面名称不会破坏布局且可以完整查看的很长很长的物品名称','quantity':2,'category':'工具','location':'卧室 / 衣柜 / 顶层 / 透明收纳箱 / 冬季备用长名称位置','note':'第一行备注\n第二行完整备注'},status=201)
            archived=[]
            for name in ['较早归档','较晚归档']:
                item=client.call('/items',{'name':name,'quantity':1},status=201)['id'];client.call(f'/items/{item}/archive',{});archived.append(item)
            with sqlite3.connect(data/'household.db') as db:
                db.execute("UPDATE items SET archived_at='2026-01-01 00:00:00' WHERE id=?",(archived[0],))
                db.execute("UPDATE items SET archived_at='2026-01-02T10:00:00+08:00' WHERE id=?",(archived[1],))
                db.execute("UPDATE items SET updated_at='2000-01-02T10:00:00+08:00' WHERE name='购买最新'")
                db.execute("UPDATE items SET updated_at='2000-01-02 03:00:00' WHERE name='购买最旧'")
            result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=95000','--window-size=1920,1100','--dump-dom',url+'/__v161_items'],timeout=120)
            dom=result.stdout.decode('utf-8',errors='replace');Path('/tmp/household-v161-items.html').write_text(dom)
            start=dom.find('<pre id="result"');report=dom[start:dom.find('</pre>',start)];print(report)
            if 'data-status="passed"' not in report:raise SystemExit('v1.6.1 item check failed; see /tmp/household-v161-items.html')
if __name__=='__main__':main()
