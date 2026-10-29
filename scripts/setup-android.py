#!/usr/bin/env python3
"""Install a project-local Android toolchain from official archives. No global changes."""
import concurrent.futures
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / '.release/android-tools'
JDK_URL = 'https://aka.ms/download-jdk/microsoft-jdk-21.0.13.0.2-linux-x64.tar.gz'
SDK_URL = 'https://dl.google.com/android/repository/commandlinetools-linux-15859902_latest.zip'
SDK_SHA = '4e4c464f145a7512b57d088ac6c278c03c9eea610886b35a5e0804e74eedf583'

def archive(url, name, expected=None):
    path = TOOLS / name
    if not path.exists():
        print('Downloading '+name, flush=True)
        temporary = path.with_suffix('.download')
        if name=='jdk21.tar.gz':
            request=urllib.request.Request(url,headers={'Range':'bytes=0-0'})
            with urllib.request.urlopen(request,timeout=60) as response:
                total=int(response.headers['Content-Range'].split('/')[-1])
            offset=temporary.stat().st_size if temporary.exists() else 0
            bounds=[(offset+(total-offset)*i//8,offset+(total-offset)*(i+1)//8-1) for i in range(8)]
            def segment(index):
                start,end=bounds[index];part=TOOLS/('jdk-part-'+str(index))
                if part.exists() and part.stat().st_size==end-start+1:return part
                request=urllib.request.Request(url,headers={'Range':f'bytes={start}-{end}'})
                with urllib.request.urlopen(request,timeout=60) as response,part.open('wb') as output:
                    if response.status!=206 or not response.headers.get('Content-Range','').startswith(f'bytes {start}-{end}/'):raise RuntimeError('Invalid download range')
                    shutil.copyfileobj(response,output)
                if part.stat().st_size!=end-start+1:raise RuntimeError('Incomplete JDK segment')
                return part
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: parts=list(pool.map(segment,range(8)))
            with temporary.open('ab') as output:
                for part in parts:
                    with part.open('rb') as source:shutil.copyfileobj(source,output)
                    part.unlink()
        else:
            with urllib.request.urlopen(url, timeout=60) as response, temporary.open('wb') as output:
                shutil.copyfileobj(response, output)
        temporary.replace(path)
    expected = expected or urllib.request.urlopen(url+'.sha256sum.txt', timeout=60).read().decode().split()[0]
    actual = hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()
    if actual != expected: raise RuntimeError('Archive checksum mismatch: '+name)
    return path

def environment():
    return dict(os.environ, JAVA_HOME=str(TOOLS/'jdk'), ANDROID_HOME=str(TOOLS/'sdk'),
                ANDROID_SDK_ROOT=str(TOOLS/'sdk'), GRADLE_USER_HOME=str(TOOLS/'gradle'),
                ANDROID_USER_HOME=str(TOOLS/'android-user'),
                PATH=str(TOOLS/'jdk/bin')+os.pathsep+str(TOOLS/'sdk/platform-tools')+os.pathsep+os.environ['PATH'])

def main():
    if (TOOLS/'jdk/bin/java').is_file() and (TOOLS/'sdk/platforms/android-36/android.jar').is_file() and (TOOLS/'sdk/build-tools/36.0.0/apksigner').is_file():
        print('Project-local Android toolchain already ready',flush=True);return
    TOOLS.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor() as executor:
        jdk = executor.submit(archive, JDK_URL, 'jdk21.tar.gz')
        sdk = executor.submit(archive, SDK_URL, 'android-cli.zip', SDK_SHA)
        jdk, sdk = jdk.result(), sdk.result()
    if not (TOOLS/'jdk/bin/java').exists():
        target=TOOLS/'jdk-unpack'; target.mkdir(exist_ok=True)
        with tarfile.open(jdk) as source: source.extractall(target, filter='data')
        next(target.iterdir()).rename(TOOLS/'jdk'); target.rmdir()
    if not (TOOLS/'sdk/cmdline-tools/latest/bin/sdkmanager').exists():
        target=TOOLS/'sdk/cmdline-tools'; target.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(sdk) as source:
            source.extractall(target)
            for entry in source.infolist():
                mode=(entry.external_attr>>16)&0o777
                if mode: (target/entry.filename).chmod(mode)
        (target/'cmdline-tools').rename(target/'latest')
    manager=str(TOOLS/'sdk/cmdline-tools/latest/bin/sdkmanager')
    env=environment()
    subprocess.run([manager,'--licenses'],input=b'y\n'*200,env=env,check=True)
    subprocess.run([manager,'platform-tools','platforms;android-36','build-tools;36.0.0'],env=env,check=True)
    print('Project-local JDK and Android SDK ready: '+str(TOOLS),flush=True)

if __name__=='__main__': main()
