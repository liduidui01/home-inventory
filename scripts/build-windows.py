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
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = '1.0.0'
NAME = '家中物品'
RUNTIME_FILES = (
    'php.exe', 'php8.dll', 'libsqlite3.dll',
    'ext/php_pdo_sqlite.dll', 'ext/php_zip.dll',
    'license.txt', 'readme-redist-bins.txt',
)
VC_FILES = ('vcruntime140.dll', 'vcruntime140_1.dll')



def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def windows_path(path):
    if os.name == 'nt':
        return str(path.resolve())
    return subprocess.check_output(['wslpath', '-w', str(path.resolve())], text=True).strip()


def ps_quote(value):
    return "'" + value.replace("'", "''") + "'"


def compile_launcher(output):
    source = ROOT / 'desktop/windows/Launcher.cs'
    if os.name == 'nt':
        compiler = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    else:
        compiler = Path('/mnt/c/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe')
    if not compiler.is_file():
        raise RuntimeError('需要 Windows 自带的 Framework64 C# 编译器；请在 Windows 或 WSL 中构建')
    arguments = [
        '/nologo', '/target:exe', '/platform:x64', '/optimize+', '/codepage:65001',
        '/out:' + windows_path(output), windows_path(source),
    ]
    if os.name == 'nt':
        subprocess.run([str(compiler), *arguments], check=True)
    else:
        powershell = '/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'
        command = '& ' + ps_quote(windows_path(compiler)) + ' ' + ' '.join(map(ps_quote, arguments))
        command += '; exit $LASTEXITCODE'
        subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-Command', command], check=True)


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--php-zip', type=Path, required=True)
    parser.add_argument('--vc-zip', type=Path, required=True)
    parser.add_argument('--skip-web-build', action='store_true', help='Use already-built public/app assets')
    options = parser.parse_args()
    for archive in (options.php_zip, options.vc_zip):
        if not archive.is_file():
            parser.error('找不到运行时压缩包：' + str(archive))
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
        for executable in ('php.exe', 'php8.dll', 'libsqlite3.dll'):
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
        for dependency in ('vue', 'vue-router', 'lucide-vue-next'):
            shutil.copyfile(ROOT/'web/node_modules'/dependency/'LICENSE', notices/(dependency+'-LICENSE.txt'))
        (notices/'运行组件说明.txt').write_text(
            '本程序包含 PHP 及 SQLite、libzip 等运行组件。PHP 及其依赖许可详见 runtime/php/license.txt 和 readme-redist-bins.txt。\n'
            '同时附带 Microsoft Visual C++ 运行时文件 vcruntime140.dll 和 vcruntime140_1.dll。\n'
            '浏览器前端使用 Vue、Vue Router、Lucide；许可文件位于本目录。\n', encoding='utf-8')
        (stage/'data').mkdir()
        (stage/'.package-build').write_text('home-inventory-windows-portable\n', encoding='ascii')
        compile_launcher(stage/(NAME+'.exe'))
        check_x64(stage/(NAME+'.exe'))
        manifest = {
            'application': 'home-inventory', 'version': VERSION, 'platform': 'windows-x64',
            'built_at': dt.datetime.now(dt.timezone.utc).isoformat(),
            'php_archive_sha256': sha256(options.php_zip),
            'vc_archive_sha256': sha256(options.vc_zip),
            'files': {str(p.relative_to(stage)).replace('\\', '/'): sha256(p)
                      for p in sorted(stage.rglob('*')) if p.is_file()},
        }
        (stage/'package-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        if output.exists():
            shutil.rmtree(output)  # Only our marked, unused build output passed the guard above.
        shutil.move(str(stage), output)

    distribution = ROOT / 'dist'
    distribution.mkdir(exist_ok=True)
    archive = distribution / f'{NAME}-Windows-x64-v{VERSION}.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as package:
        for path in sorted(output.rglob('*')):
            package.write(path, str(path.relative_to(output.parent)))
    checksum = archive.with_suffix(archive.suffix+'.sha256')
    checksum.write_text(sha256(archive)+'  '+archive.name+'\n', encoding='utf-8')
    print('Package: ' + str(archive))
    print('Size: %.2f MiB' % (archive.stat().st_size/1024/1024))
    print('SHA256: ' + sha256(archive))


if __name__ == '__main__':
    main()
