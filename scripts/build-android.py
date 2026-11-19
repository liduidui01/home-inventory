#!/usr/bin/env python3
"""Build and verify a signed household APK using a project-local toolchain/key."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('android_setup',ROOT/'scripts/setup-android.py')
setup=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup)

MODEL = 'vosk-model-small-cn-0.22.zip'
MODEL_SHA256 = '3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba'

def prepare_speech_model():
    target = ROOT/'.release'/MODEL
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file():
        download = target.with_suffix('.download')
        try:
            with urllib.request.urlopen('https://alphacephei.com/vosk/models/'+MODEL, timeout=90) as source, download.open('wb') as output:
                shutil.copyfileobj(source, output)
            with download.open('rb') as source:
                if hashlib.file_digest(source, 'sha256').hexdigest() != MODEL_SHA256:
                    raise RuntimeError('离线中文模型 SHA-256 校验失败')
            download.replace(target)
        finally:
            download.unlink(missing_ok=True)
    with target.open('rb') as source:
        if hashlib.file_digest(source, 'sha256').hexdigest() != MODEL_SHA256:
            raise RuntimeError('本机离线中文模型 SHA-256 校验失败')

def verify_native_libs(apk):
    with zipfile.ZipFile(apk) as archive:
        libraries = {name for name in archive.namelist() if name.startswith('lib/') and name.endswith('.so')}
        required = {'lib/arm64-v8a/libvosk.so', 'lib/arm64-v8a/libjnidispatch.so'}
        if not required.issubset(libraries) or any(not name.startswith('lib/arm64-v8a/') for name in libraries):
            raise RuntimeError('APK 缺少 ARM64 听写库，或打入了其他架构')
        if archive.getinfo('assets/'+MODEL).file_size < 40_000_000:
            raise RuntimeError('APK 中的离线模型不完整')
        for name in sorted(libraries):
            data = archive.read(name)
            if data[:6] != b'\x7fELF\x02\x01':
                raise RuntimeError('非 64 位小端 ELF: '+name)
            offset = struct.unpack_from('<Q', data, 32)[0]
            entry_size, count = struct.unpack_from('<HH', data, 54)
            for index in range(count):
                start = offset + index * entry_size
                if struct.unpack_from('<I', data, start)[0] == 1 and struct.unpack_from('<Q', data, start+48)[0] < 16384:
                    raise RuntimeError('原生库的 LOAD 段未支持 16 KB 页: '+name)
            print('16 KB ELF: '+name)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-ai-defaults', type=Path, default=ROOT/'.private/ai-defaults-v1.12.4.json',
                        help='Override the local release input for the two preinstalled connections')
    parser.add_argument('--online', action='store_true', help='Allow Gradle to fetch pinned dependencies for this local build')
    options=parser.parse_args()
    private_defaults=options.private_ai_defaults.resolve()
    if not private_defaults.is_file():parser.error('找不到正式安装包的私有连接输入文件')
    prepare_speech_model()
    signing=ROOT/'.private/android-signing'
    key=signing/'release.p12';password=signing/'password.txt'
    if not key.is_file() or not password.is_file() or not key.stat().st_size or not password.read_text().strip():
        raise RuntimeError('Original Android signing key/password is missing; refusing to create a replacement release identity')
    subprocess.run([sys.executable,str(ROOT/'scripts/build-ai-guide.py')],check=True)
    if not (setup.TOOLS/'sdk/build-tools/36.0.0/apksigner').is_file():setup.main()
    env=setup.environment()
    env['HOUSEHOLD_PRIVATE_AI_DEFAULTS']=str(private_defaults)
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
    notices.append('\nVosk Android 0.3.75 and the Vosk small Mandarin model 0.22 — Alpha Cephei, Apache License 2.0\n'
                   'Java Native Access 5.18.1 — Apache License 2.0 (dual licensed under Apache-2.0 or LGPL-2.1-or-later)\n'
                   + (ROOT/'licenses/Apache-2.0.txt').read_text())
    notices.append('\nOSBarcodeLib-Android / ionbarcode-android\n'+(ROOT/'licenses/OSBarcodeLib-Android-LICENSE.txt').read_text())
    noticePath=ROOT/'web/android/app/src/main/assets/third-party-notices.txt'
    noticePath.write_text('\n'.join(notices))
    subprocess.run(['./gradlew',*([] if options.online else ['--offline']),'--no-daemon','--no-build-cache','assembleRelease'],cwd=ROOT/'web/android',env=env,check=True)
    apk=ROOT/'web/android/app/build/outputs/apk/release/app-release.apk'
    subprocess.run([str(setup.TOOLS/'sdk/build-tools/36.0.0/apksigner'),'verify','--verbose','--print-certs',str(apk)],env=env,check=True)
    verify_native_libs(apk)
    subprocess.run([str(setup.TOOLS/'sdk/build-tools/36.0.0/zipalign'),'-c','-P','16','4',str(apk)],env=env,check=True)
    version=json.loads((ROOT/'web/package.json').read_text())['version']
    name=f'家中物品-安装包-Android-arm64-v8a-v{version}.apk'
    output=ROOT/'dist'/f'v{version}'/name;output.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(apk,output)
    digest=hashlib.file_digest(output.open('rb'),'sha256').hexdigest()
    output.with_suffix('.apk.sha256').write_text(digest+'  '+output.name+'\n')
    print('Signed APK: '+str(output)+'\nSHA-256: '+digest)

if __name__=='__main__':main()
