#!/usr/bin/env python3
"""Build and verify a signed household APK using a project-local toolchain/key."""
import hashlib
import importlib.util
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('android_setup',ROOT/'scripts/setup-android.py')
setup=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup)

def main():
    if not (setup.TOOLS/'sdk/build-tools/36.0.0/apksigner').is_file():setup.main()
    env=setup.environment()
    signing=ROOT/'.private/android-signing';signing.mkdir(parents=True,exist_ok=True);signing.chmod(0o700)
    key=signing/'release.p12';password=signing/'password.txt'
    if key.exists() and not password.exists():raise RuntimeError('Signing password is missing; refusing to replace the existing key')
    if not key.exists():
        if not password.exists():password.write_text(secrets.token_urlsafe(40)+'\n')
        password.chmod(0o600)
        subprocess.run([str(setup.TOOLS/'jdk/bin/keytool'),'-genkeypair','-noprompt','-alias','household',
                        '-keystore',str(key),'-storetype','PKCS12','-storepass:file',str(password),
                        '-keyalg','RSA','-keysize','3072','-validity','36500',
                        '-dname','CN=Home Inventory, OU=Household, O=Home Inventory, C=CN'],env=env,check=True)
        key.chmod(0o600)
        (signing/'README.txt').write_text('Android release signing key. Keep both release.p12 and password.txt for future updates. Do not delete with build caches, commit, or share these files.\n')
    env.update(HOUSEHOLD_KEYSTORE_FILE=str(key),HOUSEHOLD_KEYSTORE_PASSWORD=password.read_text().strip(),HOUSEHOLD_KEY_ALIAS='household')
    subprocess.run([sys.executable,str(ROOT/'scripts/package-ai-skill.py')],env=env,check=True)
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
    subprocess.run(['./gradlew','--no-daemon','assembleRelease'],cwd=ROOT/'web/android',env=env,check=True)
    apk=ROOT/'web/android/app/build/outputs/apk/release/app-release.apk'
    subprocess.run([str(setup.TOOLS/'sdk/build-tools/36.0.0/apksigner'),'verify','--verbose','--print-certs',str(apk)],env=env,check=True)
    output=ROOT/'dist/android-arm64v8.apk';output.parent.mkdir(exist_ok=True);shutil.copy2(apk,output)
    digest=hashlib.file_digest(output.open('rb'),'sha256').hexdigest()
    output.with_suffix('.apk.sha256').write_text(digest+'  '+output.name+'\n')
    print('Signed APK: '+str(output)+'\nSHA-256: '+digest)

if __name__=='__main__':main()
