#!/usr/bin/env python3
"""Create a per-user MSI from the verified standalone Windows payload, offline."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET

from importlib.util import module_from_spec, spec_from_file_location

ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location('windows_builder', ROOT/'scripts/build-windows.py')
BUILDER = module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)
NS = 'http://schemas.microsoft.com/wix/2006/wi'
ET.register_namespace('', NS)


def node(parent, tag, **attrs):
    return ET.SubElement(parent, '{'+NS+'}'+tag, {k: str(v) for k, v in attrs.items()})


def identifier(prefix, value):
    return prefix+hashlib.sha256(value.encode()).hexdigest()[:24]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload', type=Path, default=ROOT/'.release/windows/家中物品')
    parser.add_argument('--wix-bin', type=Path, default=Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)'))/'WiX Toolset v3.14/bin'
                        if os.name == 'nt' else Path('/mnt/c/Program Files (x86)/WiX Toolset v3.14/bin'))
    args = parser.parse_args()
    source = args.payload.resolve()
    manifest = json.loads((source/'package-manifest.json').read_text())
    if manifest['version'] != BUILDER.VERSION:
        raise RuntimeError('请先用 build-windows.py 重新构建当前版本的程序')
    for name, digest in manifest['files'].items():
        if BUILDER.sha256(source/name) != digest:
            raise RuntimeError('程序文件已变化，请重新构建：'+name)
    if (source/'data').exists() and any((source/'data').iterdir()):
        raise RuntimeError('拒绝将使用中的程序目录作为安装包输入')
    for name in ('candle.exe', 'light.exe', 'WixUIExtension.dll', 'WixNetFxExtension.dll'):
        if not (args.wix_bin/name).is_file():
            raise RuntimeError('找不到 WiX 3.14 构建工具：'+name)

    private_test = manifest.get('private_ai_defaults') is True
    build = ROOT/('.release/installer-private-test' if private_test else '.release/installer')
    payload = build/'payload'
    if payload.exists():
        if (payload/'data').exists() and any((payload/'data').iterdir()):
            raise RuntimeError('安装构建目录中存在使用数据，拒绝覆盖')
        shutil.rmtree(payload)
    payload.mkdir(parents=True)
    # Use only manifest-listed program files, never a recursive copy of a live data directory.
    for name in manifest['files']:
        if name == '.package-build':
            continue
        target = payload/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source/name, target)
    installer = ROOT/'desktop/windows/installer'
    shutil.copyfile(installer/'installed-mode.txt', payload/'installed-mode.txt')
    manifest['distribution'] = 'per-user-msi'
    manifest['data_directory'] = '%LOCALAPPDATA%/HomeInventory/data'
    manifest['files'] = {p.relative_to(payload).as_posix(): BUILDER.sha256(p)
                         for p in sorted(payload.rglob('*')) if p.is_file()}
    (payload/'package-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

    wix = ET.Element('{'+NS+'}Wix')
    fragment = node(wix, 'Fragment')
    directory = node(fragment, 'DirectoryRef', Id='INSTALLFOLDER')
    directories = {'': directory}
    components = []
    paths = sorted(payload.rglob('*'))
    for path in paths:
        if not path.is_dir():
            continue
        relative = path.relative_to(payload).as_posix()
        parent = '' if path.parent == payload else path.parent.relative_to(payload).as_posix()
        directories[relative] = node(directories[parent], 'Directory', Id=identifier('D', relative), Name=path.name)
    for path in paths:
        if not path.is_file():
            continue
        relative = path.relative_to(payload).as_posix()
        folder = '' if path.parent == payload else path.parent.relative_to(payload).as_posix()
        cid = identifier('C', relative)
        component = node(directories[folder], 'Component', Id=cid,
                         Guid=str(uuid.uuid5(uuid.NAMESPACE_URL, 'home-inventory/msi/file/'+relative)).upper(), Win64='yes')
        node(component, 'File', Id=identifier('F', relative), Source=BUILDER.windows_path(path), KeyPath='no', Checksum='yes')
        node(component, 'RegistryValue', Root='HKCU', Key='[APP_REGISTRY_KEY]\\Files', Name=cid, Type='integer', Value='1', KeyPath='yes')
        components.append(cid)
    for relative, element in directories.items():
        component = node(element, 'Component', Id=identifier('CD', relative),
                         Guid=str(uuid.uuid5(uuid.NAMESPACE_URL, 'home-inventory/msi/dir/'+relative)).upper(), Win64='yes')
        node(component, 'RemoveFolder', Id=identifier('RD', relative), On='uninstall')
        node(component, 'RegistryValue', Root='HKCU', Key='[APP_REGISTRY_KEY]\\Directories', Name=identifier('D', relative), Type='integer', Value='1', KeyPath='yes')
        components.append(identifier('CD', relative))
    group = node(fragment, 'ComponentGroup', Id='AppFiles')
    for component in components:
        node(group, 'ComponentRef', Id=component)
    ET.indent(wix)
    files = build/'Files.wxs'
    ET.ElementTree(wix).write(files, encoding='utf-8', xml_declaration=True)
    rtf = build/'License.rtf'
    license_text = (ROOT/'LICENSE').read_text()
    escaped = ''.join(('\\u'+str(ord(c))+'?' if ord(c)>127 else '\\'+c if c in '\\{}' else '\\par\n' if c=='\n' else c) for c in license_text)
    rtf.write_text('{\\rtf1\\ansi\\deff0 '+escaped+'}', encoding='ascii')
    distribution = ROOT/'dist'/f'v{BUILDER.VERSION}'
    distribution.mkdir(parents=True, exist_ok=True)
    label = '-小范围测试' if private_test else ''
    msi = distribution/f'家中物品-安装包-Windows-x64-v{BUILDER.VERSION}{label}.msi'
    # Native CAB creation is unreliable against WSL's UNC share. Compile on a
    # Windows local temporary disk and copy only the completed MSI back.
    script = r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$parent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$work=Join-Path $parent ('HomeInventory-MsiBuild-'+[Guid]::NewGuid().ToString('N'))
$source=__PAYLOAD__
$tools=__TOOLS__
try {
 $null=New-Item -ItemType Directory -Path $work
 $localPayload=Join-Path $work 'payload'
 Copy-Item -LiteralPath $source -Destination $localPayload -Recurse
 Copy-Item -LiteralPath __PRODUCT__ -Destination (Join-Path $work 'Product.wxs')
 Copy-Item -LiteralPath __LICENSE__ -Destination (Join-Path $work 'License.rtf')
 Copy-Item -LiteralPath __ICON__ -Destination (Join-Path $work 'app.ico')
 $xml=[IO.File]::ReadAllText(__FILES__,[Text.Encoding]::UTF8).Replace($source,$localPayload)
 [IO.File]::WriteAllText((Join-Path $work 'Files.wxs'),$xml,(New-Object Text.UTF8Encoding($false)))
 $extensions=@('-ext',(Join-Path $tools 'WixUIExtension.dll'),'-ext',(Join-Path $tools 'WixNetFxExtension.dll'))
 foreach($name in @('Product','Files')){
  & (Join-Path $tools 'candle.exe') -nologo -arch x64 "-dAppVersion=__VERSION__" ("-dLicenseRtf="+(Join-Path $work 'License.rtf')) ("-dAppIcon="+(Join-Path $work 'app.ico')) @extensions -out (Join-Path $work ($name+'.wixobj')) (Join-Path $work ($name+'.wxs'))
  if($LASTEXITCODE -ne 0){throw 'WiX compilation failed'}
 }
 # ICE91 assumes an optional per-machine installation. This package is strictly
 # per-user; retain all other MSI validation, including directory cleanup checks.
 & (Join-Path $tools 'light.exe') -nologo -cultures:zh-cn -sice:ICE91 @extensions -out (Join-Path $work 'Setup.msi') (Join-Path $work 'Product.wixobj') (Join-Path $work 'Files.wixobj')
 if($LASTEXITCODE -ne 0){throw 'WiX package validation failed'}
 Copy-Item -LiteralPath (Join-Path $work 'Setup.msi') -Destination __OUTPUT__
} finally {
 $full=[IO.Path]::GetFullPath($work)
 if(([IO.Path]::GetDirectoryName($full) -eq $parent) -and ([IO.Path]::GetFileName($full) -match '^HomeInventory-MsiBuild-[a-f0-9]{32}$') -and (Test-Path -LiteralPath $full)){
  Remove-Item -LiteralPath $full -Recurse -Force
 }
}
"""
    for key, path in {'__PAYLOAD__': payload, '__TOOLS__': args.wix_bin.resolve(),
                      '__PRODUCT__': installer/'Product.wxs', '__LICENSE__': rtf,
                      '__ICON__': ROOT/'desktop/windows/app.ico',
                      '__FILES__': files, '__OUTPUT__': msi}.items():
        script = script.replace(key, BUILDER.ps_quote(BUILDER.windows_path(path)))
    script = script.replace('__VERSION__', BUILDER.VERSION)
    entry = "try { & { "+script+" }; exit 0 } catch { [Console]::Error.WriteLine($_.Exception.ToString()); exit 1 }"
    encoded = base64.b64encode(entry.encode('utf-16le')).decode()
    powershell = 'powershell.exe' if os.name == 'nt' else '/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'
    result = subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded])
    if result.returncode:
        raise SystemExit('MSI build failed; see the WiX diagnostics above.')
    msi.with_suffix('.msi.sha256').write_text(BUILDER.sha256(msi)+'  '+msi.name+'\n', encoding='utf-8')
    print('Installer: '+str(msi))
    print('Size: %.2f MiB' % (msi.stat().st_size/1024/1024))


if __name__ == '__main__':
    main()
