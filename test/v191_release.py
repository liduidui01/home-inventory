#!/usr/bin/env python3
"""Audit local v1.9.1 payloads, evidence, protected inputs and optional tagged source archive."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile

ROOT=Path(__file__).resolve().parents[1]
RELEASE_TAG='v1.9.1+release.1'

def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--with-source',action='store_true');args=parser.parse_args()
    checks=[]
    def check(value,label):
        if not value:raise AssertionError(label)
        checks.append(label)
    def read(name):return (ROOT/'.release'/name).read_text(errors='replace')
    payload=ROOT/'.release/windows/家中物品';manifest=json.loads((payload/'package-manifest.json').read_text())
    check(manifest['version']=='1.9.1','Windows payload version 1.9.1')
    check(all(sha(payload/name)==digest for name,digest in manifest['files'].items()),'Windows manifest binds every shipped program file')
    check(not list((payload/'data').iterdir()),'Windows payload contains no user data')
    check(not any(Path(n).suffix in ['.db','.sqlite','.p12','.keystore'] for n in manifest['files']),'Windows payload excludes databases and signing keys')
    frozen=json.loads(read('v191-final-source-inputs.json'))
    check(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Frozen production sources are unchanged since final builds')
    exact=json.loads(read('v191-final-windows-test-inputs.json'))
    check(all(sha(payload/name)==digest for name,digest in exact.items()),'Runtime desktop and CEF tests bind exact final payload inputs')
    for name in ['v191-windows-native.log','v191-windows-desktop.log','v191-windows-cef.log','v191-windows-ai.log','v191-windows-assistant.log']:
        check('checks passed' in read(name),'Native verification passed: '+name)
    check('manual profile is protected by DPAPI' in read('v191-windows-assistant.log'),'Manual profile is included in real Windows encrypted-store regression')
    check('37 v1.9.1 shared startup/profile checks passed' in read('v191-shared.log'),'Startup cadence cancellation retry and profile regressions passed')
    check('108 shared organizer checks passed' in read('v191-organizer.log'),'Existing organizer regression passed')
    check(read('v191-events.log').count('27 AI event/transport checks passed')==2,'Both source-aware transports passed regression')
    for name in ['v191-ui-result.json','v191-android-features-result.json']:
        report=json.loads(read(name));check(report['passed'] and len(report['checks'])>=33,'New feature browser acceptance passed: '+name)
    spec=importlib.util.spec_from_file_location('android_setup',ROOT/'scripts/setup-android.py');setup=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup)
    tools=setup.TOOLS/'sdk/build-tools/36.0.0';env=setup.environment();apk=ROOT/'dist/android-arm64v8.apk'
    cert=subprocess.check_output([str(tools/'apksigner'),'verify','--print-certs',str(apk)],env=env,text=True)
    check('Signer #1 certificate SHA-256 digest: c711069c30bfefbd9c2ec7478005a2b308427f2442187f998dc289c816edefb8' in cert,'APK verifies with original Android signing identity')
    badging=subprocess.check_output([str(tools/'aapt'),'dump','badging',str(apk)],env=env,text=True)
    check("name='app.homeinventory'" in badging and "versionCode='10'" in badging and "versionName='1.9.1'" in badging,'APK application and release version')
    check("sdkVersion:'26'" in badging and "targetSdkVersion:'36'" in badging and 'application-debuggable' not in badging,'APK SDK bounds and nondebug release mode')
    web=ROOT/'.release/android-web'
    with zipfile.ZipFile(apk) as archive:
        check(all(archive.read('assets/public/'+p.relative_to(web).as_posix())==p.read_bytes() for p in web.rglob('*') if p.is_file()),'APK contains exact tested Android web assets')
        check({n.split('/')[1] for n in archive.namelist() if n.startswith('lib/') and n.endswith('.so')}=={'arm64-v8a'},'APK intended arm64 ABI only')
        check(not any(Path(n).suffix in ['.db','.sqlite','.p12','.keystore'] for n in archive.namelist()),'APK excludes private databases and signing keys')
        for name in ['ai-connection-guide.html','ai-connection-guide.md','ai-household-skill.zip']:
            check(archive.read('assets/public/'+name)==(payload/'app/public/app'/name).read_bytes()==(ROOT/'web/public'/name).read_bytes(),'Shared guide/skill identity: '+name)
    reports=[ET.parse(p).getroot() for p in (ROOT/'web/android/app/build/test-results/testReleaseUnitTest').glob('TEST-*.xml')]
    check(sum(int(r.attrib['tests']) for r in reports)>=466 and all(int(r.attrib['failures'])==0 and int(r.attrib['errors'])==0 for r in reports),'Android native tests passed')
    issues=ET.parse(ROOT/'web/android/app/build/reports/lint-results-release.xml').getroot().findall('issue')
    check(not any(i.attrib.get('severity') in ['Error','Fatal'] for i in issues),'Android release lint has zero errors')
    shell=json.loads(read('v191-android-shell-ui-result.json'))
    check(shell['status']=='passed' and len(shell['checks'])>=54 and shell['backend_backup_unchanged'] and shell['final_apk_binding']['apk_sha256']==sha(apk),'Android keyboard/back/safe-area checks bind the final APK')
    msi=ROOT/'dist/家中物品-安装包-Windows-x64-v1.9.1.msi'
    install=json.loads((ROOT/'.release/v191-installer-audit/audit.json').read_text(encoding='utf-8-sig'))
    check(install['installer_invoked'] and install['production_unchanged'] and install['proof']['passed'],'Isolated MSI test ran while preserving real installed data and registration')
    check(any(p['source_sha256']==sha(msi) for p in install['payloads']),'Installer acceptance binds exact final MSI')
    protected=json.loads(read('v191-protected-inputs.json'));mutable={'dist/android-arm64v8.apk','dist/android-arm64v8.apk.sha256','dist/SHA256SUMS-v1.9.0.txt'}
    check(all(sha(ROOT/name)==digest for name,digest in protected.items() if name not in mutable),'Original private files memo household data and historical artifacts preserved')
    check(sha(ROOT/'dist/android-arm64v8-v1.9.0.apk')==protected['dist/android-arm64v8.apk'],'Previous APK preserved byte-for-byte under its versioned name')
    oldsum=(ROOT/'dist/SHA256SUMS-v1.9.0.txt').read_text().replace('  android-arm64v8-v1.9.0.apk\n','  android-arm64v8.apk\n')
    check(hashlib.sha256(oldsum.encode()).hexdigest()==protected['dist/SHA256SUMS-v1.9.0.txt'],'Previous checksum list changed only to name the archived APK')
    historical_aliases=[]
    for file in (ROOT/'dist').glob('SHA256SUMS-v*.txt'):
        if file.name=='SHA256SUMS-v1.9.1.txt' and not args.with_source:continue
        for line in file.read_text().splitlines():
            if not line.strip():continue
            digest,name=line.split('  ',1);target=ROOT/'dist'/name
            if sha(target)!=digest and name=='android-arm64v8.apk':
                version=file.stem.removeprefix('SHA256SUMS-');target=ROOT/'dist'/('android-arm64v8-'+version+'.apk')
                historical_aliases.append({'list':file.name,'original_name':name,'archived_target':target.name})
            check(sha(target)==digest,'Versioned delivery checksum valid: '+file.name+' / '+target.name)
    check(subprocess.check_output(['git','rev-parse','v1.9.0^{}'],cwd=ROOT,text=True).strip()=='37634be1c4c61657bb8b950cb7089d25a405fd1b','Existing v1.9.0 release tag is unchanged')
    check(subprocess.check_output(['git','rev-parse','v1.9.1^{}'],cwd=ROOT,text=True).strip()=='b6336433465dbd72826ee057ecaff81e3dda448c','Initial v1.9.1 code tag is preserved')
    if args.with_source:
        head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
        check(subprocess.check_output(['git','cat-file','-t',RELEASE_TAG],cwd=ROOT,text=True).strip()=='tag','Final archive revision is an annotated tag')
        check(subprocess.check_output(['git','rev-parse',RELEASE_TAG+'^{}'],cwd=ROOT,text=True).strip()==head,'Version tag points to final code/documentation commit')
        source=ROOT/'dist/家中物品-源码-v1.9.1.zip'
        # Use literal Unicode paths when comparing Git's tree to the archive.
        raw=subprocess.check_output(['git','ls-tree','-rz','--full-tree','HEAD'],cwd=ROOT)
        tree={row.split(b'\t',1)[1].decode():row.split(b'\t',1)[0].split()[2].decode() for row in raw.split(b'\0') if row}
        with zipfile.ZipFile(source) as archive:
            names={n for n in archive.namelist() if not n.endswith('/')}
            check(names==set(tree),'Source archive contains exactly the release commit tree')
            check(archive.comment.decode()==head,'Source archive records full release commit')
            check(all(hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==tree[name] for name in names for data in [archive.read(name)]),'Every archived source file matches its Git blob')
            check(not any(n.split('/')[0] in ['data','.private','.release','dist','备忘.log'] and n!='data/.gitkeep' for n in names) and archive.read('data/.gitkeep')==b'','Source archive excludes user data; only the original empty directory marker is allowed')
        check(not subprocess.check_output(['git','diff','HEAD','--name-only'],cwd=ROOT,text=True).strip(),'Tracked working tree matches tagged release')
    result={'passed':True,'checks':checks,'msi_sha256':sha(msi),'apk_sha256':sha(apk),'with_source':args.with_source,'historical_archive_aliases':historical_aliases}
    (ROOT/'.release/v191-release-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
