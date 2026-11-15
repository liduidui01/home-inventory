#!/usr/bin/env python3
"""Bind v1.9.0 delivery to tested sources, real package evidence and preserved originals."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import zipfile
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]

def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def main():
    checks=[]
    def check(value,label):
        assert value,label
        checks.append(label)
    frozen=json.loads((ROOT/'.release/v190-final-source-inputs.json').read_text())
    check(all((ROOT/name).is_file() and sha(ROOT/name)==digest for name,digest in frozen.items()),'production sources match final freeze')
    protected=json.loads((ROOT/'.release/v190-before/protected-workspace-files.json').read_text())
    check(all((ROOT/name).is_file() and sha(ROOT/name)==digest for name,digest in protected.items()),'personal data and signing files unchanged')
    check(sha(ROOT/'dist/android-arm64v8-v1.8.2.apk')==sha(ROOT/'.release/v190-before/android-arm64v8.apk'),'original v1.8.2 APK retained byte for byte')
    for name in ['SHA256SUMS-v1.7.0.txt','SHA256SUMS-v1.8.0.txt','SHA256SUMS-v1.8.1.txt','SHA256SUMS-v1.8.2.txt']:
        lines=(ROOT/'dist'/name).read_text().splitlines()
        check(all(sha(ROOT/'dist'/line.split('  ',1)[1])==line.split('  ',1)[0] for line in lines),'historical checksums '+name)
    payload=ROOT/'.release/windows/家中物品';manifest=json.loads((payload/'package-manifest.json').read_text())
    check(manifest['version']=='1.9.0','Windows payload version')
    check(all(sha(payload/name)==digest for name,digest in manifest['files'].items()),'every Windows payload file matches build manifest')
    check(not(payload/'data').exists() or not any((payload/'data').iterdir()),'Windows payload contains no household data')
    check((payload/'app/server/AiHousehold.php').read_bytes()==(ROOT/'server/AiHousehold.php').read_bytes(),'Windows carries actual household tool implementation')
    assets=lambda folder:{p.name:sha(p) for p in folder.iterdir() if p.is_file()}
    check(assets(payload/'app/public/app/assets')==assets(ROOT/'.release/v190-web/assets'),'Windows embeds exact browser-accepted JS/CSS')
    ui=json.loads((ROOT/'.release/v190-ui-result.json').read_text());check(ui['passed'] and len(ui['checks'])>=20,'complete browser feature flow and narrow layouts passed')
    installer=json.loads((ROOT/'.release/v190-installer-final-audit/audit.json').read_text())
    check(installer['proof']['passed'] and installer['checks']==27 and installer['production_unchanged'],'isolated MSI lifecycle and production protection passed')
    accepted=installer['payloads'][0]['source_sha256'];msi=ROOT/'dist/家中物品-安装包-Windows-x64-v1.9.0.msi'
    check(accepted==sha(msi),'delivered MSI is exact lifecycle-tested source')
    check('540 Windows AI native checks passed' in (ROOT/'.release/v190-windows-ai-all.log').read_text(),'Windows AI and DPAPI regression passed')
    check('60 actual Windows AI CEF checks passed' in (ROOT/'.release/v190-final-windows_ai_cef.py.log').read_text(),'actual CEF AI bridge passed')
    check('17 Windows portable checks passed' in (ROOT/'.release/v190-final-windows_package.py.log').read_text(),'bundled runtime passed')
    check('23 standalone desktop checks passed' in (ROOT/'.release/v190-final-windows_desktop.py.log').read_text(),'actual final desktop passed')
    exact_inputs=json.loads((ROOT/'.release/v190-final-windows-test-inputs.json').read_text())
    check(all(sha(payload/name)==digest for name,digest in exact_inputs.items()),'final runtime desktop and CEF tests bind exact rebuilt inputs')
    transaction=json.loads((ROOT/'.release/v190-windows-household.log').read_text())
    check(transaction['passed'] and transaction['checks']>=43,'final bundled Windows PHP passed household transaction regression')
    results=[ET.parse(p).getroot() for p in (ROOT/'web/android/app/build/test-results/testReleaseUnitTest').glob('TEST-*.xml')]
    check(sum(int(r.attrib['tests']) for r in results)>=466 and all(int(r.attrib['failures'])==0 and int(r.attrib['errors'])==0 for r in results),'Android native regression passed')
    issues=ET.parse(ROOT/'web/android/app/build/reports/lint-results-release.xml').getroot().findall('issue')
    check(not any(i.attrib.get('severity') in ['Error','Fatal'] for i in issues),'Android release lint has no errors')
    spec=importlib.util.spec_from_file_location('android_tools',ROOT/'scripts/setup-android.py');setup=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup)
    env=setup.environment();bin=setup.TOOLS/'sdk/build-tools/36.0.0';apk=ROOT/'dist/android-arm64v8.apk'
    def certificate(path):
        output=subprocess.check_output([str(bin/'apksigner'),'verify','--verbose','--print-certs',str(path)],env=env,text=True)
        return re.search(r'Signer #1 certificate SHA-256 digest: ([a-f0-9]+)',output).group(1)
    check(certificate(apk)==certificate(ROOT/'dist/android-arm64v8-v1.8.2.apk')=='c711069c30bfefbd9c2ec7478005a2b308427f2442187f998dc289c816edefb8','final APK verifies with original signing identity')
    badging=subprocess.check_output([str(bin/'aapt'),'dump','badging',str(apk)],env=env,text=True)
    check("name='app.homeinventory'" in badging and "versionCode='9'" in badging and "versionName='1.9.0'" in badging,'APK application and version')
    check("sdkVersion:'26'" in badging and "targetSdkVersion:'36'" in badging and 'application-debuggable' not in badging,'APK platform bounds and release mode')
    android_web=ROOT/'.release/android-web'
    with zipfile.ZipFile(apk) as archive:
        names=archive.namelist();abis={name.split('/')[1] for name in names if name.startswith('lib/') and name.endswith('.so')}
        check(abis=={'arm64-v8a'},'APK contains only intended arm64 ABI')
        check(all(archive.read('assets/public/'+p.relative_to(android_web).as_posix())==p.read_bytes() for p in android_web.rglob('*') if p.is_file()),'APK carries exact final Android web resources')
        check(not any(Path(name).suffix in ['.db','.sqlite','.p12','.keystore'] or '/androidTest/' in name for name in names),'APK excludes databases keys and instrumented fixtures')
        check(any(b'HouseholdAiHousehold' in archive.read(name) for name in names if name.endswith('.dex')),'APK DEX contains new household tools')
        for name in ['ai-connection-guide.html','ai-connection-guide.md','ai-household-skill.zip']:
            expected=(ROOT/'web/public'/name).read_bytes();check(archive.read('assets/public/'+name)==expected and (payload/'app/public/app'/name).read_bytes()==expected,'shared guide or skill identity '+name)
    shell=json.loads((ROOT/'.release/v190-android-shell-ui-result.json').read_text())
    check(shell['status']=='passed' and len(shell['checks'])>=54 and shell['backend_backup_unchanged'] and shell['final_apk_binding']['apk_sha256']==sha(apk),'Android shell acceptance binds exact final APK')
    live=json.loads((ROOT/'.release/v190-live-readonly-result.json').read_text())
    check(live['passed'] and live['connection_test'] and live['analysis_response_schema'] and live['production_write_calls']==0 and not live['duplicate_provider_retry'],'authorized real-service readonly analysis completed')
    checksums=ROOT/'dist/SHA256SUMS-v1.9.0.txt'
    if checksums.exists():
        check(all(sha(ROOT/'dist'/line.split('  ',1)[1])==line.split('  ',1)[0] for line in checksums.read_text().splitlines()),'all final delivery checksums')
    report={'passed':True,'checks':checks,'check_count':len(checks),'source_input_count':len(frozen),'protected_file_count':len(protected),'android_tests':sum(int(r.attrib['tests']) for r in results),'lint_warnings':sum(i.attrib.get('severity')=='Warning' for i in issues),'msi_sha256':sha(msi),'apk_sha256':sha(apk)}
    (ROOT/'.release/v190-release-result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='checks'},ensure_ascii=False))

if __name__=='__main__':main()
