#!/usr/bin/env python3
"""Run Android framework/WebView tests only on an owned, disposable project AVD.

The internal fixture omits scanner native libraries for the software emulator;
it is not a release APK and does not add another supported product architecture.
"""
import argparse
import shutil
from pathlib import Path
import subprocess
import android_runtime as runtime

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api',type=int,choices=[26,36],default=26)
    parser.add_argument('--stage',type=int,choices=[4,6,7,9],default=4)
    args=parser.parse_args();env=runtime.environment();tools=runtime.setup.TOOLS
    version='v180' if args.stage>=7 else 'v170'
    work=ROOT/f'.release/{version}-stage{args.stage}-instrument-fixture';work.mkdir(exist_ok=True)
    for variable in ('HOUSEHOLD_KEYSTORE_FILE','HOUSEHOLD_KEYSTORE_PASSWORD','HOUSEHOLD_KEY_ALIAS'):
        env.pop(variable,None)
    key=work/'synthetic-debug.p12'
    if not key.exists():
        subprocess.run([str(tools/'jdk/bin/keytool'),'-genkeypair','-noprompt','-alias','synthetic-only','-keystore',str(key),'-storetype','PKCS12','-storepass','synthetic-only','-keypass','synthetic-only','-keyalg','RSA','-keysize','2048','-validity','2','-dname','CN=Household disposable AI test'],env=env,check=True)
    script=work/'fixture.init.gradle'
    script.write_text("""gradle.beforeProject { project ->
 project.pluginManager.withPlugin('com.android.application') {
 def android=project.extensions.getByName('android')
 android.packaging.jniLibs.excludes.add('**/*.so')
 android.signingConfigs.debug.storeFile=new File('__KEY__')
 android.signingConfigs.debug.storeType='PKCS12'
 android.signingConfigs.debug.storePassword='synthetic-only'
 android.signingConfigs.debug.keyAlias='synthetic-only'
 android.signingConfigs.debug.keyPassword='synthetic-only'
 }
}
""".replace('__KEY__',str(key).replace("'","\\'")))
    subprocess.run(['./gradlew','--offline','--no-daemon','-I',str(script),':app:assembleDebug',':app:assembleDebugAndroidTest'],cwd=ROOT/'web/android',env=env,check=True)
    app=work/'synthetic-app.apk';test=work/'synthetic-tests.apk'
    shutil.copyfile(ROOT/'web/android/app/build/outputs/apk/debug/app-debug.apk',app)
    shutil.copyfile(ROOT/'web/android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk',test)
    subprocess.run(['python3',str(ROOT/'test/android_runtime.py'),'--api',str(args.api),'--boot-only'],env=env,check=True,timeout=1000)
    name='HouseholdCheck'+str(args.api);serial='emulator-'+str(5582 if args.api==26 else 5580)
    adb=str(tools/'sdk/platform-tools/adb')
    def command(*parts,timeout=120,check=True):
        return subprocess.run([adb,'-s',serial,*parts],env=env,capture_output=True,text=True,timeout=timeout,check=check)
    assert (tools/'avd'/(name+'.owned')).is_file()
    assert name in command('emu','avd','name').stdout.splitlines(),'Refusing an unexpected emulator'
    try:
        # These package names contain only the dedicated AVD's synthetic data.
        command('uninstall','app.homeinventory.test',check=False)
        command('uninstall','app.homeinventory',check=False)
        command('install','--no-streaming',str(app),timeout=600)
        command('install','--no-streaming',str(test),timeout=600)
        test_class={4:'HouseholdAiInstrumentedTest',6:'HouseholdAiActionsInstrumentedTest',7:'HouseholdAiMutationsInstrumentedTest',9:'HouseholdMobileInstrumentedTest'}[args.stage]
        result=command('shell','am','instrument','-w','-r','-e','class','app.homeinventory.'+test_class,'-e','household_owned_avd','stage'+str(args.stage),'app.homeinventory.test/androidx.test.runner.AndroidJUnitRunner',timeout=600)
        (work/f'result-api{args.api}.txt').write_text(result.stdout+'\n'+result.stderr)
        print(result.stdout,flush=True)
        if 'FAILURES!!!' in result.stdout or 'INSTRUMENTATION_FAILED' in result.stdout or 'OK (' not in result.stdout:
            raise RuntimeError('Android framework tests failed; see '+str(work))
    finally:
        command('emu','kill',timeout=20,check=False)


if __name__=='__main__':main()
