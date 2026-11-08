#!/usr/bin/env python3
"""Run model/config/transport checks against real shared modules with no network."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='household-ai-models-') as directory:
        temp = Path(directory)
        entry = temp / 'entry.ts'
        entry.write_text('\n'.join('export * from ' + json.dumps(str(ROOT / 'web/src/ai' / name)) + ';'
                                   for name in ['config.ts', 'errors.ts', 'models.ts', 'protocol.ts']))
        config = dict(root=str(ROOT / 'web'), configFile=False, logLevel='warn', build=dict(
            outDir=str(temp / 'module'), emptyOutDir=True, minify=False,
            lib=dict(entry=str(entry), formats=['es'], fileName='models-test')))
        code = 'import {build} from ' + json.dumps(str(ROOT / 'web/node_modules/vite/dist/node/index.js')) + ';await build(' + json.dumps(config) + ');'
        subprocess.run(['node', '--input-type=module', '-e', code], cwd=ROOT, check=True, timeout=30)
        runner = temp / 'run.mjs'
        runner.write_text('import check from ' + json.dumps((ROOT / 'test/v180_ai_models.spec.mjs').as_uri()) + ';\n'
                          'globalThis.fetch=()=>{throw Error("Provider network forbidden")};\n'
                          'const ai=await import(' + json.dumps((temp / 'module/models-test.js').as_uri()) + ');\n'
                          'console.log(check(ai)+" model/config/transport checks passed (no network).");\n')
        # Vite uses .js without a surrounding package.json; choose ESM explicitly.
        (temp / 'package.json').write_text('{"type":"module"}\n')
        subprocess.run(['node', str(runner)], cwd=ROOT, check=True, timeout=20)


if __name__ == '__main__':
    main()
