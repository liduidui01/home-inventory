#!/usr/bin/env python3
"""Real UI regressions for drafts, history races, concurrent checks and exports."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
from browser_runtime import chrome_run

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('api_checks',ROOT/'test/api.py')
api=importlib.util.module_from_spec(spec);spec.loader.exec_module(api)


def main():
    with tempfile.TemporaryDirectory(prefix='household-quality-') as directory:
        router=Path(directory)/'router.php'
        router.write_text('<?php\nif(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__quality_test"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(ROOT/'test/browser_quality.html'))+');return;}\nreturn require '+json.dumps(str(ROOT/'router.php'))+';\n')
        with api.server(router) as (url,_):
            result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=65000','--window-size=1440,1200','--dump-dom',url+'/__quality_test'],timeout=80)
            dom=result.stdout.decode('utf-8',errors='replace');Path('/tmp/household-quality-browser.html').write_text(dom)
            start=dom.find('<pre id="result"');report=dom[start:dom.find('</pre>',start)];print(report)
            if 'data-status="passed"' not in report:
                print(result.stderr.decode('utf-8',errors='replace')[-1400:]);raise SystemExit('UI quality test failed; see /tmp/household-quality-browser.html')


if __name__=='__main__':main()
