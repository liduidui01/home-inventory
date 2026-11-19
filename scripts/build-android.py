#!/usr/bin/env python3
"""Build and verify a signed household APK using a project-local toolchain/key."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('android_setup',ROOT/'scripts/setup-android.py')
setup=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-ai-defaults', type=Path, help='Private JSON input for a local test APK')
    options=parser.parse_args()
    private_defaults=options.private_ai_defaults
    if private_defaults is not None:
        private_defaults=private_defaults.resolve()
        if not private_defaults.is_file():parser.error('找不到测试密钥的私有输入文件')
    signing=ROOT/'.private/android-signing'
    key=signing/'release.p12';password=signing/'password.txt'
    if not key.is_file() or not password.is_file() or not key.stat().st_size or not password.read_text().strip():
        raise RuntimeError('Original Android signing key/password is missing; refusing to create a replacement release identity')
    subprocess.run([sys.executable,str(ROOT/'scripts/build-ai-guide.py')],check=True)
    if not (setup.TOOLS/'sdk/build-tools/36.0.0/apksigner').is_file():setup.main()
    env=setup.environment()
    env.pop('HOUSEHOLD_PRIVATE_AI_DEFAULTS',None)
    if private_defaults is not None:env['HOUSEHOLD_PRIVATE_AI_DEFAULTS']=str(private_defaults)
    env.update(HOUSEHOLD_KEYSTORE_FILE=str(key),HOUSEHOLD_KEYSTORE_PASSWORD=password.read_text().strip(),HOUSEHOLD_KEY_ALIAS='household')
    subprocess.run(['npm','run','build:android'],cwd=ROOT/'web',env=env,check=True)
    subprocess.run(['npx','--no-install','cap','sync','android'],cwd=ROOT/'web',env=env,check=True)
    notices=['家中物品 — third-party software notices\n']
    for name in ['vue','vue-router','lucide-vue-next','qrcode','@capacitor/core','@capacitor/android','@capacitor/barcode-scanner','html5-qrcode']:
        folder=ROOT/'web/node_modules'/name
        licenseFile=next((folder/n for n in ['LICENSE','LICENSE.txt','LICENSE.md','license','LICENSE-MIT'] if (folder/n).is_file()),None)
        if not licenseFile:raise RuntimeError('Missing dependency license: '+name)
        notices.append('\n=== '+name+' ===\n'+licenseFile.read_text())
    notices.append('\nAndroidX, Kotlin, ZXing, OkHttp 4.12.0, Okio 3.6.0 — Apache License 2.0\n'+(ROOT/'licenses/Apache-2.0.txt').read_text())
    notices.append('\nOSBarcodeLib-Android / ionbarcode-android\n'+(ROOT/'licenses/OSBarcodeLib-Android-LICENSE.txt').read_text())
    noticePath=ROOT/'web/android/app/src/main/assets/third-party-notices.txt'
    noticePath.write_text('\n'.join(notices))
    subprocess.run(['./gradlew','--offline','--no-daemon','--no-build-cache','assembleRelease'],cwd=ROOT/'web/android',env=env,check=True)
    apk=ROOT/'web/android/app/build/outputs/apk/release/app-release.apk'
    subprocess.run([str(setup.TOOLS/'sdk/build-tools/36.0.0/apksigner'),'verify','--verbose','--print-certs',str(apk)],env=env,check=True)
    version=json.loads((ROOT/'web/package.json').read_text())['version']
    label='-小范围测试' if private_defaults else ''
    name=f'家中物品-安装包-Android-arm64-v8a-v{version}{label}.apk'
    output=ROOT/'dist'/f'v{version}'/name;output.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(apk,output)
    digest=hashlib.file_digest(output.open('rb'),'sha256').hexdigest()
    output.with_suffix('.apk.sha256').write_text(digest+'  '+output.name+'\n')
    print('Signed APK: '+str(output)+'\nSHA-256: '+digest)

if __name__=='__main__':main()
