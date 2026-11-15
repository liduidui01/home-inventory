#!/usr/bin/env python3
"""Shared assistant/insights against real disposable PHP, synthetic provider and history."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory(prefix='household-v191-shared-') as directory:
        temp=Path(directory);data=temp/'data';data.mkdir();(data/'.ai-test-owned').write_text('Synthetic test\n')
        store=temp/'store.ts';store.write_text('import {ref} from '+json.dumps(str(ROOT/'web/node_modules/vue/dist/vue.runtime.esm-bundler.js'))+';\n'
            'export const state=ref({items:[],metadata:[],units:[],members:[],reminders:[],lists:[]}),ready=ref(true),pendingWrites=ref(0);\n'
            'export const today=()=>"2026-11-14";export const load=async()=>{state.value=await globalThis.__api("/state")};export const api=(...args)=>globalThis.__api(...args);\n')
        native=temp/'native.ts';native.write_text('export const aiCommand=(...args)=>globalThis.__native(...args);export const getAiSupport=async()=>globalThis.__support;\n')
        entry=temp/'entry.ts';entry.write_text('\n'.join('export * from '+json.dumps(str(ROOT/'web/src/ai'/name))+';' for name in ['daily.ts','household.ts','insights.ts','query.ts','history.ts','errors.ts'])+'\nexport {state,load} from '+json.dumps(str(store))+';')
        config=dict(root=str(ROOT/'web'),configFile=False,logLevel='warn',build=dict(outDir=str(temp/'module'),emptyOutDir=True,minify=False,lib=dict(entry=str(entry),formats=['es'],fileName='test')))
        script='import {build} from '+json.dumps(str(ROOT/'web/node_modules/vite/dist/node/index.js'))+';const c='+json.dumps(config)+';c.plugins=[{name:"boundaries",enforce:"pre",resolveId(id,from){if(!from?.startsWith('+json.dumps(str(ROOT/'web/src/ai')+'/')+'))return;if(id==="../store")return '+json.dumps(str(store))+';if(id==="./native")return '+json.dumps(str(native))+';}}];await build(c);'
        subprocess.run(['node','--input-type=module','-e',script],cwd=ROOT,check=True,timeout=40)
        (temp/'package.json').write_text('{"type":"module"}')
        runner=temp/'run.mjs';runner.write_text('import check from '+json.dumps((ROOT/'test/v191_shared.spec.mjs').as_uri())+';await check('+json.dumps(str(ROOT))+','+json.dumps(str(data))+','+json.dumps((temp/'module/test.js').as_uri())+');')
        subprocess.run(['node',str(runner)],cwd=ROOT,check=True,timeout=90)

if __name__=='__main__':main()
