#!/usr/bin/env python3
"""Actual Vue answer state/protocol/config with injected native boundaries, no network."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='household-ai-answer-') as directory:
        temp = Path(directory)
        native = temp / 'native.ts'
        native.write_text('export const aiCommand=()=>{throw Error("Injected command required")};export const getAiSupport=()=>{throw Error("Injected support required")};\n')
        entry = temp / 'entry.ts'
        entry.write_text('\n'.join('export * from ' + json.dumps(str(ROOT / 'web/src/ai' / (name + '.ts'))) + ';' for name in ['answer', 'metrics', 'errors']))
        config = {'configFile': False, 'root': str(ROOT / 'web'), 'logLevel': 'warn',
                  'build': {'outDir': str(temp / 'module'), 'emptyOutDir': True, 'minify': False,
                            'lib': {'entry': str(entry), 'formats': ['es']}}}
        code = ('import {build} from ' + json.dumps(str(ROOT / 'web/node_modules/vite/dist/node/index.js')) + ';\n'
                'const config=' + json.dumps(config) + ';\n'
                'config.plugins=[{name:"injected-answer-boundary",enforce:"pre",resolveId(id,importer){'
                'if(importer?.endsWith("/ai/answer.ts")&&id==="./native")return ' + json.dumps(str(native)) + ';}}];\n'
                'config.build.lib.fileName=()=>"answer.mjs";await build(config);\n')
        subprocess.run(['node', '--input-type=module', '-e', code], cwd=ROOT, check=True, timeout=30)
        runner = temp / 'run.mjs'
        runner.write_text('import check from ' + json.dumps((ROOT / 'test/v180_ai_answer.spec.mjs').as_uri()) + ';\n'
                          'globalThis.fetch=()=>{throw Error("No network allowed")};\n'
                          'globalThis.window=new EventTarget();globalThis.document=new EventTarget();document.hidden=false;\n'
                          'const ai=await import(' + json.dumps((temp / 'module/answer.mjs').as_uri()) + ');\n'
                          'console.log(await check(ai)+" answer checks passed (actual Vue, synthetic native, no network or household writes).");\n')
        subprocess.run(['node', str(runner)], cwd=ROOT, check=True, timeout=30)


if __name__ == '__main__':
    main()
