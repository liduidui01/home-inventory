#!/usr/bin/env python3
"""Smoke-test the real Windows portable runtime from WSL using disposable data.

No software is installed and no execution policy is changed. The supplied package
is copied without its data to disposable WSL and Windows-local temporary folders.
The Windows copy has a Chinese-and-space path, because SQLite cannot reliably lock
a database on WSL's UNC share. Only synthetic records are used. Both copies are
removed when the test ends. Requires Windows PowerShell.
"""
import argparse
import base64
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
from xml.sax.saxutils import escape
import zipfile


ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = Path('/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe')


def workbook():
    """A tiny XLSX exercises the bundled Zip/XMLReader/SQLite extensions together."""
    main = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    office = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    package = 'http://schemas.openxmlformats.org/package/2006/relationships'
    rows = [
        ['订单号', '订单提交时间', '商品名称', '型号款式', '商品数量'],
        ['PACKAGE-1', '2026-01-03 10:00:00', '洗衣液4瓶装', 'SYNTHETIC-SKU', '2'],
        ['PACKAGE-2', '2026-02-04 10:00:00', '棉质衬衫', 'SYNTHETIC-SKU', '1'],
        ['PACKAGE-3', '2026-03-05 10:00:00', '无法识别的合成物品', 'SYNTHETIC-SKU', '1'],
    ]
    xml = ''.join(
        '<row r="' + str(index) + '">' + ''.join(
            f'<c r="{chr(65 + column)}{index}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
            for column, value in enumerate(row)
        ) + '</row>'
        for index, row in enumerate(rows, 1)
    )
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/></Types>')
        archive.writestr('_rels/.rels', f'<Relationships xmlns="{package}"><Relationship Id="book" Type="{office}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr('xl/workbook.xml', f'<workbook xmlns="{main}" xmlns:r="{office}"><sheets><sheet name="合成订单" sheetId="1" r:id="sheet1"/></sheets></workbook>')
        archive.writestr('xl/_rels/workbook.xml.rels', f'<Relationships xmlns="{package}"><Relationship Id="sheet1" Type="{office}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        archive.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="{main}"><sheetData>{xml}</sheetData></worksheet>')
    return base64.b64encode(stream.getvalue()).decode('ascii')


SCRIPT = r'''
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$sourceRoot = '__PACKAGE_ROOT__'
$sourceLogs = Split-Path -Parent $sourceRoot
$tempParent = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath()).TrimEnd('\')
$work = Join-Path $tempParent ('HomeInventory-WindowsSmoke-' + [Guid]::NewGuid().ToString('N'))
$root = Join-Path $work '家中物品 测试'
$env:HOME_INVENTORY_DATA = Join-Path $root 'data'
$exe = Join-Path $root '家中物品.exe'
$script:count = 0
$script:launcher = $null
$script:base = ''
$script:cookie = New-Object System.Net.CookieContainer

function Check([bool]$value, [string]$message) {
    if (-not $value) { throw ('FAILED ' + $message) }
    $script:count++
    Write-Output ('PASS ' + $message)
}

function Read-Log([string]$path) {
    $stream = New-Object System.IO.FileStream($path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
    $reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::UTF8)
    try { return $reader.ReadToEnd() } finally { $reader.Dispose() }
}

function Api([string]$path, $body = $null, [string]$method = 'GET', [int]$expected = 200) {
    $request = [System.Net.HttpWebRequest]::Create($script:base + '/api/v1' + $path)
    $request.Proxy = $null
    $request.Method = $method
    $request.Timeout = 10000
    $request.CookieContainer = $script:cookie
    if ($null -ne $body) {
        $request.ContentType = 'application/json; charset=utf-8'
        $bytes = [System.Text.Encoding]::UTF8.GetBytes(($body | ConvertTo-Json -Depth 100 -Compress))
        $request.ContentLength = $bytes.Length
        $stream = $request.GetRequestStream()
        try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
    }
    try { $response = $request.GetResponse() }
    catch [System.Net.WebException] {
        if ($null -eq $_.Exception.Response) { throw }
        $response = $_.Exception.Response
    }
    try {
        $reader = New-Object System.IO.StreamReader($response.GetResponseStream(), [System.Text.Encoding]::UTF8)
        try { $text = $reader.ReadToEnd() } finally { $reader.Dispose() }
        if ([int]$response.StatusCode -ne $expected) {
            throw ('API ' + $path + ' returned ' + [int]$response.StatusCode + ': ' + $text)
        }
        return ($text | ConvertFrom-Json)
    } finally { $response.Dispose() }
}

function Start-App([string]$suffix) {
    $stdout = Join-Path $work ($suffix + '-stdout.log')
    $stderr = Join-Path $work ($suffix + '-stderr.log')
    $script:launcher = Start-Process -FilePath $exe -ArgumentList '--no-browser' -WorkingDirectory $root -NoNewWindow -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    $null = $script:launcher.Handle
    $url = $null
    for ($i = 0; $i -lt 350; $i++) {
        if (Test-Path -LiteralPath $stdout) {
            $text = Read-Log $stdout
            if ($text -match 'http://127\.0\.0\.1:\d+') { $url = $Matches[0] }
        }
        if ($null -ne $url) {
            $script:base = $url
            try {
                $health = Api '/health'
                if ($health.status -eq 'ok') {
                    $stateFile=Join-Path $root 'data/.launcher-state'
                    $line=@([IO.File]::ReadAllLines($stateFile)|Where-Object { $_.StartsWith('owner_token=') })
                    $script:cookie=New-Object System.Net.CookieContainer
                    if($line.Count -eq 1){$null=Api '/auth/owner' @{token=$line[0].Substring(12)} 'POST'}
                    return
                }
            } catch { }
        }
        if ($script:launcher.HasExited) {
            $errorText = if (Test-Path -LiteralPath $stderr) { Read-Log $stderr } else { '' }
            throw ('Launcher exited before health check: ' + $script:launcher.ExitCode + ' ' + $text + ' ' + $errorText)
        }
        Start-Sleep -Milliseconds 100
    }
    throw 'Launcher did not start a healthy Windows PHP service within 35 seconds'
}

function Stop-App {
    if ($null -ne $script:launcher -and -not $script:launcher.HasExited) {
        Stop-Process -Id $script:launcher.Id -Force
        $script:launcher.WaitForExit()
    }
    $script:launcher = $null
    $stopped = $false
    for ($i = 0; $i -lt 40; $i++) {
        try { $null = Api '/health' } catch { $stopped = $true; break }
        Start-Sleep -Milliseconds 100
    }
    Check $stopped 'closing the launcher also stops its PHP service'
}

try {
    $null = New-Item -ItemType Directory -Path $work
    Copy-Item -LiteralPath $sourceRoot -Destination $root -Recurse
    $checkOut = Join-Path $work 'check-stdout.log'
    $checkErr = Join-Path $work 'check-stderr.log'
    $checkProcess = Start-Process -FilePath $exe -ArgumentList '--check' -WorkingDirectory $root -NoNewWindow -PassThru -Wait -RedirectStandardOutput $checkOut -RedirectStandardError $checkErr
    Check ($checkProcess.ExitCode -eq 0) 'bundled Windows PHP and required extensions pass --check'
    Check (-not (Test-Path -LiteralPath (Join-Path $root 'data/household.db'))) '--check does not create a household database'

    Start-App 'first'
    $health = Api '/health'
    Check ($health.application -eq 'home-inventory' -and $health.schema -eq 3) 'packaged Windows PHP serves the independent household API'
    $state = Api '/state'
    Check (@($state.items).Count -eq 0) 'portable package starts with an empty database'
    $pageRequest = [System.Net.HttpWebRequest]::Create($script:base + '/items')
    $pageRequest.Proxy = $null
    $pageResponse = $pageRequest.GetResponse()
    try {
        $reader = New-Object System.IO.StreamReader($pageResponse.GetResponseStream(), [System.Text.Encoding]::UTF8)
        try { $page = $reader.ReadToEnd() } finally { $reader.Dispose() }
        Check ($page -match '/app/assets/.*\.js' -and $pageResponse.StatusCode -eq 200) 'packaged frontend entry loads its built JavaScript'
    } finally { $pageResponse.Dispose() }

    $item = Api '/items' @{ name = 'Windows 合成旅行杯'; quantity = 3; unit = '个'; category = '未分类'; purchased_date = '2026-01-01' } 'POST' 201
    $null = Api ('/items/' + $item.id) @{ name = 'Windows 修改旅行杯'; quantity = 3; unit = '个'; category = '未分类'; note = '中文路径、空格和 Unicode 数据' } 'PUT'
    $null = Api ('/items/' + $item.id + '/consume') @{quantity = 1} 'POST'
    $state = Api '/state'
    $current = @($state.items | Where-Object { $_.id -eq $item.id })[0]
    Check ($current.name -eq 'Windows 修改旅行杯' -and $current.quantity -eq 2 -and $current.note -match 'Unicode') 'create, edit and consume persist Unicode records in SQLite'

    $list = Api '/lists' @{name = 'Windows 合成清单'} 'POST' 201
    $entry = Api ('/lists/' + $list.id + '/entries') @{item_id = $item.id; quantity = 1} 'POST' 201
    $null = Api ('/list-entries/' + $entry.id) @{checked = $true} 'PUT'
    $state = Api '/state'
    Check (@($state.lists)[0].entries[0].checked -eq 1) 'packaged checklist changes persist'

    $backup = Api '/backup'
    $null = Api '/items' @{name = '必须被恢复移除的合成物品'; quantity = 1} 'POST' 201
    $null = Api '/backup/restore' $backup 'POST'
    Check (@((Api '/state').items).Count -eq 1) 'complete JSON restore replaces the Windows dataset atomically'

    $preview = Api '/imports/preview' @{files = @(@{name = '合成订单 空格.xlsx'; content_base64 = '__WORKBOOK__'})} 'POST'
    Check ($preview.can_commit -and @($preview.records).Count -eq 3 -and $preview.summary.total_quantity -eq 4) 'bundled Zip and XML extensions read every synthetic XLSX item row'
    $clothing = @($preview.records | Where-Object { $_.name -eq '棉质衬衫' })[0]
    $consumable = @($preview.records | Where-Object { $_.name -eq '洗衣液4瓶装' })[0]
    $unclassified = @($preview.records | Where-Object { $_.name -eq '无法识别的合成物品' })[0]
    Check ($clothing.category -eq '衣物' -and $clothing.purchased_date -eq '2026-02-04' -and $null -eq $clothing.due_date -and $consumable.quantity -eq 2 -and $null -eq $consumable.due_date -and $unclassified.category -eq '未分类') 'Windows import keeps quantities and purchase dates without invented expiry'
    $result = Api '/imports/commit' @{records = $preview.records; hash = $preview.hash} 'POST'
    Check ($result.count -eq 3 -and $result.skipped -eq 0) 'full XLSX import commits all rows in the Windows database'
    $result = Api '/imports/commit' @{records = $preview.records; hash = $preview.hash} 'POST'
    Check ($result.count -eq 0 -and $result.skipped -eq 3) 'repeating the same import adds no duplicates'

    $dupeOut = Join-Path $work 'duplicate-stdout.log'
    $dupeErr = Join-Path $work 'duplicate-stderr.log'
    # Own the Process handle directly: Windows PowerShell Start-Process -PassThru
    # can lose the exit code of a very short-lived process before WaitForExit.
    $duplicateInfo = New-Object System.Diagnostics.ProcessStartInfo
    $duplicateInfo.FileName = $exe
    $duplicateInfo.Arguments = '--no-browser'
    $duplicateInfo.WorkingDirectory = $root
    $duplicateInfo.UseShellExecute = $false
    $duplicateInfo.CreateNoWindow = $true
    $duplicateInfo.RedirectStandardOutput = $true
    $duplicateInfo.RedirectStandardError = $true
    $duplicateInfo.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $duplicateInfo.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $duplicate = New-Object System.Diagnostics.Process
    $duplicate.StartInfo = $duplicateInfo
    try {
        $null = $duplicate.Start()
        if (-not $duplicate.WaitForExit(10000)) { $duplicate.Kill(); $duplicate.WaitForExit(); throw 'Duplicate launcher did not exit within 10 seconds' }
        $duplicateOutput = $duplicate.StandardOutput.ReadToEnd()
        [System.IO.File]::WriteAllText($dupeOut, $duplicateOutput, [System.Text.Encoding]::UTF8)
        [System.IO.File]::WriteAllText($dupeErr, $duplicate.StandardError.ReadToEnd(), [System.Text.Encoding]::UTF8)
        Check ($duplicate.ExitCode -eq 0 -and $duplicateOutput.Contains($script:base) -and (Api '/health').status -eq 'ok') 'repeated launch reuses the running application'
    } finally { $duplicate.Dispose() }

    Stop-App
    Start-App 'restart'
    $state = Api '/state'
    Check (@($state.items).Count -eq 4 -and @($state.lists).Count -eq 1 -and @($state.lists)[0].entries[0].checked -eq 1) 'items, import records and checklist survive launcher restart'
    $again = Api '/imports/preview' @{files = @(@{name = '合成订单 空格.xlsx'; content_base64 = '__WORKBOOK__'})} 'POST'
    Check ($again.summary.already_imported -eq 3 -and -not $again.can_commit) 'import duplicate protection survives launcher restart'
    Stop-App
    Write-Output ($script:count.ToString() + ' Windows portable checks passed; only disposable synthetic data was used.')
} finally {
    if ($null -ne $script:launcher -and -not $script:launcher.HasExited) {
        Stop-Process -Id $script:launcher.Id -Force
        $script:launcher.WaitForExit()
    }
    if (Test-Path -LiteralPath $work) {
        # These are synthetic-test logs only. Keep them available to the WSL
        # caller on failure, then remove exactly the directory this run created.
        Get-ChildItem -LiteralPath $work -Filter '*.log' -File | ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination $sourceLogs
        }
        $full = [System.IO.Path]::GetFullPath($work)
        if ([System.IO.Path]::GetDirectoryName($full).TrimEnd('\') -ne $tempParent -or [System.IO.Path]::GetFileName($full) -notmatch '^HomeInventory-WindowsSmoke-[a-f0-9]{32}$') {
            throw 'Refusing to clean an unexpected Windows temporary path'
        }
        Remove-Item -LiteralPath $work -Recurse -Force
    }
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', nargs='?', type=Path, default=ROOT / '.release/windows/家中物品')
    args = parser.parse_args()
    source = args.package.resolve()
    if not (source / '家中物品.exe').is_file():
        raise SystemExit(f'Build the Windows portable package first: {source}')
    if not POWERSHELL.is_file():
        raise SystemExit('This smoke test requires an existing Windows PowerShell installation through WSL.')
    release = ROOT / '.release'
    release.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='Windows 包测试 空格-', dir=release) as work:
        package = Path(work) / '家中物品 测试'
        shutil.copytree(source, package, ignore=lambda directory, names: ['data'] if Path(directory) == source and 'data' in names else [])
        (package / 'data').mkdir(exist_ok=True)
        win = subprocess.check_output(['wslpath', '-w', str(package)], text=True).strip()
        script = SCRIPT.replace('__PACKAGE_ROOT__', win.replace("'", "''")).replace('__WORKBOOK__', workbook())
        # The complete fixture plus script can exceed Windows' 32 KiB argv limit.
        # Feed explicit command text through stdin; no policy setting is changed.
        entry = '$ProgressPreference="SilentlyContinue"; [Console]::InputEncoding=New-Object System.Text.UTF8Encoding($false); [Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false); try { & ([ScriptBlock]::Create([Console]::In.ReadToEnd())) } catch { [Console]::Error.WriteLine($_.Exception.ToString()); exit 1 }'
        encoded = base64.b64encode(entry.encode('utf-16le')).decode('ascii')
        completed = subprocess.run([str(POWERSHELL), '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded], input=script.encode('utf-8'), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
        stdout = completed.stdout.decode('utf-8', errors='replace')
        stderr = completed.stderr.decode('utf-8', errors='replace')
        print(stdout, end='')
        if completed.returncode:
            print(stderr)
            for log in sorted(Path(work).glob('*.log')):
                print(log.name + ':\n' + log.read_text(encoding='utf-8', errors='replace')[-5000:])
            raise SystemExit(completed.returncode)


if __name__ == '__main__':
    main()
