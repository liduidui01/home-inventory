#!/usr/bin/env python3
"""Read-only release audit: versions, original signing identity, payload and preservation."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile
ROOT=Path(__file__).resolve().parents[1]
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value
def digest(path):
 with path.open('rb') as source:return hashlib.file_digest(source,'sha256').hexdigest()
def main():
 checks=[]
 def check(value,label):
  assert value,label
  checks.append(label);print('PASS '+label,flush=True)
 builder=module('android_release_guard',ROOT/'scripts/build-android.py')
 with tempfile.TemporaryDirectory(prefix='household-release-key-') as d:
  builder.ROOT=Path(d)
  try:builder.main();raise AssertionError('Missing key accepted')
  except RuntimeError as error:check('refusing to create' in str(error),'missing original signing identity blocks release before generation')
  check(not list(Path(d).iterdir()),'missing-key guard creates no replacement key or tool files')
 check(json.loads((ROOT/'web/package.json').read_text())['version']=='1.8.1','web version is 1.8.1')
 payload=ROOT/'.release/windows/家中物品';manifest=json.loads((payload/'package-manifest.json').read_text())
 check(manifest['version']=='1.8.1' and manifest['platform']=='windows-x64','Windows manifest identifies v1.8.1 x64')
 check(not list((payload/'data').iterdir()),'Windows payload data directory is empty')
 check(all(digest(payload/name)==expected for name,expected in manifest['files'].items()),'all Windows payload files match manifest hashes')
 forbidden={'.git','.private','node_modules','test','data'}
 check(all(not(forbidden&set(Path(name).parts)) and Path(name).suffix not in {'.db','.sqlite','.p12','.keystore'} for name in manifest['files']),'Windows manifest excludes private data, keys, tests and caches')
 installer=ROOT/'.release/installer/payload';msi_manifest=json.loads((installer/'package-manifest.json').read_text())
 check(msi_manifest['version']=='1.8.1' and all(digest(installer/name)==expected for name,expected in msi_manifest['files'].items()),'MSI input manifest and every payload hash match v1.8.1')
 check(not(installer/'data').exists(),'MSI input contains no data directory')
 msi_acceptance=json.loads((ROOT/'.release/v181-final-installer-audit/summary.json').read_text())
 check(msi_acceptance['passed'] and msi_acceptance['lifecycle_check_count']==27 and msi_acceptance['protection']['production_baseline_unchanged'] and msi_acceptance['cleanup']['passed'],'isolated MSI lifecycle, upgrade and cleanup acceptance passed')
 accepted_msi=next(item for item in msi_acceptance['source_packages'] if item['filename']=='家中物品-安装包-Windows-x64-v1.8.1.msi')
 check(accepted_msi['sha256']==digest(ROOT/'dist'/accepted_msi['filename']) and all(item['exit_code']==0 for item in msi_acceptance['msi_operations']),'delivered MSI is the exact package accepted by every installer operation')
 skill=ROOT/'dist/家庭物品整理-AI技能包-v1.8.1.zip'
 with zipfile.ZipFile(skill) as package:
  check(set(package.namelist())=={'household-organizer/SKILL.md','household-organizer/references/fields.md','household-organizer/assets/example.json'},'AI skill archive contains exactly three public sources')
  for name in package.namelist():check(package.read(name)==(ROOT/'skills'/name).read_bytes(),'skill archive matches source '+name)
 setup=module('android_release_tools',ROOT/'scripts/setup-android.py');env=setup.environment();bin=setup.TOOLS/'sdk/build-tools/36.0.0';apk=ROOT/'dist/android-arm64v8.apk';old=ROOT/'dist/android-arm64v8-v1.7.0.apk'
 def certificate(path):
  run=subprocess.run([str(bin/'apksigner'),'verify','--verbose','--print-certs',str(path)],env=env,capture_output=True,text=True,check=True)
  match=re.search(r'Signer #1 certificate SHA-256 digest: ([0-9a-fA-F]+)',run.stdout)
  assert match,'Missing signer digest'
  return match.group(1).lower(),run.stdout
 cert,signature=certificate(apk);old_cert,_=certificate(old)
 check(cert==old_cert=='c711069c30bfefbd9c2ec7478005a2b308427f2442187f998dc289c816edefb8','APK signature verifies and matches the original v1.7.0 identity')
 badging=subprocess.check_output([str(bin/'aapt'),'dump','badging',str(apk)],env=env,text=True)
 check("name='app.homeinventory'" in badging and "versionCode='7'" in badging and "versionName='1.8.1'" in badging,'APK package and version 1.8.1/code7')
 check("sdkVersion:'26'" in badging and "targetSdkVersion:'36'" in badging and 'application-debuggable' not in badging,'APK minSdk26 targetSdk36 and non-debug')
 with zipfile.ZipFile(apk) as package:
  names=package.namelist();abis={name.split('/')[1] for name in names if name.startswith('lib/') and name.endswith('.so')}
  check(abis=={'arm64-v8a'},'release APK contains only arm64-v8a native libraries')
  check(not any(Path(name).suffix in {'.db','.sqlite','.p12','.keystore'} or '/androidTest/' in name for name in names),'APK excludes household databases, private keys and instrumented fixtures')
  check(package.read('assets/public/ai-household-skill.zip')==skill.read_bytes(),'Android embeds the delivered public AI skill')
  password=(ROOT/'.private/android-signing/password.txt').read_text().strip().encode()
  check(all(password not in package.read(name) for name in names if not name.endswith('/')),'APK content excludes original signing password')
 check((payload/'app/public/app/ai-household-skill.zip').read_bytes()==skill.read_bytes(),'Windows embeds the delivered public AI skill')
 android_runtime=json.loads((ROOT/'.release/v181-final-android-runtime-summary.json').read_text())
 native=android_runtime['native_functional'];core=android_runtime['cdp_core'];cleanup=android_runtime['cleanup']
 check(native['passed']==2 and native['failed']==0 and native['skipped']==0 and core['passed']==7 and core['failed']==0,'actual API26 native and guide core checks passed without native-method skips')
 check(android_runtime['conditional_profile_checks']['not_run']==2 and not android_runtime['conditional_profile_checks']['mock_bridge_injected'],'old WebView AI profile limitations remain explicitly documented')
 check(android_runtime['asset_verification']['official_apk_sha256']==digest(apk) and android_runtime['asset_verification']['official_nonempty_web_files_matched']==9,'delivered APK web assets match the verified runtime fixture')
 check(cleanup['avd_shutdown'] and cleanup['emulator_process_closed'] and cleanup['own_temporary_forwards_removed'] and cleanup['synthetic_certificate_preserved'] and cleanup['avd_disk_preserved'] and not cleanup['global_adb_stopped'],'owned Android runtime cleaned with data, certificate and global adb preserved')
 preserved=json.loads((ROOT/'.release/v181-before/preserved-files.json').read_text())
 aliases={'dist/android-arm64v8.apk','dist/android-arm64v8.apk.sha256','dist/SHA256SUMS-v1.8.0.txt'}
 for name,expected in preserved.items():
  source=ROOT/name
  if name in aliases:source=ROOT/'.release/v181-before/dist-v180'/Path(name).name
  check(source.is_file() and digest(source)==expected,'protected original bytes '+name)
 check(digest(ROOT/'dist/android-arm64v8-v1.8.0.apk')==preserved['dist/android-arm64v8.apk'],'v1.8.0 APK remains available with its original bytes')
 for historical in ['SHA256SUMS-v1.8.0.txt','SHA256SUMS-v1.7.0.txt']:
  lines=(ROOT/'dist'/historical).read_text().splitlines()
  check(all(digest(ROOT/'dist'/line.split('  ',1)[1])==line.split('  ',1)[0] for line in lines),'historical delivery checksums '+historical)
 for file in ['ai-connection-guide.html','ai-connection-guide.md']:
  expected=(ROOT/'web/public'/file).read_bytes()
  check((payload/'app/public/app'/file).read_bytes()==expected,'Windows embeds shared offline guide '+file)
  with zipfile.ZipFile(apk) as package:check(package.read('assets/public/'+file)==expected,'Android embeds shared offline guide '+file)
 check((ROOT/'web/public/ai-connection-guide.md').read_bytes()==(ROOT/'docs/AI-CONNECTION-GUIDE.md').read_bytes(),'guide Markdown matches its single source')
 check((ROOT/'dist/家中物品-AI连接配置指南-v1.8.1.html').read_bytes()==(ROOT/'web/public/ai-connection-guide.html').read_bytes(),'delivered HTML matches the embedded guide')
 check((ROOT/'dist/家中物品-AI连接配置指南-v1.8.1.md').read_bytes()==(ROOT/'docs/AI-CONNECTION-GUIDE.md').read_bytes(),'delivered Markdown matches the guide source')
 html=(ROOT/'web/public/ai-connection-guide.html').read_text()
 check('data:image' not in html and '<script src=' not in html and '<link ' not in html,'offline HTML has no external image/script/stylesheet dependency')
 check('Anthropic Messages' in html and 'GPTCH' in html and 'Antigravity' in html and 'Bearer' in html and 'env_key' in html,'offline guide covers documented protocols, key usage and relay examples')
 desktop_guide=json.loads((ROOT/'.release/v181-final-windows-guide.json').read_text())
 check(desktop_guide.get('passed') is True,'real Windows guide save/cancel acceptance passed')
 check(desktop_guide['reviewed_guide_sha256']['html']==digest(ROOT/'web/public/ai-connection-guide.html') and desktop_guide['reviewed_guide_sha256']['md']==digest(ROOT/'docs/AI-CONNECTION-GUIDE.md'),'delivered guide bytes match the real Windows save acceptance')
 sums=ROOT/'dist/SHA256SUMS-v1.8.1.txt';entries=[]
 for line in sums.read_text().splitlines():
  expected,name=line.split('  ',1);check(digest(ROOT/'dist'/name)==expected,'delivery checksum '+name);entries.append(name)
 check(len(entries)==8 and set(entries)=={'家中物品-安装包-Windows-x64-v1.8.1.msi','android-arm64v8.apk','家庭物品整理-AI技能包-v1.8.1.zip','使用说明-v1.8.1.txt','详细说明-v1.8.1.md','家中物品-AI连接配置指南-v1.8.1.html','家中物品-AI连接配置指南-v1.8.1.md','验收记录-v1.8.1.md'},'checksum manifest contains exactly the eight reviewed deliveries')
 result={'checks':len(checks),'passed':True,'version':'1.8.1','android_version_code':7,'android_abis':sorted(abis),'android_certificate_sha256':cert,'artifacts':{name:digest(ROOT/'dist'/name) for name in entries}}
 (ROOT/'.release/v181-final-release-audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
 (ROOT/'.release/v181-final-android-signature.log').write_text(signature)
 print(str(len(checks))+' release checks passed')
if __name__=='__main__':main()
