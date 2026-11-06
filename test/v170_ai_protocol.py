#!/usr/bin/env python3
"""Exercise the actual shared AI pure modules with synthetic REST responses only."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='household-ai-protocol-') as directory:
        temp=Path(directory)
        entry=temp/'entry.ts'
        entry.write_text('export * from '+json.dumps(str(ROOT/'web/src/ai/protocol.ts'))+';\n'
                         'export * from '+json.dumps(str(ROOT/'web/src/ai/organizer.ts'))+';\n')
        config={'root':str(ROOT/'web'),'configFile':False,'logLevel':'warn',
                'build':{'outDir':str(temp/'module'),'emptyOutDir':True,'minify':False,
                         'lib':{'entry':str(entry),'formats':['es']}}}
        code='import {build} from '+json.dumps(str(ROOT/'web/node_modules/vite/dist/node/index.js'))+';const config='+json.dumps(config)+';config.build.lib.fileName=()=>"ai-test.mjs";await build(config);'
        subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True,timeout=30)
        runner=temp/'run.mjs'
        runner.write_text('import check from '+json.dumps((ROOT/'test/v170_ai_protocol.spec.mjs').as_uri())+';\n'
                          'const ai=await import('+json.dumps((temp/'module/ai-test.mjs').as_uri())+');\n'
                          'const fixture='+ (ROOT/'test/fixtures/v170/acceptance.json').read_text()+';\n'
                          'const checks=check(ai,fixture);console.log(checks.length+" AI protocol checks passed (synthetic, no network or writes).");\n')
        subprocess.run(['node',str(runner)],cwd=ROOT,check=True,timeout=20)


if __name__=='__main__':main()
