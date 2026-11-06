#!/usr/bin/env python3
"""Boot a dedicated, project-local Android AVD; never target a physical device."""
import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import time

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('android_setup',ROOT/'scripts/setup-android.py')
setup=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup)

def environment():
    env=setup.environment()
    env['ANDROID_AVD_HOME']=str(setup.TOOLS/'avd')
    env['ANDROID_EMULATOR_HOME']=str(setup.TOOLS/'android-user')
    libs=setup.TOOLS/'emulator-libs/usr/lib/x86_64-linux-gnu'
    env['LD_LIBRARY_PATH']=str(libs)+':'+str(libs/'pulseaudio')+(':'+env['LD_LIBRARY_PATH'] if env.get('LD_LIBRARY_PATH') else '')
    return env

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--api',type=int,choices=[26,36],default=36);p.add_argument('--apk',type=Path);p.add_argument('--boot-only',action='store_true');p.add_argument('--reset-test-app',action='store_true');args=p.parse_args()
    env=environment();name='HouseholdCheck'+str(args.api);port=5580 if args.api==36 else 5582
    serial='emulator-'+str(port);adb=str(setup.TOOLS/'sdk/platform-tools/adb')
    def command(*parts,timeout=30,check=True):return subprocess.run([adb,'-s',serial,*parts],env=env,capture_output=True,text=True,timeout=timeout,check=check)
    subprocess.run([adb,'start-server'],env=env,check=True,stdout=subprocess.DEVNULL)
    present=command('emu','avd','name',check=False)
    if present.returncode==0:
        if name not in present.stdout.splitlines():raise RuntimeError('Port is owned by another AVD; refusing to touch it')
        child=None
    else:
        avds=setup.TOOLS/'avd';avds.mkdir(exist_ok=True)
        avd=avds/(name+'.avd');marker=avds/(name+'.owned')
        if avd.exists() and not marker.exists():raise RuntimeError('Refusing an unowned AVD directory')
        if not avd.exists():
            subprocess.run([str(setup.TOOLS/'sdk/cmdline-tools/latest/bin/avdmanager'),'create','avd','--name',name,'--path',str(avd),'--package',f'system-images;android-{args.api};google_apis;x86_64','--device','pixel_5'],input=b'no\n',env=env,check=True)
            marker.write_text('Disposable synthetic household runtime checks\n')
        log=(ROOT/f'.release/android-api{args.api}-emulator.log').open('ab')
        child=subprocess.Popen([str(setup.TOOLS/'sdk/emulator/emulator'),'-avd',name,'-port',str(port),'-no-window','-no-audio','-no-snapshot','-no-boot-anim','-gpu','swiftshader','-accel','off','-cores','1','-memory','2048','-skin','720x1280','-camera-back','emulated','-camera-front','none'],env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
        log.close();(ROOT/f'.release/android-api{args.api}.pid').write_text(str(child.pid))
    ready=False
    try:
        for attempt in range(180):
            if child and child.poll() is not None:raise RuntimeError('Emulator exited with '+str(child.returncode)+'; see its project-local log')
            boot=command('shell','getprop','sys.boot_completed',timeout=15,check=False)
            if boot.returncode==0 and boot.stdout.strip()=='1':break
            if attempt%6==0:print(f'Waiting for {name} software boot ({attempt*5}s)',flush=True)
            time.sleep(5)
        else:raise RuntimeError('Software emulator boot exceeded 15 minutes')
        if not args.boot_only:
            command('shell','wm','density','320',check=False)
            command('shell','input','keyevent','82',check=False)
        ready=True
        print('READY '+serial+' '+name,flush=True)
        if args.apk:
            if not args.apk.is_file():raise RuntimeError('APK does not exist')
            if args.reset_test_app:
                command('uninstall','app.homeinventory.test',timeout=120,check=False)
                command('uninstall','app.homeinventory',timeout=120,check=False)
            command('install','--no-streaming','-r',str(args.apk.resolve()),timeout=600)
            command('shell','am','start','-n','app.homeinventory/.MainActivity')
            time.sleep(15)
            screenshot=ROOT/f'.release/android-api{args.api}-startup.png'
            with screenshot.open('wb') as f:subprocess.run([adb,'-s',serial,'exec-out','screencap','-p'],env=env,stdout=f,check=True,timeout=30)
            print('Startup capture: '+str(screenshot),flush=True)
    finally:
        if not args.boot_only or not ready:
            # Explicitly address our verified AVD, never `adb -d` or a user device.
            command('emu','kill',timeout=15,check=False)
            if child:
                try:child.wait(timeout=20)
                except subprocess.TimeoutExpired:child.terminate()

if __name__=='__main__':main()
