#!/usr/bin/env python3
"""Confirmed inventory-operation coordinator with synthetic native/API boundaries."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='household-ai-assistant-') as directory:
        temp = Path(directory)
        store = temp / 'store.ts'
        store.write_text('import {ref} from ' + json.dumps(str(ROOT / 'web/node_modules/vue/dist/vue.runtime.esm-bundler.js')) + ';\n'
                         'export const state=ref({metadata:[],units:["个"],items:[],members:[]});\n'
                         'export const today=()=>"2026-11-07";export const load=async()=>{};\n'
                         'export class ApiError extends Error{constructor(message,status,code){super(message);this.status=status;this.code=code}}\n'
                         'export const api=(...args)=>globalThis.__assistantApi(...args);\n')
        store.write_text(store.read_text()+'\nexport const ready=ref(true),pendingWrites=ref(0);\n')
        native = temp / 'native.ts'
        native.write_text('export const aiCommand=(...args)=>globalThis.__assistantNative(...args);\n'
                          'export const getAiSupport=()=>globalThis.__assistantSupport();\n')
        entry = temp / 'entry.ts'
        entry.write_text('\n'.join('export * from ' + json.dumps(str(ROOT / 'web/src/ai' / name)) + ';'
                                   for name in ['daily.ts', 'history.ts', 'errors.ts', 'query.ts', 'metrics.ts', 'operations.ts']) + '\nexport {ApiError} from ' + json.dumps(str(store)) + ';\n')
        config = dict(root=str(ROOT / 'web'), configFile=False, logLevel='warn', build=dict(
            outDir=str(temp / 'module'), emptyOutDir=True, minify=False,
            lib=dict(entry=str(entry), formats=['es'], fileName='assistant-test')))
        code = ('import {build} from ' + json.dumps(str(ROOT / 'web/node_modules/vite/dist/node/index.js')) + ';\n'
                'const config=' + json.dumps(config) + ';\n'
                'config.plugins=[{name:"assistant-test-boundaries",enforce:"pre",resolveId(id,importer){'
                'if(!importer?.startsWith(' + json.dumps(str(ROOT / 'web/src/ai') + '/') + '))return;'
                'if(id==="../store")return ' + json.dumps(str(store)) + ';'
                'if(id==="./native")return ' + json.dumps(str(native)) + ';}}];await build(config);')
        subprocess.run(['node', '--input-type=module', '-e', code], cwd=ROOT, check=True, timeout=30)
        (temp / 'package.json').write_text('{"type":"module"}\n')
        runner = temp / 'run.mjs'
        runner.write_text('import check from ' + json.dumps((ROOT / 'test/v180_ai_operations_state.spec.mjs').as_uri()) + ';\n'
                          'globalThis.fetch=()=>{throw Error("Provider network forbidden")};\n'
                          'globalThis.window={addEventListener(){},removeEventListener(){}};\n'
                          'globalThis.document={hidden:false,addEventListener(){},removeEventListener(){}};\n'
                          'const ai=await import(' + json.dumps((temp / 'module/assistant-test.js').as_uri()) + ');\n'
                          'console.log(await check(ai)+" operation coordinator checks passed (no network or family writes).");\n')
        subprocess.run(['node', str(runner)], cwd=ROOT, check=True, timeout=30)


if __name__ == '__main__':
    main()
