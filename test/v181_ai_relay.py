#!/usr/bin/env python3
"""Relay v3 contracts against shared synthetic fixtures, with no network or household writes."""
import json
from pathlib import Path
import subprocess
import tempfile
ROOT = Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory(prefix='household-query-contract-') as directory:
        temp = Path(directory)
        store = temp / 'store.ts'
        store.write_text('export const api=(...args)=>globalThis.__queryApi(...args); export const state={value:{items:[],metadata:[]}},today=()=>\"2026-11-18\";\n')
        entry = temp / 'entry.ts'
        entry.write_text('\n'.join('export * from '+json.dumps(str(ROOT/'web/src/ai'/name))+';' for name in ['query.ts','errors.ts','config.ts','protocol.ts']))
        config = dict(root=str(ROOT/'web'), configFile=False, logLevel='warn', build=dict(outDir=str(temp/'module'),emptyOutDir=True,minify=False,lib=dict(entry=str(entry),formats=['es'],fileName='query-test')))
        code = ('import {build} from '+json.dumps(str(ROOT/'web/node_modules/vite/dist/node/index.js'))+';const config='+json.dumps(config)+';'
                'config.plugins=[{name:"query-test-boundary",enforce:"pre",resolveId(id,importer){if(importer?.startsWith('+json.dumps(str(ROOT/'web/src/ai')+'/')+')&&id==="../store")return '+json.dumps(str(store))+';}}];await build(config);')
        subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True,timeout=30)
        (temp/'package.json').write_text('{"type":"module"}\n')
        runner=temp/'run.mjs'
        runner.write_text('import check from '+json.dumps((ROOT/'test/v181_ai_relay.spec.mjs').as_uri())+';globalThis.__queryGolden='+json.dumps(json.loads((ROOT/'test/fixtures/v181-relay.json').read_text()))+';globalThis.fetch=()=>{throw Error("Provider network forbidden")};const ai=await import('+json.dumps((temp/'module/query-test.js').as_uri())+');console.log(await check(ai,globalThis.__queryGolden)+" relay/config/protocol checks passed (no provider or family writes).");')
        subprocess.run(['node',str(runner)],cwd=ROOT,check=True,timeout=30)
if __name__=='__main__':main()
