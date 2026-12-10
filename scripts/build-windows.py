#!/usr/bin/env python3
"""Build the standalone x64 portable app using supplied offline runtime archives.

Run on Windows or WSL. No downloads, dependency installation, or system changes.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

from speech_assets import MODEL, prepare_speech_model

ROOT = Path(__file__).resolve().parents[1]
VERSION = json.loads((ROOT/'web/package.json').read_text(encoding='utf-8'))['version']
CEFSHARP_VERSION = '151.3.240'
CEF_VERSION = '151.3.24'
NAME = '家中物品'
RUNTIME_FILES = (
    'php.exe', 'php8.dll', 'libsqlite3.dll',
    'ext/php_pdo_sqlite.dll', 'ext/php_zip.dll',
    'ext/php_intl.dll', 'ext/php_mbstring.dll',
    'icudt77.dll', 'icuin77.dll', 'icuio77.dll', 'icuuc77.dll',
    'license.txt', 'readme-redist-bins.txt',
)
VC_FILES = ('vcruntime140.dll', 'vcruntime140_1.dll')
DESKTOP_VC_FILES = (
    'msvcp140.dll', 'msvcp140_1.dll', 'msvcp140_2.dll',
    'msvcp140_atomic_wait.dll', 'msvcp140_codecvt_ids.dll',
    'vcruntime140.dll', 'vcruntime140_1.dll', 'vcruntime140_threads.dll', 'concrt140.dll',
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def windows_path(path):
    if os.name == 'nt':
        return str(path.resolve())
    return subprocess.check_output(['wslpath', '-w', str(path.resolve())], text=True).strip()


def ps_quote(value):
    return "'" + value.replace("'", "''") + "'"


def compile_launcher(output, private_ai_defaults=None):
    source = ROOT / 'desktop/windows/Launcher.cs'
    if os.name == 'nt':
        compiler = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    else:
        compiler = Path('/mnt/c/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe')
    if not compiler.is_file():
        raise RuntimeError('需要 Windows 自带的 Framework64 C# 编译器；请在 Windows 或 WSL 中构建')
    arguments = [
        '/nologo', '/target:winexe', '/platform:x64', '/optimize+', '/codepage:65001',
        '/win32manifest:' + windows_path(ROOT/'desktop/windows/app.manifest'),
        '/win32icon:' + windows_path(ROOT/'desktop/windows/app.ico'),
        '/resource:' + windows_path(ROOT/'desktop/windows/app.ico') + ',HomeInventory.AppIcon',
        '/reference:System.Windows.Forms.dll', '/reference:System.Drawing.dll',
        '/reference:System.Web.Extensions.dll', '/reference:System.Security.dll', '/reference:System.Net.Http.dll',
        *['/reference:' + windows_path(output.parent/name)
          for name in ('CefSharp.dll', 'CefSharp.Core.dll', 'CefSharp.WinForms.dll')],
        '/out:' + windows_path(output), windows_path(source),
        windows_path(ROOT/'desktop/windows/DesktopWindow.cs'),
        windows_path(ROOT/'desktop/windows/StartupWindow.cs'),
        windows_path(ROOT/'desktop/windows/SpeechBridge.cs'),
        windows_path(ROOT/'desktop/windows/SyncCommon.cs'),
        windows_path(ROOT/'desktop/windows/SyncBridge.cs'),
        *[windows_path(ROOT/'desktop/windows'/name) for name in ('AiCommon.cs','AiStore.cs','AiHttp.cs','AiBridge.cs')],
    ]
    if private_ai_defaults is not None:
        arguments.insert(0, '/resource:'+windows_path(private_ai_defaults)+',HomeInventory.PrivateAiDefaults')
    if os.name == 'nt':
        subprocess.run([str(compiler), *arguments], check=True)
    else:
        powershell = '/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'
        command = '& ' + ps_quote(windows_path(compiler)) + ' ' + ' '.join(map(ps_quote, arguments))
        command += '; exit $LASTEXITCODE'
        subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-Command', command], check=True)


def compile_console(output, sources, dependencies=()):
    compiler = Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe' if os.name == 'nt' else Path('/mnt/c/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe')
    arguments = ['/nologo', '/target:exe', '/platform:x64', '/optimize+', '/codepage:65001',
                 '/reference:System.Web.Extensions.dll', '/reference:System.Security.dll',
                 '/out:'+windows_path(output),
                 *['/reference:'+windows_path(dep) for dep in dependencies],
                 *[windows_path(ROOT/'desktop/windows'/source) for source in sources]]
    if os.name == 'nt':
        subprocess.run([str(compiler), *arguments], check=True)
    else:
        command = '& '+ps_quote(windows_path(compiler))+' '+' '.join(map(ps_quote, arguments))+'; exit $LASTEXITCODE'
        subprocess.run(['/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command], check=True)


def extract_selected(archive, names, destination):
    with zipfile.ZipFile(archive) as source:
        for name in names:
            # Fixed allowlist: never unpack arbitrary paths from a supplied archive.
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read(name))


def check_x64(path):
    binary = path.read_bytes()
    pe = struct.unpack_from('<I', binary, 0x3c)[0]
    if binary[pe:pe+4] != b'PE\0\0' or struct.unpack_from('<H', binary, pe+4)[0] != 0x8664:
        raise RuntimeError('运行时必须为 Windows x64：' + str(path))


SPEECH_PACKAGES = {
    'vosk.0.3.38.nupkg': ('d01f96e306f3b6abd68bd0eef6d8aacb15c870b7873a74074c775b13dd50397f', [
        'lib/netstandard2.0/Vosk.dll', 'build/lib/win-x64/libvosk.dll', 'build/lib/win-x64/libstdc++-6.dll',
        'build/lib/win-x64/libwinpthread-1.dll', 'build/lib/win-x64/libgcc_s_seh-1.dll']),
    'naudio.core.2.2.1.nupkg': ('794645dbfd30e4880663d52d9d9224d55c301fa54228ff623c95d572c7887347', [
        'lib/netstandard2.0/NAudio.Core.dll']),
    'naudio.wasapi.2.2.1.nupkg': ('c8396b8dbab86a2619edfd9158beaf18c21cb86677099b5594950fd8651b9d1a', [
        'lib/netstandard2.0/NAudio.Wasapi.dll']),
}

def copy_speech_runtime(cache, stage):
    speech = stage/'speech'
    speech.mkdir()
    for name, (digest, entries) in SPEECH_PACKAGES.items():
        package = cache/name
        if not package.is_file() or sha256(package) != digest:
            raise RuntimeError('缺少或无法核对固定版本的 Windows 听写依赖：'+name)
        with zipfile.ZipFile(package) as source:
            for entry in entries:
                target = speech/Path(entry).name
                target.write_bytes(source.read(entry))
                if '/win-x64/' in entry:
                    check_x64(target)
    prefix = MODEL.removesuffix('.zip')+'/'
    with zipfile.ZipFile(prepare_speech_model()) as source:
        for entry in source.infolist():
            relative = Path(entry.filename.removeprefix(prefix))
            if not entry.filename.startswith(prefix) or relative.is_absolute() or '..' in relative.parts:
                raise RuntimeError('听写模型资源路径无效')
            if not entry.is_dir():
                output = speech/'model'/relative
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(source.read(entry))
    licenses = stage/'licenses'
    shutil.copyfile(ROOT/'licenses/Apache-2.0.txt', licenses/'Vosk-Apache-2.0.txt')
    for name in ('NAudio-LICENSE.txt','GCC-GPL-3.txt','GCC-Runtime-Exception.txt','Winpthreads-LICENSE.txt'):
        shutil.copyfile(ROOT/'licenses'/name, licenses/name)
    windows = Path(os.environ['ProgramFiles(x86)']) if os.name == 'nt' else Path('/mnt/c/Program Files (x86)')
    facade = windows/'Reference Assemblies/Microsoft/Framework/.NETFramework/v4.8/Facades/netstandard.dll'
    compile_console(speech/'HomeInventory.Speech.exe', ['SpeechHost.cs','SyncCommon.cs'],
                    [facade,speech/'Vosk.dll',speech/'NAudio.Core.dll',speech/'NAudio.Wasapi.dll'])
    check_x64(speech/'HomeInventory.Speech.exe')


def copy_desktop_runtime(nuget, stage):
    common = nuget/'cefsharp.common'/CEFSHARP_VERSION
    forms = nuget/'cefsharp.winforms'/CEFSHARP_VERSION
    cef = nuget/'chromiumembeddedframework.runtime.win-x64'/CEF_VERSION
    for name in ('CefSharp.dll', 'CefSharp.Core.dll'):
        shutil.copyfile(common/'lib/net462'/name, stage/name)
    shutil.copyfile(forms/'lib/net462/CefSharp.WinForms.dll', stage/'CefSharp.WinForms.dll')
    for name in ('CefSharp.Core.Runtime.dll', 'CefSharp.BrowserSubprocess.exe', 'CefSharp.BrowserSubprocess.Core.dll'):
        shutil.copyfile(common/'CefSharp/x64'/name, stage/name)
    native = cef/'runtimes/win-x64/native'
    for source in sorted(native.iterdir()):
        if source.is_file():
            shutil.copyfile(source, stage/source.name)
    locales = stage/'locales'
    locales.mkdir()
    for locale in ('zh-CN', 'en-US'):
        for suffix in ('', '_FEMININE', '_MASCULINE', '_NEUTER'):
            filename = locale + suffix + '.pak'
            shutil.copyfile(cef/'CEF/win-x64/locales'/filename, locales/filename)
    shutil.copyfile(common/'LICENSE', stage/'licenses/CefSharp-LICENSE.txt')
    shutil.copyfile(cef/'LICENSE.txt', stage/'licenses/CEF-LICENSE.txt')
    for name in ('CefSharp.Core.Runtime.dll', 'libcef.dll', 'CefSharp.BrowserSubprocess.exe'):
        check_x64(stage/name)


def main():
    subprocess.run([sys.executable, str(ROOT/'scripts/build-ai-guide.py')], check=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--php-zip', type=Path, required=True)
    parser.add_argument('--vc-zip', type=Path, required=True)
    parser.add_argument('--nuget-root', type=Path, default=Path.home()/'.nuget/packages',
                        help='Offline NuGet cache containing pinned CefSharp and CEF packages')
    parser.add_argument('--speech-cache', type=Path, default=ROOT/'.release/windows-speech',
                        help='Directory of checksum-pinned Windows speech NuGet packages')
    parser.add_argument('--skip-web-build', action='store_true', help='Use already-built public/app assets')
    parser.add_argument('--no-archive', action='store_true', help='Build the payload only, for the MSI installer')
    parser.add_argument('--private-ai-defaults', type=Path, help='Override the local release input for the two preinstalled connections')
    options = parser.parse_args()
    private_defaults = options.private_ai_defaults
    if options.no_archive and private_defaults is None:
        private_defaults = ROOT/'.private/ai-defaults-v1.12.4.json'
    if private_defaults is not None:
        private_defaults = private_defaults.resolve()
        if not private_defaults.is_file() or not options.no_archive:
            parser.error('正式安装包需要现有的私有连接输入文件和 --no-archive')
    for archive in (options.php_zip, options.vc_zip):
        if not archive.is_file():
            parser.error('找不到运行时压缩包：' + str(archive))
    for package, version in (('cefsharp.common', CEFSHARP_VERSION), ('cefsharp.winforms', CEFSHARP_VERSION),
                             ('chromiumembeddedframework.runtime.win-x64', CEF_VERSION)):
        if not (options.nuget_root/package/version).is_dir():
            parser.error('离线 NuGet 缓存缺少 '+package+'/'+version+'；请通过 --nuget-root 指定')
    if not options.skip_web_build:
        subprocess.run(['npm.cmd' if os.name == 'nt' else 'npm', 'run', 'build'], cwd=ROOT/'web', check=True)

    output = ROOT / '.release/windows' / NAME
    marker = output / '.package-build'
    # Never replace an installation containing a user's database, sessions or logs.
    if output.exists():
        data = output / 'data'
        if not marker.is_file() or (data.exists() and any(data.iterdir())):
            raise RuntimeError('输出目录已有文件或使用数据，拒绝覆盖；请先移动该目录：' + str(output))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='package-stage-', dir=ROOT/'.release') as temporary:
        stage = Path(temporary) / NAME
        runtime = stage / 'runtime/php'
        runtime.mkdir(parents=True)
        extract_selected(options.php_zip, RUNTIME_FILES, runtime)
        extract_selected(options.vc_zip, VC_FILES, runtime)
        extract_selected(options.vc_zip, DESKTOP_VC_FILES, stage)
        for executable in (name for name in RUNTIME_FILES if name.endswith(('.exe','.dll'))):
            check_x64(runtime / executable)
        shutil.copyfile(ROOT/'desktop/windows/php.ini', runtime/'php.ini')

        app = stage / 'app'
        app.mkdir()
        for directory in ('server', 'public'):
            shutil.copytree(ROOT/directory, app/directory)
        shutil.copyfile(ROOT/'router.php', app/'router.php')
        shutil.copyfile(ROOT/'desktop/windows/runtime-check.php', app/'runtime-check.php')
        shutil.copyfile(ROOT/'desktop/windows/使用说明.txt', stage/'使用说明.txt')
        shutil.copyfile(ROOT/'LICENSE', stage/'LICENSE.txt')
        notices = stage / 'licenses'
        notices.mkdir()
        for dependency in ('vue', 'vue-router', 'lucide-vue-next', 'pdfjs-dist'):
            shutil.copyfile(ROOT/'web/node_modules'/dependency/'LICENSE', notices/(dependency+'-LICENSE.txt'))
        for dependency, filename in (('qrcode', 'license'), ('@capacitor/core', 'LICENSE'),
                                     ('@capacitor/barcode-scanner', 'LICENSE'), ('html5-qrcode', 'LICENSE')):
            shutil.copyfile(ROOT/'web/node_modules'/dependency/filename,
                            notices/(dependency.replace('/', '-').replace('@', '')+'-LICENSE.txt'))
        (notices/'运行组件说明.txt').write_text(
            '本程序包含 PHP 及 SQLite、libzip 等运行组件。PHP 及其依赖许可详见 runtime/php/license.txt 和 readme-redist-bins.txt。\n'
            '同时附带 Microsoft Visual C++ 运行时文件。\n'
            '桌面窗口使用 CefSharp 和 Chromium Embedded Framework，自带内嵌浏览器内核。\n'
            '页面使用 Vue、Vue Router、Lucide、QR Code、Capacitor 和 PDF.js；许可文件位于本目录。\n'
            '局域网联动使用独立的 .NET Framework TLS 组件，家庭数据不经过云端。\n', encoding='utf-8')
        copy_desktop_runtime(options.nuget_root, stage)
        copy_speech_runtime(options.speech_cache, stage)
        shutil.copyfile(ROOT/'desktop/windows/App.config', stage/(NAME+'.exe.config'))
        (stage/'data').mkdir()
        (stage/'.package-build').write_text('home-inventory-windows-portable\n', encoding='ascii')
        compile_launcher(stage/(NAME+'.exe'), private_defaults)
        compile_console(stage/'HomeInventory.Sync.exe', ['SyncHost.cs','SyncCommon.cs'])
        check_x64(stage/(NAME+'.exe'))
        manifest = {
            'application': 'home-inventory', 'version': VERSION, 'platform': 'windows-x64',
            'window': 'winforms-cefsharp', 'cefsharp': CEFSHARP_VERSION, 'cef': CEF_VERSION,
            'built_at': dt.datetime.now(dt.timezone.utc).isoformat(),
            'private_ai_defaults': private_defaults is not None,
            'php_archive_sha256': sha256(options.php_zip),
            'vc_archive_sha256': sha256(options.vc_zip),
            'files': {str(p.relative_to(stage)).replace('\\', '/'): sha256(p)
                      for p in sorted(stage.rglob('*')) if p.is_file()},
        }
        (stage/'package-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        if output.exists():
            shutil.rmtree(output)  # Only our marked, unused build output passed the guard above.
        shutil.move(str(stage), output)

    distribution = ROOT / 'dist' / f'v{VERSION}'
    distribution.mkdir(parents=True, exist_ok=True)
    if options.no_archive:
        print('Payload: ' + str(output))
        return
    archive = distribution / f'{NAME}-Windows-x64-v{VERSION}.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as package:
        for path in sorted(output.rglob('*')):
            package.write(path, str(path.relative_to(output.parent)))
    checksum = archive.with_suffix(archive.suffix+'.sha256')
    checksum.write_text(sha256(archive)+'  '+archive.name+'\n', encoding='utf-8')
    print('Package: ' + str(archive))
    print('Size: %.2f MiB' % (archive.stat().st_size/1024/1024))
    print('SHA256: ' + sha256(archive))


if __name__ == '__main__':
    main()
