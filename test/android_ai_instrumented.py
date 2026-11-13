#!/usr/bin/env python3
"""Run Android framework/WebView tests only on an owned, disposable project AVD.

The internal fixture omits scanner native libraries for the software emulator;
it is not a release APK and does not add another supported product architecture.
"""
import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
import subprocess
import zipfile
import android_runtime as runtime

ROOT=Path(__file__).resolve().parents[1]


def validate_reused_fixture(work, web, tools, env):
    """Accept only the preserved synthetic signer and the final shipped web bytes."""
    assert web and web.resolve().is_relative_to(ROOT/'.release'), 'Reuse requires prepared .release web assets'
    app=work/'synthetic-app.apk';test=work/'synthetic-tests.apk';key=work/'synthetic-debug.p12'
    assert all(path.is_file() for path in (app,test,key)), 'Preserved fixture or certificate missing'
    cert=subprocess.run([str(tools/'jdk/bin/keytool'),'-exportcert','-alias','synthetic-only','-keystore',str(key),'-storepass','synthetic-only'],env=env,capture_output=True,check=True).stdout
    signer=hashlib.sha256(cert).hexdigest()
    build_tools=tools/'sdk/build-tools/36.0.0'
    evidence={'synthetic_certificate_sha256':signer,'apk_sha256':{},'missing_zero_byte_placeholders':[]}
    for apk,package in ((app,'app.homeinventory'),(test,'app.homeinventory.test')):
        verified=subprocess.run([str(build_tools/'apksigner'),'verify','--print-certs',str(apk)],env=env,capture_output=True,text=True,check=True).stdout
        digests=re.findall(r'Signer #\d+ certificate SHA-256 digest: ([0-9a-f]+)',verified)
        assert digests==[signer], 'Fixture signer differs from the preserved synthetic certificate'
        badging=subprocess.run([str(build_tools/'aapt'),'dump','badging',str(apk)],env=env,capture_output=True,text=True,check=True).stdout
        assert "package: name='"+package+"'" in badging, 'Unexpected fixture package'
        if apk==app:assert 'application-debuggable' in badging, 'Refusing a release application'
        evidence['apk_sha256'][package]=hashlib.sha256(apk.read_bytes()).hexdigest()
    def public_assets(path):
        with zipfile.ZipFile(path) as archive:
            return {name.removeprefix('assets/public/'):archive.read(name) for name in archive.namelist() if name.startswith('assets/public/') and not name.endswith('/')}
    official=ROOT/'dist/android-arm64v8.apk'
    shipped=public_assets(official);fixture=public_assets(app)
    prepared={str(path.relative_to(web.resolve())):path.read_bytes() for path in web.resolve().rglob('*') if path.is_file()}
    for name in set(shipped)|set(fixture)|set(prepared):
        if name in ('cordova.js','cordova_plugins.js') and shipped.get(name)==b'' and name not in fixture:
            assert name not in prepared or prepared[name]==b'', 'Unexpected Cordova placeholder content'
            evidence['missing_zero_byte_placeholders'].append(name)
            continue
        assert name in shipped and fixture.get(name)==shipped[name], 'Fixture web asset differs: '+name
        assert prepared.get(name)==shipped[name] or (name in ('cordova.js','cordova_plugins.js') and shipped[name]==b'' and name not in prepared), 'Prepared web asset differs: '+name
    evidence['official_apk_sha256']=hashlib.sha256(official.read_bytes()).hexdigest()
    evidence['web_asset_sha256']={name:hashlib.sha256(data).hexdigest() for name,data in fixture.items()}
    return evidence


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api',type=int,choices=[26,36],default=26)
    parser.add_argument('--stage',type=int,choices=[4,6,7,9],default=4)
    parser.add_argument('--fixture-version',choices=['v170','v180','v181'])
    parser.add_argument('--web-assets',type=Path,help='Use an isolated copy of these .release web assets')
    parser.add_argument('--preserve-data',action='store_true',help='Reuse the prior synthetic certificate and update packages in place')
    parser.add_argument('--reuse-fixture',action='store_true',help='Verify and reuse the preserved fixture without rebuilding or replacing the installed app')
    parser.add_argument('--keep-avd',action='store_true',help='Keep the verified AVD running for further focused checks')
    parser.add_argument('--methods',help='Comma-separated instrumentation methods to run')
    parser.add_argument('--adb-port',type=int,default=5037,help='Project-local adb server port')
    args=parser.parse_args();env=runtime.environment();tools=runtime.setup.TOOLS
    if not 1024<=args.adb_port<=65535:parser.error('adb port must be 1024..65535')
    env['ADB_SERVER_SOCKET']=f'tcp:{args.adb_port}'
    env['ANDROID_ADB_SERVER_PORT']=str(args.adb_port)
    version=args.fixture_version or ('v180' if args.stage>=7 else 'v170')
    work=ROOT/f'.release/{version}-stage{args.stage}-instrument-fixture';work.mkdir(exist_ok=True)
    name='HouseholdCheck'+str(args.api);serial='emulator-'+str(5582 if args.api==26 else 5580)
    marker=tools/'avd'/(name+'.owned')
    if args.reuse_fixture and not args.preserve_data:parser.error('--reuse-fixture requires --preserve-data')
    if args.preserve_data:
        assert marker.is_file() and marker.read_text().strip()=='Disposable synthetic household runtime checks','Refusing an unowned existing AVD'
    methods=args.methods.split(',') if args.methods else []
    if any(not re.fullmatch('[A-Za-z][A-Za-z0-9_]*',method) for method in methods):parser.error('invalid instrumentation method')
    for variable in ('HOUSEHOLD_KEYSTORE_FILE','HOUSEHOLD_KEYSTORE_PASSWORD','HOUSEHOLD_KEY_ALIAS'):
        env.pop(variable,None)
    key=work/'synthetic-debug.p12'
    if args.preserve_data and not args.reuse_fixture and not key.exists():
        previous=ROOT/f'.release/v180-stage{args.stage}-instrument-fixture/synthetic-debug.p12'
        if not previous.is_file():raise RuntimeError('Prior synthetic certificate missing; refusing a certificate change')
        shutil.copyfile(previous,key)
    if not key.exists() and not args.reuse_fixture:
        subprocess.run([str(tools/'jdk/bin/keytool'),'-genkeypair','-noprompt','-alias','synthetic-only','-keystore',str(key),'-storetype','PKCS12','-storepass','synthetic-only','-keypass','synthetic-only','-keyalg','RSA','-keysize','2048','-validity','2','-dname','CN=Household disposable AI test'],env=env,check=True)
    assets_override=''
    if args.web_assets and not args.reuse_fixture:
        web=args.web_assets.resolve()
        assert web.is_relative_to(ROOT/'.release') and (web/'index.html').is_file(),'Expected prepared .release web assets'
        assets=work/'assets'
        if assets.exists():shutil.rmtree(assets)
        shutil.copytree(ROOT/'web/android/app/src/main/assets',assets,ignore=shutil.ignore_patterns('public'))
        shutil.copytree(web,assets/'public')
        for filename in ('cordova.js','cordova_plugins.js'):
            original=ROOT/'web/android/app/src/main/assets/public'/filename
            if original.is_file() and not (assets/'public'/filename).exists():shutil.copyfile(original,assets/'public'/filename)
        assets_override="project.afterEvaluate { android.sourceSets.main.assets.setSrcDirs([new File('__ASSETS__'), new File(project.buildDir,'generated/householdAssets')]) }".replace('__ASSETS__',str(assets).replace("'","\\'"))
    script=work/'fixture.init.gradle'
    if not args.reuse_fixture:script.write_text("""gradle.beforeProject { project ->
 project.pluginManager.withPlugin('com.android.application') {
 def android=project.extensions.getByName('android')
 android.packaging.jniLibs.excludes.add('**/*.so')
 android.signingConfigs.debug.storeFile=new File('__KEY__')
 android.signingConfigs.debug.storeType='PKCS12'
 android.signingConfigs.debug.storePassword='synthetic-only'
 android.signingConfigs.debug.keyAlias='synthetic-only'
 android.signingConfigs.debug.keyPassword='synthetic-only'
 __ASSETS_OVERRIDE__
 }
}
""".replace('__KEY__',str(key).replace("'","\\'")).replace('__ASSETS_OVERRIDE__',assets_override))
    app=work/'synthetic-app.apk';test=work/'synthetic-tests.apk'
    reuse_validation=None
    if args.reuse_fixture:
        reuse_validation=validate_reused_fixture(work,args.web_assets,tools,env)
        (work/f'reuse-validation-api{args.api}.json').write_text(json.dumps(reuse_validation,indent=2)+'\n')
        print('Verified preserved synthetic fixture and final application web bytes; no rebuild.',flush=True)
    else:
        subprocess.run(['./gradlew','--offline','--no-daemon','-I',str(script),':app:assembleDebug',':app:assembleDebugAndroidTest'],cwd=ROOT/'web/android',env=env,check=True)
        shutil.copyfile(ROOT/'web/android/app/build/outputs/apk/debug/app-debug.apk',app)
        shutil.copyfile(ROOT/'web/android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk',test)
    subprocess.run(['python3',str(ROOT/'test/android_runtime.py'),'--api',str(args.api),'--boot-only'],env=env,check=True,timeout=1000)
    adb=str(tools/'sdk/platform-tools/adb')
    def command(*parts,timeout=120,check=True):
        return subprocess.run([adb,'-s',serial,*parts],env=env,capture_output=True,text=True,timeout=timeout,check=check)
    assert marker.is_file()
    assert name in command('emu','avd','name').stdout.splitlines(),'Refusing an unexpected emulator'
    assert command('shell','getprop','ro.build.version.sdk').stdout.strip()==str(args.api),'Unexpected Android API'
    assert command('shell','getprop','ro.hardware').stdout.strip() in ('ranchu','goldfish'),'Refusing a physical device'
    try:
        # These package names contain only the dedicated AVD's synthetic data.
        if not args.preserve_data:
            command('uninstall','app.homeinventory.test',check=False)
            command('uninstall','app.homeinventory',check=False)
        installs={}
        for package,apk in [('app.homeinventory',app),('app.homeinventory.test',test)]:
            digest=hashlib.sha256(apk.read_bytes()).hexdigest()
            paths=command('shell','pm','path',package,check=False).stdout.splitlines()
            installed=next((path.removeprefix('package:') for path in paths if path.startswith('package:')),None)
            actual=command('shell','sha256sum',installed,check=False).stdout.split() if installed else []
            identical=args.preserve_data and actual and actual[0]==digest
            if args.reuse_fixture and package=='app.homeinventory':
                assert identical, 'Installed app differs from verified preserved fixture; refusing replacement'
            if not identical:command('install','--no-streaming',*(['-r'] if args.preserve_data else []),str(apk),timeout=600)
            installs[package]={'sha256':digest,'previous_installed_sha256':actual[0] if actual else None,'updated':not bool(identical)}
        test_class={4:'HouseholdAiInstrumentedTest',6:'HouseholdAiActionsInstrumentedTest',7:'HouseholdAiMutationsInstrumentedTest',9:'HouseholdMobileInstrumentedTest'}[args.stage]
        selection=','.join('app.homeinventory.'+test_class+'#'+method for method in methods) if methods else 'app.homeinventory.'+test_class
        result=command('shell','am','instrument','-w','-r','-e','class',selection,'-e','household_owned_avd','stage'+str(args.stage),'app.homeinventory.test/androidx.test.runner.AndroidJUnitRunner',timeout=600)
        (work/f'result-api{args.api}.txt').write_text(result.stdout+'\n'+result.stderr)
        passed=result.returncode==0 and 'FAILURES!!!' not in result.stdout and 'INSTRUMENTATION_FAILED' not in result.stdout and 'OK (' in result.stdout
        skipped=len(re.findall(r'INSTRUMENTATION_STATUS_CODE:\s*-(?:3|4)\b',result.stdout))
        (work/f'summary-api{args.api}.json').write_text(json.dumps({'serial':serial,'avd':name,'owned_marker':str(marker),'adb_port':args.adb_port,'preserved_data':args.preserve_data,'reused_fixture':args.reuse_fixture,'reuse_validation':reuse_validation,'web_assets':str(args.web_assets) if args.web_assets else None,'methods':methods,'installs':installs,'exit_code':result.returncode,'passed':passed,'skipped':skipped},indent=2)+'\n')
        print('\n'.join(result.stdout.splitlines()[-20:]),flush=True)
        if not passed:
            raise RuntimeError('Android framework tests failed; see '+str(work))
    finally:
        if not args.keep_avd:command('emu','kill',timeout=20,check=False)


if __name__=='__main__':main()
