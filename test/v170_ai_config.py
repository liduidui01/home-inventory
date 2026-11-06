#!/usr/bin/env python3
"""Shared AI configuration/bridge checks; synthetic native replies, no provider calls."""
import json
from pathlib import Path
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory(prefix='household-ai-config-') as directory:
        temp=Path(directory);entry=temp/'entry.ts'
        entry.write_text('\n'.join('export * from '+json.dumps(str(ROOT/'web/src/ai'/name))+';' for name in ['config.ts','errors.ts','native.ts']))
        config={'root':str(ROOT/'web'),'configFile':False,'logLevel':'warn','build':{'outDir':str(temp/'module'),'emptyOutDir':True,'minify':False,'lib':{'entry':str(entry),'formats':['es']}}}
        code='import {build} from '+json.dumps(str(ROOT/'web/node_modules/vite/dist/node/index.js'))+';const config='+json.dumps(config)+';config.build.lib.fileName=()=>"config-test.mjs";await build(config);'
        subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True,timeout=30)
        runner=temp/'run.mjs'
        runner.write_text('import check from '+json.dumps((ROOT/'test/v170_ai_config.spec.mjs').as_uri())+';\n'
          'globalThis.window=globalThis;globalThis.fetch=()=>{throw Error("No provider network in this test")};\n'
          'const mode=process.argv[2];globalThis.__aiCalls=[];globalThis.__aiHandler=async()=>({ok:true,data:{version:1,actions:["config.get","config.save","models.list"]}});\n'
          'if(mode==="android"){globalThis.androidBridge={};globalThis.Capacitor={PluginHeaders:[{name:"HouseholdAi",methods:[{name:"invoke",rtype:"promise"}]}],nativePromise:async(name,method,options)=>{globalThis.__aiCalls.push({name,method,...options});return {content:JSON.stringify(await globalThis.__aiHandler(options))}}};}\n'
          'const ai=await import('+json.dumps((temp/'module/config-test.mjs').as_uri())+');\n'
          'const count=await check(ai,mode);console.log(count+" AI config/bridge checks passed ("+mode+", no network).");\n')
        for mode in ['windows','android']:subprocess.run(['node',str(runner),mode],check=True,timeout=20)
if __name__=='__main__':main()
