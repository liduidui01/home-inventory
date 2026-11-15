#!/usr/bin/env python3
"""Actual setup coordinator with synthetic native/business boundaries; no network or DB."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='household-ai-setup-state-') as directory:
        temp = Path(directory)
        store = temp / 'synthetic-store.ts'
        store.write_text(
            'import {ref} from ' + json.dumps(str(ROOT / 'web/node_modules/vue/dist/vue.runtime.esm-bundler.js')) + ';\n'
            'export const state=ref({metadata:[{id:1,kind:"location",value:"单间",fields:[],custom_fields:[]}],units:["个"],items:[{name:"DO_NOT_SEND_ITEM_PHOTO_OR_MEMBER"}],members:[{name:"DO_NOT_SEND_ITEM_PHOTO_OR_MEMBER"}]});\n'
            'export const today=()=>"2026-11-06";export const load=async()=>{state.value={...state.value,metadata:globalThis.__setupVisibleMetadata||state.value.metadata}};\n'
            'export const api=(...args:any[])=>globalThis.__setupBusiness(...args);\n'
        )
        store.write_text(store.read_text()+'\nexport const ready=ref(true),pendingWrites=ref(0);\n')
        native = temp / 'synthetic-native.ts'
        native.write_text(
            'export const aiCommand=(...args:any[])=>globalThis.__setupNative(...args);\n'
            'export const getAiSupport=async()=>({available:true,platform:"windows",message:"",capabilities:{version:1,actions:'
            '["capabilities","config.get","config.save","models.list","chat.generate","chat.cancel","history.load","history.save","history.clear"]}});\n'
        )
        entry = temp / 'entry.ts'
        entry.write_text('export {useDailyAi} from ' + json.dumps(str(ROOT / 'web/src/ai/daily.ts')) + ';\n')
        # Alias only the two real coordinator boundaries. Protocol, configuration,
        # history validation, business validation, Vue and daily.ts remain actual code.
        config = {
            'configFile': False, 'root': str(ROOT / 'web'), 'logLevel': 'warn',
            'build': {'outDir': str(temp / 'module'), 'emptyOutDir': True, 'minify': False,
                      'lib': {'entry': str(entry), 'formats': ['es']}},
        }
        code = (
            'import {build} from ' + json.dumps(str(ROOT / 'web/node_modules/vite/dist/node/index.js')) + ';\n'
            'const config=' + json.dumps(config) + ';\n'
            'config.plugins=[{name:"synthetic-setup-boundaries",enforce:"pre",resolveId(id,importer){'
            'if(!importer?.startsWith(' + json.dumps(str(ROOT / 'web/src/ai') + '/') + '))return;'
            'if(id==="../store")return ' + json.dumps(str(store)) + ';'
            'if(id==="./native")return ' + json.dumps(str(native)) + ';}}];\n'
            'config.build.lib.fileName=()=>"setup-state.mjs";await build(config);\n'
        )
        subprocess.run(['node', '--input-type=module', '-e', code], cwd=ROOT, check=True, timeout=30)
        runner = temp / 'run.mjs'
        runner.write_text(
            'import check from ' + json.dumps((ROOT / 'test/v170_ai_setup_state.spec.mjs').as_uri()) + ';\n'
            'globalThis.fetch=()=>{throw Error("No network in the setup state test")};\n'
            'globalThis.window={addEventListener(){},removeEventListener(){}};\n'
            'globalThis.document={hidden:false,addEventListener(){},removeEventListener(){}};\n'
            'const ai=await import(' + json.dumps((temp / 'module/setup-state.mjs').as_uri()) + ');\n'
            'const count=await check(ai);console.log(count+" setup coordinator checks passed (synthetic boundaries, no provider or database).");\n'
        )
        subprocess.run(['node', str(runner)], cwd=ROOT, check=True, timeout=30)


if __name__ == '__main__':
    main()
