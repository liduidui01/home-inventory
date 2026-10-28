#!/usr/bin/env python3
"""Use existing Windows Chrome from WSL with a disposable profile and database."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('api_checks',ROOT/'test/api.py');api=importlib.util.module_from_spec(spec);spec.loader.exec_module(api)
chrome=Path('/mnt/c/Program Files/Google/Chrome/Application/chrome.exe')
if not chrome.is_file():raise SystemExit('Optional browser test requires an existing Windows Chrome installation.')
with tempfile.TemporaryDirectory(prefix='household-browser-') as temp:
    temp=Path(temp);router=temp/'router.php'
    router.write_text('<?php\nif(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__ui_test"){header("Content-Type: text/html; charset=UTF-8");readfile('+json.dumps(str(ROOT/'test/browser.html'))+');return;}\nreturn require '+json.dumps(str(ROOT/'router.php'))+';\n')
    win=lambda path:subprocess.check_output(['wslpath','-w',str(path)],text=True).strip()
    with api.server(router) as (url,_):
        result=subprocess.run([str(chrome),'--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--user-data-dir='+win(temp/'profile'),'--virtual-time-budget=40000','--window-size=1440,1300','--screenshot='+win(Path('/tmp/household-browser.png')),'--dump-dom',url+'/__ui_test'],capture_output=True,timeout=60)
        dom=result.stdout.decode('utf-8',errors='replace');Path('/tmp/household-browser.html').write_text(dom)
        start=dom.find('<pre id="result"');report=dom[start:dom.find('</pre>',start)];print(report)
        if 'data-status="passed"' not in report:
            print('Browser exit:',result.returncode)
            print(result.stderr.decode('utf-8',errors='replace')[-1500:])
            raise SystemExit('Browser regression failed; see /tmp/household-browser.html')
