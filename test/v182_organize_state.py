#!/usr/bin/env python3
"""Real shared organizer modules with synthetic provider/history and disposable PHP data."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT/'test/v182_organize_probe.php'


def probe(directory, operation, **values):
    result=subprocess.run(['php',str(PROBE)],cwd=ROOT,env=dict(os.environ,HOME_INVENTORY_AI_TEST_DATA=str(directory)),
        input=json.dumps(dict(operation=operation,**values)),capture_output=True,text=True,check=True,timeout=20)
    value=json.loads(result.stdout)
    assert value['ok'],value
    return value['data']


def main():
    with tempfile.TemporaryDirectory(prefix='household-v182-organize-state-') as directory:
        temp=Path(directory)
        data=temp/'household'; data.mkdir(); (data/'.ai-test-owned').write_text('Synthetic shared organizer test\n')
        golden_data=temp/'golden'; golden_data.mkdir(); (golden_data/'.ai-test-owned').write_text('Synthetic hash parity test\n')
        probe(data,'context'); probe(golden_data,'context')
        golden=json.loads((ROOT/'test/fixtures/v182_organize_golden.json').read_text())
        with sqlite3.connect(golden_data/'household.db') as db: db.execute("UPDATE local_state SET value=? WHERE key='ai:generation'",(golden['generation'],))
        probe(data,'saveItem',body=dict(name='PRIVATE_ITEM_DO_NOT_SEND',quantity=4,category='食品',note='个人备忘必须保留'))
        store=temp/'synthetic-store.ts'
        store.write_text('import {ref} from '+json.dumps(str(ROOT/'web/node_modules/vue/dist/vue.runtime.esm-bundler.js'))+';\n'
            'export const state=ref(globalThis.__organizeReadState());\n'
            'export const today=()=>"2026-11-14";export const load=async()=>{state.value=globalThis.__organizeReadState()};\n'
            'export const api=(...args:any[])=>globalThis.__organizeBusiness(...args);\n')
        store.write_text(store.read_text()+'\nexport const ready=ref(true),pendingWrites=ref(0);\n')
        native=temp/'synthetic-native.ts'
        native.write_text('export const aiCommand=(...args:any[])=>globalThis.__organizeNative(...args);\n'
            'export const getAiSupport=async()=>globalThis.__organizeSupport();\n')
        entry=temp/'entry.ts'
        entry.write_text('\n'.join('export * from '+json.dumps(str(ROOT/'web/src/ai'/name))+';' for name in ['daily.ts','protocol.ts','history.ts','business.ts']))
        config={'configFile':False,'root':str(ROOT/'web'),'logLevel':'warn','build':{'outDir':str(temp/'module'),'emptyOutDir':True,'minify':False,'lib':{'entry':str(entry),'formats':['es']}}}
        code='import {build} from '+json.dumps(str(ROOT/'web/node_modules/vite/dist/node/index.js'))+';\nconst config='+json.dumps(config)+';\n'
        code+='config.plugins=[{name:"organizer-test-boundaries",enforce:"pre",resolveId(id,importer){if(!importer?.startsWith('+json.dumps(str(ROOT/'web/src/ai')+'/')+'))return;if(id==="../store")return '+json.dumps(str(store))+';if(id==="./native")return '+json.dumps(str(native))+';}}];\n'
        code+='config.build.lib.fileName=()=>"organize-state.mjs";await build(config);\n'
        subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True,timeout=40)
        runner=temp/'run.mjs'
        runner.write_text('import {spawnSync} from "node:child_process";import {webcrypto} from "node:crypto";import {writeFileSync,openSync,closeSync} from "node:fs";\n'
            'import check from '+json.dumps((ROOT/'test/v182_organize_state.spec.mjs').as_uri())+';\n'
            'globalThis.crypto??=webcrypto;globalThis.fetch=()=>{throw Error("No provider network in organizer tests")};\n'
            'globalThis.window={addEventListener(){},removeEventListener(){}};globalThis.document={hidden:false,addEventListener(){},removeEventListener(){}};\n'
            'globalThis.__organizeProbe=(operation,values={},golden=false)=>{const path='+json.dumps(str(temp/'request.json'))+';writeFileSync(path,JSON.stringify({operation,...values}));const input=openSync(path,"r");let result;try{result=spawnSync("php",['+json.dumps(str(PROBE))+'],{cwd:'+json.dumps(str(ROOT))+',env:{...process.env,HOME_INVENTORY_AI_TEST_DATA:golden?'+json.dumps(str(golden_data))+':'+json.dumps(str(data))+'},stdio:[input,"pipe","pipe"],encoding:"utf8",timeout:20000})}finally{closeSync(input)}if(result.status!==0||result.stderr)throw Error(result.stderr||result.error?.message||"PHP probe failed");const value=JSON.parse(result.stdout);if(!value.ok)throw Object.assign(Error(value.error),{code:value.code,status:value.code==="AI_ACTION_NOT_FOUND"?404:409});return value.data};\n'
            'globalThis.__organizeReadState=()=>{const data=globalThis.__organizeProbe("backup").data;return {metadata:data.metadata.map(row=>({...row,fields:JSON.parse(row.fields_json),custom_fields:JSON.parse(row.custom_fields_json)})),items:data.items,members:[{name:"PRIVATE_MEMBER_DO_NOT_SEND"}],units:["件","个"]}};\n'
            'const ai=await import('+json.dumps((temp/'module/organize-state.mjs').as_uri())+');const count=await check(ai,'+json.dumps(golden)+');console.log(count+" shared organizer checks passed (actual TS modules and PHP business data, synthetic provider/history).");\n')
        subprocess.run(['node',str(runner)],cwd=ROOT,check=True,timeout=90)


if __name__=='__main__':main()
