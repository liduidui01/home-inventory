#!/usr/bin/env python3
"""Compare Android bundles in the same headless Chrome with real animation frames."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import threading
from urllib.parse import urlsplit

from browser_runtime import chrome_run

ROOT = Path(__file__).resolve().parents[1]
PAGE = '''<!doctype html><meta charset="utf-8">
<style>body{margin:0}iframe{border:0;display:block}</style>
<iframe src="/app/index.html" width="393" height="873"></iframe>
<img hidden src="/hold">
<script>
const frame=document.querySelector('iframe')
const doc=()=>frame.contentDocument
const wait=async predicate=>{
 for(let i=0;i<600;i++){
  if(predicate())return
  await new Promise(resolve=>setTimeout(resolve,15))
 }
 throw Error('Missing element: '+predicate)
}
const paint=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function run(){
 await wait(()=>doc().querySelector('.android-today .android-week'))
 const begin=performance.now()
 doc().querySelector('.android-tabs button:last-child').click()
 await wait(()=>doc().querySelector('.android-stock-row'))
 await paint()
 const first=performance.now()-begin
 const toggle=doc().querySelector('button[aria-label="搜索物品"]')
 if(toggle)toggle.click()
 await wait(()=>doc().querySelector('input[aria-label="搜索物品"]'))
 const search=doc().querySelector('input[aria-label="搜索物品"]')
 const measure=async(fn,valid)=>{
  const start=performance.now()
  fn()
  await paint()
  const elapsed=performance.now()-start
  if(!valid())throw Error('Invalid rendered result: '+valid)
  return Math.round(elapsed*10)/10
 }
 const find=value=>measure(()=>{
  search.value=value
  search.dispatchEvent(new Event('input',{bubbles:true}))
 },()=>doc().querySelectorAll('.android-stock-row').length===(value?1:30))
 const firstSearch=await find('厨房 05000')
 await find('')
 const queries=[],resets=[],panels=[]
 for(let i=0;i<20;i++){
  queries.push(await find('厨房 '+String(5000-2*i).padStart(5,'0')))
  resets.push(await find(''))
  panels.push(await measure(()=>doc().querySelector('.android-create-button').click(),()=>doc().querySelector('dialog[open] input[name=name]')))
  doc().querySelector('dialog[open] header button').click()
  await wait(()=>!doc().querySelector('dialog[open]'))
  await pause(180)
 }
 if(doc().querySelector('.stock-main')){
  const win=frame.contentWindow
  win.householdSystemDark=true
  win.dispatchEvent(new win.Event('household-theme'))
  await paint()
  await pause(250)
  const color=selector=>win.getComputedStyle(doc().querySelector(selector)).color
  if(color('.stock-main strong')!=='rgb(251, 240, 242)'||color('.android-tools .android-icon')!=='rgb(203, 189, 197)')throw Error('Dark theme contrast')
 }
 const p95=times=>times.sort((a,b)=>a-b)[Math.ceil(times.length*.95)-1]
 return {firstItems:Math.round(first),firstSearch,searchP95:p95(queries),clearP95:p95(resets),createP95:p95(panels)}
}
run().catch(e=>({error:String(e)})).then(data=>fetch('/report',{method:'POST',body:JSON.stringify(data)}))
</script>'''
SEED = '''
const native=window.Capacitor.nativePromise
window.Capacitor.nativePromise=async(plugin,method,options)=>{
 if(plugin!=='Household'||method!=='request')return native(plugin,method,options)
 let data={}
 if(options.path==='/state'){
  const items=Array.from({length:5000},(_,n)=>({
   id:n+1,name:'合成物品 '+String(n+1).padStart(5,'0'),category:'日用品',location:n%2?'厨房':'客厅',
   unit:'件',quantity:3,low_stock:false,attention:false,tags:['常用'],updated_at:'2026-01-01 10:30:00',
   purchased_date:'2026-01-01',days_left:null,brand:'',note:'合成的商品规格和购买记录。'.repeat(8)
  }))
  data={items,metadata:[],members:[],reminders:[],lists:[],units:['件'],family_name:'测试',today:'2026-11-23'}
 }else if(options.path.startsWith('/timeline'))data={entries:[],dates:[],today:'2026-11-23'}
 else if(options.path==='/ui/context')data={generation:'performance',revision:'1'}
 return {status:200,content:JSON.stringify(data)}
}
'''

def measure(build):
    finished = threading.Event()
    report = {}
    test = ROOT / 'test'
    bridge = (test/'v182_android_shell_ui.mock.js').read_text().replace('/__v182_android_shell_mock#/assistant','/app/index.html#/reminders')
    pages = {'/':PAGE, '/ai.js':(test/'v182_organizer_ui.mock.js').read_text(), '/shell.js':bridge+SEED,
             '/app/index.html':(build/'index.html').read_text().replace('<head>','<head><script src="/ai.js"></script><script src="/shell.js"></script>')}

    class Handler(BaseHTTPRequestHandler):
        def respond(self, content=b'', mime='text/plain'):
            self.send_response(200)
            self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            path=urlsplit(self.path).path
            if path=='/hold':
                # Keep --dump-dom alive without Chrome's virtual clock.
                finished.wait(30)
                return self.respond()
            mime=mimetypes.guess_type(path)[0] or 'text/html'
            if path in pages:
                return self.respond(pages[path].encode(),mime)
            asset=(build/path.removeprefix('/app/')).resolve()
            if asset.is_relative_to(build) and asset.is_file():
                return self.respond(asset.read_bytes(),mime)
            self.send_error(404)

        def do_POST(self):
            if self.path!='/report':
                return self.send_error(404)
            report.update(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            self.respond()
            finished.set()

        def log_message(self,*args):
            pass

    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            chrome_run(['--headless=new','--disable-gpu','--no-proxy-server','--window-size=500,970',
                        '--dump-dom',f'http://127.0.0.1:{server.server_port}/'],timeout=45)
        finally:
            finished.set()
            server.shutdown()
    assert report and 'error' not in report, report
    print(build.name, json.dumps(report), flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundles',nargs='*',type=Path,default=[ROOT/'.release/android-web'])
    for directory in parser.parse_args().bundles:
        measure(directory.resolve())
