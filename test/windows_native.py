#!/usr/bin/env python3
"""Test native startup feedback, cancellation, shared-data exclusion and recovery.

Only disposable copies on the Windows local temporary disk are used. No shortcuts,
registry entries, browser profile, real household data or execution policy is changed.
"""
import argparse
import base64
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = '/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'
SCRIPT = r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$source=__PACKAGE__
$replacement=__EXE__
$icon=__ICON__
$parent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$work=Join-Path $parent ('HomeInventory-NativeSmoke-'+[Guid]::NewGuid().ToString('N'))
$root=Join-Path $work '家中物品 测试'
$second=Join-Path $work '另一份程序'
$data=Join-Path $work '家庭测试数据'
$app=$null;$other=$null;$children=@();$script:count=0
Add-Type -AssemblyName System.Windows.Forms
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class NativeSmoke {
 [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left,Top,Right,Bottom; }
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd,out Rect rect);
 [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr hwnd,int x,int y,int width,int height,bool repaint);
 [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hwnd,int command);
 [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hwnd);
 [DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr hwnd);
 [DllImport("user32.dll")] private static extern IntPtr SendMessage(IntPtr hwnd,uint message,IntPtr wparam,IntPtr lparam);
 [DllImport("shell32.dll",CharSet=CharSet.Unicode)] private static extern uint ExtractIconEx(string file,int index,IntPtr large,IntPtr small,uint count);
 public static bool HasExecutableIcon(string executable) {
  return ExtractIconEx(executable,-1,IntPtr.Zero,IntPtr.Zero,0)>0;
 }
 public static bool HasWindowIcon(IntPtr hwnd) {
  return SendMessage(hwnd,0x007f,new IntPtr(1),IntPtr.Zero)!=IntPtr.Zero;
 }
}
'@
function Check([bool]$condition,[string]$message) {
 if(-not $condition){throw ('FAILED '+$message)}
 $script:count++;Write-Output ('PASS '+$message)
}
function Child([string]$folder) {
 $info=New-Object Diagnostics.ProcessStartInfo
 $info.FileName=Join-Path $folder '家中物品.exe';$info.WorkingDirectory=$folder
 $info.UseShellExecute=$false;$info.EnvironmentVariables['HOME_INVENTORY_DATA']=$data
 return [Diagnostics.Process]::Start($info)
}
function Wait-Title($process,[string]$title,[int]$milliseconds) {
 $watch=[Diagnostics.Stopwatch]::StartNew()
 while($watch.ElapsedMilliseconds -lt $milliseconds){
  $process.Refresh()
  if($process.HasExited){throw 'Application exited before showing its expected window'}
  if($process.MainWindowTitle -eq $title){return $true}
  Start-Sleep -Milliseconds 40
 }
 return $false
}
function Descendants([int]$id) {
 $ids=@()
 foreach($child in @(Get-CimInstance Win32_Process -Filter ('ParentProcessId = '+$id))){
  $ids+=[int]$child.ProcessId;$ids+=@(Descendants ([int]$child.ProcessId))
 }
 return $ids
}
function Stop-App($process) {
 if($null -ne $process -and -not $process.HasExited){
  $process.Refresh()
  if(-not $process.CloseMainWindow()){$process.Kill();$process.WaitForExit()}
  elseif(-not $process.WaitForExit(8000)){$process.Kill();$process.WaitForExit()}
 }
}
function State {
 $lines=[IO.File]::ReadAllLines((Join-Path $data '.launcher-state'))
 return @{php=[int]$lines[0];port=[int]$lines[2]}
}
try {
 $null=New-Item -ItemType Directory -Path $work
 Copy-Item -LiteralPath $source -Destination $root -Recurse
 if($replacement){Copy-Item -LiteralPath $replacement -Destination (Join-Path $root '家中物品.exe') -Force}
 Check ([NativeSmoke]::HasExecutableIcon((Join-Path $root '家中物品.exe'))) 'EXE contains a native Windows shell icon'
 $assembly=[Reflection.Assembly]::Load([IO.File]::ReadAllBytes((Join-Path $root '家中物品.exe')))
 $resource=$assembly.GetManifestResourceStream('HomeInventory.AppIcon')
 if($null -eq $resource){throw 'Embedded application icon is missing'}
 $sha=[Security.Cryptography.SHA256]::Create()
 try {$embeddedHash=[BitConverter]::ToString($sha.ComputeHash($resource)).Replace('-','').ToLowerInvariant()}
 finally {$resource.Dispose();$sha.Dispose()}
 Check ($embeddedHash -eq (Get-FileHash -LiteralPath $icon -Algorithm SHA256).Hash.ToLowerInvariant()) 'embedded application ICO matches the shared artwork byte-for-byte'
 # One deliberately slow first health request reproduces the old invisible startup.
 $router=Join-Path $root 'app/router.php'
 $original=[IO.File]::ReadAllText($router,[Text.Encoding]::UTF8)
 $delay='<?php if(str_starts_with($_SERVER["REQUEST_URI"],"/api/v1/health")&&!file_exists(__DIR__."/native-delay-done")){file_put_contents(__DIR__."/native-delay-done","1");sleep(4);} ?>'
 [IO.File]::WriteAllText($router,$delay+$original,(New-Object Text.UTF8Encoding($false)))
 $app=Child $root
 Check (Wait-Title $app '家中物品 · 正在启动' 2000) 'slow database startup shows an immediate native progress window'
 Check ([NativeSmoke]::HasWindowIcon($app.MainWindowHandle)) 'startup window exposes its application icon to Windows'
 $children=@(Descendants $app.Id)
 $watch=[Diagnostics.Stopwatch]::StartNew()
 $null=$app.CloseMainWindow()
 Check ($app.WaitForExit(5000)) 'canceling startup exits without waiting for the health-check timeout'
 for($i=0;$i -lt 30;$i++){
  $alive=@($children|Where-Object {Get-Process -Id $_ -ErrorAction SilentlyContinue})
  if($alive.Count -eq 0){break};Start-Sleep -Milliseconds 100
 }
 Check ($alive.Count -eq 0) 'canceling startup cleans up its PHP child'
 $app.Dispose();$app=$null
 $app=Child $root
 Check (Wait-Title $app '家中物品' 25000) 'normal startup reaches the standalone application window'
 $app.Refresh();$hwnd=$app.MainWindowHandle;$bounds=New-Object NativeSmoke+Rect
 Check ([NativeSmoke]::HasWindowIcon($hwnd)) 'main desktop window exposes its application icon to Windows'
 $null=[NativeSmoke]::GetWindowRect($hwnd,[ref]$bounds)
 $area=[Windows.Forms.Screen]::FromHandle($hwnd).WorkingArea
 Check (($bounds.Right-$bounds.Left) -le $area.Width -and ($bounds.Bottom-$bounds.Top) -le $area.Height) 'initial desktop window fits the screen working area'
 Copy-Item -LiteralPath $root -Destination $second -Recurse
 $state=State
 $null=[NativeSmoke]::ShowWindow($hwnd,6)
 $other=Child $second
 Check ($other.WaitForExit(10000) -and $other.ExitCode -eq 0) 'a second program copy reuses the instance owning the same household data'
 for($i=0;$i -lt 30 -and [NativeSmoke]::IsIconic($hwnd);$i++){Start-Sleep -Milliseconds 100}
 Check (-not [NativeSmoke]::IsIconic($hwnd) -and (State).php -eq $state.php) 'shared-data reuse restores the existing window without another PHP server'
 $other.Dispose();$other=$null
 $width=[Math]::Min(960,$area.Width-32);$height=[Math]::Min(620,$area.Height-32)
 $null=[NativeSmoke]::MoveWindow($hwnd,$area.Left+16,$area.Top+16,$width,$height,$true)
 Stop-Process -Id $state.php -Force
 Check (Wait-Title $app '家中物品 · 服务已停止' 4000) 'a stopped PHP service produces a visible native disconnected state'
 Stop-App $app;$app.Dispose();$app=$null
 $app=Child $root
 Check (Wait-Title $app '家中物品' 25000) 'the application reopens normally after a local-service failure'
 $app.Refresh();$bounds=New-Object NativeSmoke+Rect
 $null=[NativeSmoke]::GetWindowRect($app.MainWindowHandle,[ref]$bounds)
 Check (($bounds.Right-$bounds.Left) -eq $width -and ($bounds.Bottom-$bounds.Top) -eq $height) ('desktop window size is restored after reopening: actual '+($bounds.Right-$bounds.Left)+'x'+($bounds.Bottom-$bounds.Top)+', expected '+$width+'x'+$height)
 $null=[NativeSmoke]::ShowWindow($app.MainWindowHandle,3)
 Stop-App $app;$app.Dispose();$app=$null
 $app=Child $root
 Check (Wait-Title $app '家中物品' 25000) 'reopening a maximized application reaches the desktop window'
 $app.Refresh()
 Check ([NativeSmoke]::IsZoomed($app.MainWindowHandle)) 'maximized window preference is restored'
 Stop-App $app;$app.Dispose();$app=$null
 Write-Output ($script:count.ToString()+' native desktop checks passed; only disposable files were used.')
} finally {
 Stop-App $other;Stop-App $app
 $full=[IO.Path]::GetFullPath($work)
 if(([IO.Path]::GetDirectoryName($full) -eq $parent) -and ([IO.Path]::GetFileName($full) -match '^HomeInventory-NativeSmoke-[a-f0-9]{32}$') -and (Test-Path -LiteralPath $full)){
  Remove-Item -LiteralPath $full -Recurse -Force
 }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, default=ROOT/'.release/windows/家中物品')
    parser.add_argument('--exe', type=Path, help='Use a separately compiled launcher with the same runtime payload')
    args = parser.parse_args()
    def win(path):
        return subprocess.check_output(['wslpath', '-w', str(path.resolve())], text=True).strip()
    quote=lambda value:"'"+value.replace("'","''")+"'"
    script=SCRIPT.replace('__PACKAGE__', quote(win(args.package))).replace('__EXE__', quote(win(args.exe)) if args.exe else "''")
    script=script.replace('__ICON__', quote(win(ROOT/'desktop/windows/app.ico')))
    entry="[Console]::InputEncoding=New-Object Text.UTF8Encoding($false); [Console]::OutputEncoding=New-Object Text.UTF8Encoding($false); try { & ([ScriptBlock]::Create([Console]::In.ReadToEnd())) } catch { [Console]::Error.WriteLine($_.Exception.ToString()); exit 1 }"
    command=base64.b64encode(entry.encode('utf-16le')).decode()
    result=subprocess.run([POWERSHELL,'-NoProfile','-NonInteractive','-EncodedCommand',command],input=script.encode('utf-8'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180)
    print(result.stdout.decode('utf-8',errors='replace'),end='')
    if result.returncode:
        print(result.stderr.decode('utf-8',errors='replace'))
        raise SystemExit(result.returncode)


if __name__=='__main__':
    main()
