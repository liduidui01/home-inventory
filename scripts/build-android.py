#!/usr/bin/env python3
"""Build and verify the standalone Android package using an existing local SDK."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'
ANDROID = WEB / 'android'
FAMILY = ROOT.parent / 'home-inventory'
APP_ID = 'app.shijian.memo'
LICENSES = {
    'Vue': 'vue/LICENSE',
    'Lucide': 'lucide-vue-next/LICENSE',
    'Capacitor': '@capacitor/core/LICENSE',
}


def default_input(relative):
    here = ROOT / relative
    return here if here.is_dir() else FAMILY / relative


def run(*args, cwd=ROOT, env=None, capture=False):
    return subprocess.run(args, cwd=cwd, env=env, check=True,
                          capture_output=capture, text=True).stdout


def build_environment(toolchain):
    sdk = toolchain / 'sdk'
    java = toolchain / 'jdk'
    if not (sdk / 'build-tools/36.0.0/apksigner').is_file() or not (java / 'bin/java').is_file():
        raise FileNotFoundError('需要本机 SDK 36、build-tools 36.0.0 和 JDK 21。')
    return dict(os.environ, ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk),
                JAVA_HOME=str(java), GRADLE_USER_HOME=str(toolchain / 'gradle'),
                ANDROID_USER_HOME=str(ROOT / '.release/android-user'),
                PATH=os.pathsep.join((str(java / 'bin'), str(sdk / 'platform-tools'), os.environ['PATH'])))


def add_notices():
    notices = ['时笺 · 第三方组件许可']
    for name, module_license in LICENSES.items():
        notices.append(name + '\n' + (WEB / 'node_modules' / module_license).read_text())
    packages = json.loads((WEB / 'package-lock.json').read_text())['packages']
    for path in sorted(packages):
        name = path.removeprefix('node_modules/')
        if name.startswith(('@tiptap/', '@floating-ui/', 'prosemirror-')) or name in (
                'orderedmap', 'rope-sequence', 'w3c-keyname', 'linkifyjs', 'core-js'):
            license_name = 'LICENSE.md' if (WEB / path / 'LICENSE.md').exists() else 'LICENSE'
            notices.append(name + '\n' + (WEB / path / license_name).read_text())
    notices.append('AndroidX · Apache License 2.0\n' + (ROOT / 'licenses/Apache-2.0.txt').read_text())
    (ANDROID / 'app/src/main/assets/third-party-notices.txt').write_text('\n\n'.join(notices))


def verify(apk, tools, version, java_home):
    run(str(tools / 'apksigner'), 'verify', '--verbose', '--print-certs', str(apk),
        env=dict(os.environ, PATH=str(Path(java_home) / 'bin') + os.pathsep + os.environ['PATH']))
    run(str(tools / 'zipalign'), '-c', '-P', '16', '4', str(apk))
    info = run(str(tools / 'aapt'), 'dump', 'badging', str(apk), capture=True)
    gradle_config = (ANDROID / 'app/build.gradle').read_text()
    version_code = re.search(r'\bversionCode (\d+)', gradle_config)
    if not version_code:
        raise RuntimeError('Android 构建配置缺少版本号。')
    expected = "package: name='" + APP_ID + "' versionCode='" + version_code[1] + "' versionName='" + version + "'"
    if not info.startswith(expected) or "sdkVersion:'26'" not in info:
        raise RuntimeError('APK 的应用标识、版本或最低系统版本不一致。')
    for permission in re.findall(r"^uses-permission[^:]*: name='([^']+)'", info, re.MULTILINE):
        if permission != APP_ID + '.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION':
            raise RuntimeError('APK 包含意外权限：' + permission)
    web_assets = ROOT / '.release/android-web'
    expected_assets = {path.relative_to(web_assets).as_posix(): path
                       for path in web_assets.rglob('*') if path.is_file()}
    with zipfile.ZipFile(apk) as package:
        prefix = 'assets/public/'
        assets = {name[len(prefix):] for name in package.namelist() if name.startswith(prefix) and not name.endswith('/')}
        empty_cordova_stubs = {
            name for name in ('cordova.js', 'cordova_plugins.js')
            if name in assets and package.getinfo(prefix + name).file_size == 0
        }
        if assets - empty_cordova_stubs != expected_assets.keys():
            raise RuntimeError('APK 的网页资源和本次编译产物不一致。')
        for name, path in expected_assets.items():
            if package.read(prefix + name) != path.read_bytes():
                raise RuntimeError('APK 网页资源内容不一致：' + name)
        plugins = json.loads(package.read('assets/capacitor.plugins.json'))
        if plugins or any(name.startswith(('lib/', 'res/raw/')) for name in package.namelist()):
            raise RuntimeError('APK 包含意外的插件、原生库或原始资源。')
        if 'assets/third-party-notices.txt' not in package.namelist():
            raise RuntimeError('APK 缺少第三方许可。')
    print(f'包标识与 {len(expected_assets)} 个网页资源已核对。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolchain', type=Path, default=default_input('.release/android-tools'))
    parser.add_argument('--signing-dir', type=Path, default=default_input('.private/android-signing'))
    parser.add_argument('--debug', action='store_true', help='Build an APK for isolated WebView debugging')
    parser.add_argument('--lint', action='store_true', help='Also run the Android lint task')
    args = parser.parse_args()
    toolchain = args.toolchain.resolve()
    env = build_environment(toolchain)
    variant = 'Debug' if args.debug else 'Release'
    if not args.debug:
        key = args.signing_dir.resolve() / 'release.p12'
        password = (args.signing_dir / 'password.txt').read_text().strip()
        if not key.is_file() or not password:
            raise FileNotFoundError('找不到本机正式签名输入。')
        env.update(SHIJIAN_KEYSTORE_FILE=str(key), SHIJIAN_KEYSTORE_PASSWORD=password)

    run('npm', 'run', 'build', cwd=WEB)
    run('npx', '--no-install', 'cap', 'sync', 'android', cwd=WEB, env=env)
    add_notices()
    tasks = [':app:assemble' + variant]
    if args.lint:
        tasks.append(':app:lint' + variant)
    run('./gradlew', '--offline', '--no-daemon', *tasks, cwd=ANDROID, env=env)
    apk = ANDROID / 'app/build/outputs/apk' / variant.lower() / ('app-' + variant.lower() + '.apk')
    version = json.loads((WEB / 'package.json').read_text())['version']
    verify(apk, toolchain / 'sdk/build-tools/36.0.0', version, env['JAVA_HOME'])
    if args.debug:
        print(apk)
        return
    output = ROOT / 'dist' / ('v' + version) / ('时笺-Android-v' + version + '.apk')
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(apk, output)
    print(output)


if __name__ == '__main__':
    main()
