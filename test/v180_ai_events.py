#!/usr/bin/env python3
"""Validate real event readers and both source-aware JS transports, no network."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='household-ai-events-') as directory:
        temp = Path(directory)
        entry = temp / 'entry.ts'
        entry.write_text('\n'.join('export * from ' + json.dumps(str(ROOT / 'web/src/ai' / name)) + ';'
                                   for name in ['events.ts', 'errors.ts', 'native.ts', 'protocol.ts']))
        config = dict(root=str(ROOT / 'web'), configFile=False, logLevel='warn', build=dict(
            outDir=str(temp / 'module'), emptyOutDir=True, minify=False,
            lib=dict(entry=str(entry), formats=['es'], fileName='events-test')))
        subprocess.run(['node', '--input-type=module', '-e',
                        'import {build} from ' + json.dumps(str(ROOT / 'web/node_modules/vite/dist/node/index.js')) + ';await build(' + json.dumps(config) + ');'],
                       cwd=ROOT, check=True, timeout=30)
        (temp / 'package.json').write_text('{"type":"module"}\n')
        runner = temp / 'run.mjs'
        runner.write_text('import check from ' + json.dumps((ROOT / 'test/v180_ai_events.spec.mjs').as_uri()) + ';\n'
                          'globalThis.window=globalThis;globalThis.self=globalThis;globalThis.top=globalThis;\n'
                          'globalThis.fetch=()=>{throw Error("Provider network forbidden")};\n'
                          'if(process.argv[2]==="android")globalThis.androidBridge={};\n'
                          'const ai=await import(' + json.dumps((temp / 'module/events-test.js').as_uri()) + ');\n'
                          'console.log(await check(ai,process.argv[2])+" AI event/transport checks passed ("+process.argv[2]+", no network).");\n')
        for mode in ['windows', 'android']:
            subprocess.run(['node', str(runner), mode], cwd=ROOT, check=True, timeout=30)


if __name__ == '__main__':
    main()
