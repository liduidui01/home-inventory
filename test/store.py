#!/usr/bin/env python3
"""Check the compiled Vue state module with controlled browser Fetch responses.

Node supplies the standards-based Fetch/Response/AbortController APIs. Only the
minimal window/document interfaces used by this data module are stubbed; actual
page rendering is separately covered by browser.py and Windows desktop tests.
"""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='household-store-') as directory:
        temp=Path(directory)
        config={'root':str(ROOT/'web'),'configFile':False,'logLevel':'warn','define':{'process.env.NODE_ENV':'"production"'},'build':{'outDir':str(temp/'module'),'emptyOutDir':True,'minify':False,'lib':{'entry':str(ROOT/'web/src/store.ts'),'formats':['es'],'fileName':{'es':'store-test.mjs'}}}}
        # Vite's fileName function keeps the temporary output an explicit ESM.
        config['build']['lib']['fileName']='store-test'
        code='import {build} from '+json.dumps(str(ROOT/'web/node_modules/vite/dist/node/index.js'))+';const config='+json.dumps(config)+';config.build.lib.fileName=()=>"store-test.mjs";await build(config);'
        subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True)
        runner=temp/'run.mjs'
        runner.write_text('import check from '+json.dumps((ROOT/'test/store.spec.mjs').as_uri())+';\n'
                          'globalThis.document={hidden:false,createElement:()=>({})};globalThis.window=globalThis;\n'
                          'const store=await import('+json.dumps((temp/'module/store-test.mjs').as_uri())+');\n'
                          'const checks=await check(store);console.log(checks.join("\\n")+"\\n"+checks.length+" state refresh checks passed.");\n')
        subprocess.run(['node',str(runner)],check=True,timeout=15)


if __name__=='__main__':main()
