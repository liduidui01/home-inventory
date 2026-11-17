#!/usr/bin/env python3
"""Audit v1.11.0's final local payloads, verification evidence and tagged source."""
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
DIST=ROOT/'dist/v1.11.0'

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--with-source',action='store_true');args=parser.parse_args();checks=[]
    def check(value,label):
        if not value:raise AssertionError(label)
        checks.append(label)
    def read(name):return (ROOT/'.release'/name).read_text(errors='replace')
    protected=json.loads(read('v111-protected.json'))
    check(all(sha(ROOT/name)==digest for name,digest in protected.items()),str(len(protected))+' original private/data/memo/historical files preserved')
    frozen=json.loads(read('v111-final-source-inputs.json'))
    check(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Final production inputs still match builds')
    payload=ROOT/'.release/windows/家中物品';manifest=json.loads((payload/'package-manifest.json').read_text())
    check(manifest['version']=='1.11.0','Windows application version')
    check(all(sha(payload/name)==digest for name,digest in manifest['files'].items()),'Windows file manifest binds payload')
    check(not list((payload/'data').iterdir()),'Windows distribution has empty household data directory')
    exact=json.loads(read('v111-final-windows-test-inputs.json'))
    check(exact==manifest['files'],'Windows runtime evidence uses final payload inputs')
    for name in ['v111-windows-package.log','v111-windows-native.log','v111-windows-desktop.log','v111-windows-cef.log','v111-windows-ai.log']:
        check('checks passed' in read(name),'Windows verification: '+name)
    check('manual profile is protected by DPAPI' in read('v111-windows-ai.log'),'Windows manual profile stays encrypted')
    for name,phrase in [('v111-v191_shared.log','37 v1.9.1 shared startup/profile checks passed'),('v111-v190_shared.log','27 shared assistant/real PHP/analysis checks passed'),('v111-api.log','39 checks passed'),('v111-backend_quality.log','28 backend quality checks passed'),('v111-store.log','21 state refresh checks passed'),('v111-browser.log','全部界面检查通过'),('v111-import-browser.log','全部订单导入界面检查通过'),('v111-browser-quality.log','12 项界面异常场景检查通过'),('v111-settings.log','63 settings checks passed')]:
        check(phrase in read(name),'Regression: '+name)
    for file,build,platform in [('v111-ui-result.json',ROOT/'public/app','desktop'),('v111-android-features-result.json',ROOT/'.release/android-web','android')]:
        report=json.loads(read(file));check(report['passed'] and len(report['checks'])>=33,'Startup/profile/UI flow: '+platform)
        check(all(sha(build/name)==digest for name,digest in report['asset_sha256'].items()),'Feature tests bind final assets: '+platform)
        reports=json.loads((ROOT/('.release/v111-'+platform+'-visual/reports.json')).read_text())
        check(len(reports)==51 and all(row['passed'] for row in reports),'51 responsive, detail and empty-state scenarios: '+platform)
        flows=json.loads(read(('v111-android-features' if platform=='android' else 'v111-ui')+'-flows-result.json'))
        check(flows['passed'] and len(flows['checks'])>=49,'49 real household/draft/recovery workflow checks: '+platform)
        check(all(sha(build/name)==digest for name,digest in flows['asset_sha256'].items()),'Workflow tests bind final assets: '+platform)
    spec=importlib.util.spec_from_file_location('setup',ROOT/'scripts/setup-android.py');setup=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup)
    tools=setup.TOOLS/'sdk/build-tools/36.0.0';env=setup.environment();apk=DIST/'android-arm64v8.apk'
    cert=subprocess.check_output([str(tools/'apksigner'),'verify','--print-certs',str(apk)],env=env,text=True)
    check('c711069c30bfefbd9c2ec7478005a2b308427f2442187f998dc289c816edefb8' in cert,'APK retains original signing certificate')
    info=subprocess.check_output([str(tools/'aapt'),'dump','badging',str(apk)],env=env,text=True)
    check("name='app.homeinventory'" in info and "versionCode='12'" in info and "versionName='1.11.0'" in info,'APK package identity and versions')
    check("sdkVersion:'26'" in info and "targetSdkVersion:'36'" in info and 'application-debuggable' not in info,'APK release mode and compatibility')
    with zipfile.ZipFile(apk) as archive:
        web=ROOT/'.release/android-web'
        check(all(archive.read('assets/public/'+p.relative_to(web).as_posix())==p.read_bytes() for p in web.rglob('*') if p.is_file()),'Exact Android web assets are shipped')
        check({n.split('/')[1] for n in archive.namelist() if n.startswith('lib/') and n.endswith('.so')}=={'arm64-v8a'},'APK arm64 ABI')
        check(not any(Path(n).suffix in ['.db','.sqlite','.p12','.keystore'] for n in archive.namelist()),'APK excludes private databases and signing files')
    tests=[ET.parse(p).getroot() for p in (ROOT/'web/android/app/build/test-results/testReleaseUnitTest').glob('TEST-*.xml')]
    check(sum(int(x.attrib['tests']) for x in tests)>=480 and all(int(x.attrib['errors'])==0 and int(x.attrib['failures'])==0 for x in tests),'480 Android native unit tests')
    issues=ET.parse(ROOT/'web/android/app/build/reports/lint-results-release.xml').getroot().findall('issue')
    check(not any(i.attrib.get('severity') in ['Error','Fatal'] for i in issues),'Android release lint: no errors')
    shell=json.loads(read('v111-android-shell-ui-result.json'))
    check(shell['status']=='passed' and len(shell['checks'])>=54 and shell['backend_backup_unchanged'] and shell['final_apk_binding']['apk_sha256']==sha(apk),'54 keyboard/back/safe-area checks bind final APK')
    mobile=json.loads(read('v111-mobile-navigation-result.json'));check(mobile['passed'] and mobile['household_unchanged'] and len(mobile['checks'])>=35,'Android navigation, paging, back, draft and busy controls')
    check(all(sha(ROOT/'.release/android-web'/name)==digest for name,digest in mobile['asset_sha256'].items()),'Android navigation binds final APK assets')
    check('34 direct action checks passed' in read('v111-actions.log'),'Direct PHP mutation receipts and undo')
    check('5 maximum-batch checks passed' in read('v111-bulk.log'),'10000-item atomic changes, retries, field preservation and undo')
    performance=json.loads(read('v111-performance-10000.json'));check(not performance['error'] and performance['items']==10000 and performance['metrics']['initial_cards']==60 and performance['metrics']['checklist_dom_rows']<=50,'10000-item real CEF interactions stay bounded')
    installer=json.loads((ROOT/'.release/v111-installer-audit/audit.json').read_text(encoding='utf-8-sig'))
    msi=DIST/'家中物品-安装包-Windows-x64-v1.11.0.msi'
    check(installer['installer_invoked'] and installer['production_unchanged'] and installer['proof']['passed'],'Isolated MSI lifecycle preserves real installation/data')
    check(any(row['source_sha256']==sha(msi) for row in installer['payloads']),'MSI lifecycle tested final installer')
    check('27 installer lifecycle checks passed' in read('v111-installer.log'),'27 installer lifecycle checks')
    for folder in (ROOT/'dist').glob('v*'):
        for sums in folder.glob('SHA256SUMS-*.txt'):
            if folder==DIST and not args.with_source:continue
            for line in sums.read_text().splitlines():
                if not line.strip():continue
                digest,name=line.split('  ',1);check(sha(folder/name)==digest,'Delivery checksum: '+folder.name+'/'+name)
    for tag,commit in [('v1.10.0','f741777ea994b964d5651d920fb4de01271c7c9e'),('v1.9.0','37634be1c4c61657bb8b950cb7089d25a405fd1b'),('v1.9.1','b6336433465dbd72826ee057ecaff81e3dda448c'),('v1.9.1+release.1','72b2c8757f579c070b94f755bf12e06e4544df43')]:
        check(subprocess.check_output(['git','rev-parse',tag+'^{}'],cwd=ROOT,text=True).strip()==commit,'Historical tag preserved: '+tag)
    if args.with_source:
        commit=subprocess.check_output(['git','rev-parse','v1.11.0^{}'],cwd=ROOT,text=True).strip()
        check(subprocess.check_output(['git','cat-file','-t','v1.11.0'],cwd=ROOT,text=True).strip()=='tag','v1.11.0 is annotated')
        check(commit==subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'Release tag points to final HEAD')
        raw=subprocess.check_output(['git','ls-tree','-rz','--full-tree',commit],cwd=ROOT)
        tree={r.split(b'\t',1)[1].decode():r.split(b'\t',1)[0].split()[2].decode() for r in raw.split(b'\0') if r}
        with zipfile.ZipFile(DIST/'家中物品-源码-v1.11.0.zip') as archive:
            check(archive.comment.decode()==commit and set(archive.namelist())==set(tree),'Source archive binds exact release tree and commit')
            check(all(hashlib.sha1(b'blob '+str(len(archive.read(name))).encode()+b'\0'+archive.read(name)).hexdigest()==oid for name,oid in tree.items()),'Every archived file equals its Git blob, including batch-file line endings')
            check(not any(n.startswith(('.private/','.release/','dist/')) or n=='备忘.log' or (n.startswith('data/') and n!='data/.gitkeep') for n in tree),'Source excludes private files and real household data')
    result={'passed':True,'with_source':args.with_source,'checks':checks,'android_lint_warnings':sum(i.attrib.get('severity')=='Warning' for i in issues)}
    (ROOT/'.release/v111-release-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(str(len(checks))+' final release checks passed'+(' including tagged source' if args.with_source else ' before source archive'))

if __name__=='__main__':main()
