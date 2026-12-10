#!/usr/bin/env python3
"""Install/repair/uninstall the MSI on Windows with disposable data and clean up.

Requires WSL and Windows PowerShell. Refuses to touch an existing installation
or shortcuts. Uses the actual installer; no execution policies are modified.
"""
import argparse
import base64
import hashlib
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = '/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'
SCRIPT = r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$source='__MSI__'
$upgradeSource='__UPGRADE_MSI__'
$expectedIconHash='__ICON_SHA256__'
$isolated=__ISOLATED__
$prepareOnly=__PREPARE_ONLY__
$reviewDirectory='__REVIEW_DIRECTORY__'
__ISOLATION_HELPERS__
$tempParent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$token=[Guid]::NewGuid().ToString('N')
$work=Join-Path $tempParent ('HomeInventory-InstallerSmoke-'+$token)
$target=Join-Path $work '安装测试 程序'
$data=Join-Path $work '家庭测试数据'
$registry='Software\HomeInventory\Installer'
$desktop=Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) '家中物品.lnk'
$menu=Join-Path ([Environment]::GetFolderPath('Programs')) '家中物品'
$menuLink=Join-Path $menu '家中物品.lnk'
$app=$null;$product='';$installedProduct='';$script:count=0;$script:base='';$script:cookie=New-Object Net.CookieContainer
$testInstalledHere=$false;$productionBaseline=$null;$sourceHashes=@{};$isolatedOld='';$review=$null

function Msi-Property([string]$file,[string]$property) {
 $automation=$null;$db=$null;$query=$null;$row=$null
 try {
  $automation=New-Object -ComObject WindowsInstaller.Installer
  $db=$automation.OpenDatabase($file,0)
  $tick=[char]96
  $sql='SELECT '+$tick+'Value'+$tick+' FROM '+$tick+'Property'+$tick+' WHERE '+$tick+'Property'+$tick+' = '+[char]39+$property+[char]39
  $query=$db.OpenView($sql)
  $null=$query.Execute();$row=$query.Fetch();return [string]$row.StringData(1)
 } finally {
  foreach($com in @($row,$query,$db,$automation)){
   if($null -ne $com -and [Runtime.InteropServices.Marshal]::IsComObject($com)){$null=[Runtime.InteropServices.Marshal]::FinalReleaseComObject($com)}
  }
 }
}
function Product-State([string]$code) {
 $automation=New-Object -ComObject WindowsInstaller.Installer
 try {return $automation.ProductState($code)}
 finally {$null=[Runtime.InteropServices.Marshal]::FinalReleaseComObject($automation)}
}

function Check([bool]$condition,[string]$message) {
 if(-not $condition){throw ('FAILED '+$message)}
 $script:count++;Write-Output ('PASS '+$message)
}
function Test-ShortcutIcons($shell) {
 foreach($shortcut in @($desktop,$menuLink)){
  $location=$shell.CreateShortcut($shortcut).IconLocation
  $iconPath=($location -replace ',\s*-?\d+$','').Trim('"')
  if((Get-FileHash -LiteralPath $iconPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expectedIconHash){return $false}
 }
 return $true
}
function Msi([string[]]$arguments,[string]$log) {
 if($isolated -and $review){
  $review.installer_invoked=$true;$review.last_msi_operation=[string]$arguments[0]
  [IO.File]::WriteAllText((Join-Path $reviewDirectory 'audit.json'),($review|ConvertTo-Json -Depth 30),[Text.UTF8Encoding]::new($false))
 }
 $info=New-Object Diagnostics.ProcessStartInfo
 $info.FileName=Join-Path $env:WINDIR 'System32/msiexec.exe'
 $info.Arguments=($arguments -join ' ')+' /qn /norestart /L*v "'+$log+'"'
 $info.UseShellExecute=$false;$info.WorkingDirectory=$work
 $info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
 $p=[Diagnostics.Process]::Start($info)
 try {
  if(-not $p.WaitForExit(120000)){throw 'MSI operation timed out'}
  if($p.ExitCode -notin @(0,3010)){
   if(Test-Path -LiteralPath $log){Get-Content -LiteralPath $log -Tail 55 | Write-Output}
   throw ('Windows Installer failed: '+$p.ExitCode)
  }
 } finally {$p.Dispose()}
}
function Start-App {
 # This suite exercises a real installation with synthetic household data.
 # Disable provider calls in the disposable data directory before the UI loads.
 $ai=Join-Path $data 'ai'
 $assistantState=Join-Path $ai 'assistant.bin'
 if(-not (Test-Path -LiteralPath $assistantState)){
  $null=New-Item -ItemType Directory -Force -Path $ai
  Add-Type -AssemblyName System.Security
  $plain=[Text.Encoding]::UTF8.GetBytes('{"version":1,"enabled":false,"tests":{},"generation":"","last_attempt":0,"last_hash":"","last_source":"","result":null,"correction":"","profile_override":null,"profile_updated_at":null}')
  [IO.File]::WriteAllBytes($assistantState,[Security.Cryptography.ProtectedData]::Protect($plain,$null,[Security.Cryptography.DataProtectionScope]::CurrentUser))
 }
 $info=New-Object Diagnostics.ProcessStartInfo
 $info.FileName=Join-Path $target '家中物品.exe'
 $info.WorkingDirectory=$target;$info.UseShellExecute=$false
 $offlineAI=Join-Path $data 'ai'
 $null=New-Item -ItemType Directory -Force -Path $offlineAI
 [IO.File]::WriteAllBytes((Join-Path $offlineAI 'ai-defaults-v1.applied'),[byte[]]@(1))
 $info.EnvironmentVariables['HOME_INVENTORY_DATA']=$data
 $script:cookie=New-Object Net.CookieContainer
 $script:app=[Diagnostics.Process]::Start($info)
 for($i=0;$i -lt 250;$i++){
  if($script:app.HasExited){throw 'Installed application exited during startup'}
  $state=Join-Path $data '.launcher-state'
  if(Test-Path -LiteralPath $state){
   $lines=[IO.File]::ReadAllLines($state)
   if($lines.Length -ge 3){
    $script:base='http://127.0.0.1:'+([int]$lines[2])
    try {
     $null=Api '/health'
     $ownerLine=@($lines|Where-Object {$_.StartsWith('owner_token=')})
     if($ownerLine.Count -eq 1){$null=Api '/auth/owner' @{token=$ownerLine[0].Substring(12)}}
     $script:app.Refresh();if($script:app.MainWindowTitle -eq '家中物品'){return}
    }catch{}
   }
  }
  Start-Sleep -Milliseconds 100
 }
 throw 'Installed desktop window did not become ready'
}
function Stop-App {
 if($null -ne $script:app -and -not $script:app.HasExited){
  $null=$script:app.CloseMainWindow()
  if(-not $script:app.WaitForExit(20000)){$script:app.Kill();$script:app.WaitForExit();throw 'Desktop close timed out'}
 }
 if($null -ne $script:app){$script:app.Dispose();$script:app=$null}
}
function Api([string]$path,$body=$null) {
 $request=[Net.HttpWebRequest]::Create($script:base+'/api/v1'+$path)
 $request.Proxy=$null;$request.Timeout=5000;$request.CookieContainer=$script:cookie
 if($null -ne $body){
  $request.Method='POST';$request.ContentType='application/json'
  $bytes=[Text.Encoding]::UTF8.GetBytes(($body|ConvertTo-Json -Depth 40 -Compress))
  $request.ContentLength=$bytes.Length;$s=$request.GetRequestStream()
  try{$s.Write($bytes,0,$bytes.Length)}finally{$s.Dispose()}
 }
 $response=$request.GetResponse()
 try{$reader=New-Object IO.StreamReader($response.GetResponseStream(),[Text.Encoding]::UTF8);try{return ($reader.ReadToEnd()|ConvertFrom-Json)}finally{$reader.Dispose()}}
 finally{$response.Dispose()}
}
try {
 if(-not $isolated -and ((Test-Path -LiteralPath $desktop) -or (Test-Path -LiteralPath $menu) -or (Test-Path 'HKCU:\Software\HomeInventory\Installer'))){
  throw 'Existing household installation or shortcut detected; refusing to replace it during a test'
 }
 $null=New-Item -ItemType Directory -Path $work
 $msi=Join-Path $work '家中物品 安装测试.msi'
 if($isolated){
  $space=[Guid]::NewGuid().ToString('B').ToUpperInvariant()
  $testName='家中物品验收-'+$token.Substring(0,8)
  $registry='Software\HomeInventory\InstallerTest-'+$token
  $desktop=Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) ($testName+'.lnk')
  $menu=Join-Path ([Environment]::GetFolderPath('Programs')) $testName
  $menuLink=Join-Path $menu ($testName+'.lnk')
  if((Test-Path -LiteralPath $desktop) -or (Test-Path -LiteralPath $menu) -or (Test-Path ('HKCU:\'+$registry))){throw 'Fresh isolated test namespace unexpectedly already exists'}
  $sourceLocal=Join-Path $work 'source-current.msi';Copy-Item -LiteralPath $source -Destination $sourceLocal
  $sourceUpgrade=Msi-Property $sourceLocal 'UpgradeCode'
  $productionBaseline=Read-ProductionInstallationBaseline $sourceUpgrade
  $sourceHashes[$source]=(Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
  $audits=@(New-IsolatedMsi $sourceLocal $msi $space $testName $registry);$audits[0].source_delivery=$source
  if($audits[0].source_sha256.ToUpperInvariant() -ne $sourceHashes[$source]){throw 'Local current-source copy differs from original delivery MSI'}
  if($upgradeSource){
   $sourceHashes[$upgradeSource]=(Get-FileHash -LiteralPath $upgradeSource -Algorithm SHA256).Hash
   $isolatedOld=Join-Path $work '家中物品-isolated-older.msi'
   $oldLocal=Join-Path $work 'source-older.msi';Copy-Item -LiteralPath $upgradeSource -Destination $oldLocal
   $audits+=New-IsolatedMsi $oldLocal $isolatedOld $space $testName $registry
   $audits[$audits.Count-1].source_delivery=$upgradeSource
   if($audits[$audits.Count-1].source_sha256.ToUpperInvariant() -ne $sourceHashes[$upgradeSource]){throw 'Local older-source copy differs from original delivery MSI'}
  }
  $proof=Assert-IsolatedMsiPair $audits $space $testName $registry
  $null=New-Item -ItemType Directory -Path $reviewDirectory -Force
  for($n=0;$n -lt $audits.Count;$n++){
   $saved=Join-Path $reviewDirectory ('isolated-'+$n+'.msi')
   Copy-Item -LiteralPath $audits[$n].clone -Destination $saved
   $audits[$n].clone=$saved
  }
  $review=[ordered]@{proof=$proof;production_before=$productionBaseline;payloads=$audits;installer_invoked=$false}
  [IO.File]::WriteAllText((Join-Path $reviewDirectory 'audit.json'),($review|ConvertTo-Json -Depth 30),[Text.UTF8Encoding]::new($false))
  Write-Output ('PASS isolated metadata and unchanged cabinet audit: '+($proof|ConvertTo-Json -Depth 10 -Compress))
  if($prepareOnly){Write-Output 'Preparation only: no msiexec operation was invoked.';return}
 }else{Copy-Item -LiteralPath $source -Destination $msi}
 $installer=New-Object -ComObject WindowsInstaller.Installer
 $database=$installer.OpenDatabase($msi,0)
 $view=$database.OpenView('SELECT `Value` FROM `Property` WHERE `Property` = ''ProductCode''')
 $view.Execute();$record=$view.Fetch();$product=$record.StringData(1);$view.Close()
 $view=$database.OpenView('SELECT `FileName` FROM `File`');$view.Execute();$files=@()
 while($record=$view.Fetch()){$files+=($record.StringData(1) -split '\|')[-1]};$view.Close()
 Check (($files | Where-Object {$_ -match '\.(db|sqlite|xlsx|csv)$'}).Count -eq 0) 'MSI contains program files only, with no personal databases or orders'
 Check ($files -contains 'installed-mode.txt') 'installer includes the separate-user-data mode marker'
 $view=$database.OpenView('SELECT `Icon_`, `IconIndex` FROM `Shortcut`');$null=$view.Execute();$shortcutIcons=@()
 while($record=$view.Fetch()){$shortcutIcons+=($record.StringData(1) -eq 'HomeInventory.ico' -and $record.IntegerData(2) -eq 0)};$view.Close()
 Check ((Msi-Property $msi 'ARPPRODUCTICON') -eq 'HomeInventory.ico' -and $shortcutIcons.Count -eq 2 -and @($shortcutIcons|Where-Object {-not $_}).Count -eq 0) 'MSI assigns the shared icon to both shortcuts and the installed-program entry'
 foreach($com in @($view,$database,$installer)){
  if($null -ne $com -and [Runtime.InteropServices.Marshal]::IsComObject($com)){$null=[Runtime.InteropServices.Marshal]::FinalReleaseComObject($com)}
 }
 $view=$null;$record=$null;$database=$null;$installer=$null
 [GC]::Collect();[GC]::WaitForPendingFinalizers()
 # Check MSI registrations as well as shortcuts: a real user's installation
 # remains protected even if they deleted its shortcuts or installer marker.
 if((Product-State $product) -ge 0){throw 'The product under test is already registered; refusing to replace a real installation'}
 $upgradeCode=Msi-Property $msi 'UpgradeCode'
 $relatedInstaller=New-Object -ComObject WindowsInstaller.Installer
 try{
  foreach($related in @($relatedInstaller.RelatedProducts($upgradeCode))){
   if($related -and ($relatedInstaller.ProductState([string]$related)) -ge 0){throw 'A related household version is already registered; refusing to upgrade it during a test'}
  }
 }finally{$null=[Runtime.InteropServices.Marshal]::FinalReleaseComObject($relatedInstaller)}
 $properties=@('INSTALLFOLDER="'+$target+'"')
 Msi (@('/i',('"'+$msi+'"'))+$properties) (Join-Path $work 'install.log')
 $installedProduct=$product
 $testInstalledHere=$true
 Check (Test-Path -LiteralPath (Join-Path $target '家中物品.exe')) 'MSI installs the standalone application in the selected directory'
 Check ((Test-Path -LiteralPath $desktop) -and (Test-Path -LiteralPath $menuLink)) 'desktop and Start-menu shortcuts are installed'
 $shell=New-Object -ComObject WScript.Shell
 Check ($shell.CreateShortcut($desktop).TargetPath -eq (Join-Path $target '家中物品.exe')) 'desktop shortcut points to the installed EXE'
 Check (Test-ShortcutIcons $shell) 'installed desktop and Start-menu shortcuts use the exact shared ICO'
 $iconInstaller=New-Object -ComObject WindowsInstaller.Installer
 try{$displayIcon=[Environment]::ExpandEnvironmentVariables([string]$iconInstaller.ProductInfo($product,'ProductIcon'))}
 finally{$null=[Runtime.InteropServices.Marshal]::FinalReleaseComObject($iconInstaller)}
 $displayIconPath=($displayIcon -replace ',\s*-?\d+$','').Trim('"')
 Check ((Get-FileHash -LiteralPath $displayIconPath -Algorithm SHA256).Hash.ToLowerInvariant() -eq $expectedIconHash) 'Windows installed-program entry uses the exact shared ICO'
 $manifest=Get-Content -LiteralPath (Join-Path $target 'package-manifest.json') -Raw -Encoding UTF8|ConvertFrom-Json
 foreach($file in $manifest.files.PSObject.Properties){
  $hash=(Get-FileHash -LiteralPath (Join-Path $target $file.Name) -Algorithm SHA256).Hash.ToLowerInvariant()
  if($hash -ne $file.Value){throw ('Installed file checksum mismatch: '+$file.Name)}
 }
 Check ($manifest.distribution -eq 'per-user-msi') 'all installed payload files match their manifest checksums'
 Start-App
 Check ($app.MainWindowHandle -ne [IntPtr]::Zero) 'installed EXE opens a real independent application window'
 Check (@((Api '/state').items).Count -eq 0) 'fresh installation starts without fabricated inventory'
 $null=Api '/items' @{name='安装测试旅行杯';quantity=2;unit='个'}
 Check (@((Api '/state').items)[0].name -eq '安装测试旅行杯') 'installed application saves Unicode household data'
 Check ((Test-Path -LiteralPath (Join-Path $data 'household.db')) -and -not (Test-Path -LiteralPath (Join-Path $target 'data/household.db'))) 'household data is stored outside the application installation'
 Stop-App
 $before=(Get-FileHash -LiteralPath (Join-Path $data 'household.db') -Algorithm SHA256).Hash
 Msi (@('/fa',('"'+$msi+'"'))+$properties) (Join-Path $work 'repair.log')
 Check ((Get-FileHash -LiteralPath (Join-Path $data 'household.db') -Algorithm SHA256).Hash -eq $before) 'repair or reinstallation leaves the existing household database unchanged'
 Start-App
 Check (@((Api '/state').items)[0].name -eq '安装测试旅行杯') 'household inventory is usable after reinstalling program files'
 Stop-App
 Msi @('/x',$product) (Join-Path $work 'uninstall.log')
 $installedProduct=''
 Check (-not (Test-Path -LiteralPath (Join-Path $target '家中物品.exe'))) 'uninstall removes the installed program'
 Check (-not (Test-Path -LiteralPath $desktop) -and -not (Test-Path -LiteralPath $menuLink)) 'uninstall removes desktop and Start-menu shortcuts'
 Check ((Test-Path -LiteralPath (Join-Path $data 'household.db')) -and (Get-FileHash -LiteralPath (Join-Path $data 'household.db') -Algorithm SHA256).Hash -eq $before) 'uninstall preserves household data'
 # Reinstall the same package and prove that the preserved data is picked up again.
 Msi (@('/i',('"'+$msi+'"'))+$properties) (Join-Path $work 'reinstall.log')
 $installedProduct=$product
 Start-App
 Check (@((Api '/state').items)[0].quantity -eq 2) 'installing again can continue using the preserved household inventory'
 Stop-App
 Msi @('/x',$product) (Join-Path $work 'final-uninstall.log')
 $installedProduct=''
 if($upgradeSource){
  $old=Join-Path $work '家中物品-older.msi'
  Copy-Item -LiteralPath $(if($isolated){$isolatedOld}else{$upgradeSource}) -Destination $old
  $oldVersion=Msi-Property $old 'ProductVersion'
  $newVersion=Msi-Property $msi 'ProductVersion'
  $oldProduct=Msi-Property $old 'ProductCode'
  if([version]$oldVersion -ge [version]$newVersion){throw 'Upgrade source must be older than the installer under test'}
  if((Product-State $oldProduct) -eq 5){throw 'Older product is already installed outside this test; refusing to replace it'}
  Msi (@('/i',('"'+$old+'"'))+$properties) (Join-Path $work 'old-install.log')
  $installedProduct=$oldProduct
  # Only this GUID-local fixture is reset. The actual older runtime owns its
  # schema, which can differ from the format of its exported backup.
  if([IO.Path]::GetFullPath([IO.Path]::GetDirectoryName($data)) -ne [IO.Path]::GetFullPath($work) -or [IO.Path]::GetFileName($data) -ne '家庭测试数据'){
   throw 'Legacy fixture data is outside the owned installer test directory'
  }
  foreach($ownedDatabase in @('household.db','household.db-wal','household.db-shm','household.db-journal')){
   $ownedPath=Join-Path $data $ownedDatabase
   if(Test-Path -LiteralPath $ownedPath){Remove-Item -LiteralPath $ownedPath -Force}
  }
  $legacyScript=Join-Path $work 'prepare-legacy-schema.php'
  $legacyPhp='<?php require $argv[1]; $store=new Household\Store(getenv("HOME_INVENTORY_DATA"));$item=$store->saveItem(["name"=>"安装测试旅行杯","quantity"=>2,"unit"=>"个","note"=>"schema4补丁升级保留","tags"=>["合成测试"]])["id"];$list=$store->saveList(["name"=>"原有出门清单","note"=>"关联及勾选保留"])["id"];$entry=$store->saveListEntry($list,["item_id"=>$item,"title"=>"旧关联项目","quantity"=>2.5])["id"];$store->toggleEntry($entry,["checked"=>true]);$store->saveReminder(["name"=>"原有事项","due_date"=>"2028-02-29","reminder_time"=>"18:45"]);$store->savePhoto($item,["mime"=>"image/jpeg","data"=>"/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAIAAwDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDgaKKKg8I//9k="]);echo $store->db->query("PRAGMA user_version")->fetchColumn();'
  [IO.File]::WriteAllText($legacyScript,$legacyPhp,[Text.UTF8Encoding]::new($false))
  $legacyInfo=New-Object Diagnostics.ProcessStartInfo
  $legacyInfo.FileName=Join-Path $target 'runtime/php/php.exe'
  $legacyInfo.Arguments='-c "'+(Join-Path $target 'runtime/php/php.ini')+'" "'+$legacyScript+'" "'+(Join-Path $target 'app/server/Store.php')+'"'
  $legacyInfo.WorkingDirectory=Join-Path $target 'runtime/php'
  $legacyInfo.UseShellExecute=$false;$legacyInfo.CreateNoWindow=$true
  $legacyInfo.RedirectStandardOutput=$true;$legacyInfo.RedirectStandardError=$true
  $legacyInfo.EnvironmentVariables['HOME_INVENTORY_DATA']=$data
  $legacyProcess=[Diagnostics.Process]::Start($legacyInfo)
  try{
   if(-not $legacyProcess.WaitForExit(30000)){throw 'Legacy schema fixture preparation timed out'}
   $legacyOutput=$legacyProcess.StandardOutput.ReadToEnd().Trim([char]0xFEFF).Trim()
   if($legacyProcess.ExitCode -ne 0){throw $legacyProcess.StandardError.ReadToEnd()}
   Check (@('4','5') -contains $legacyOutput) ('the actual older package runtime created the upgrade fixture with schema '+$legacyOutput)
  }finally{$legacyProcess.Dispose()}
  Start-App
  Check (@((Api '/state').items)[0].quantity -eq 2) ('the actual v'+$oldVersion+' installer can read the retained synthetic household data')
  $previousSnapshot=Api '/backup'
  $upgradeFamily=($previousSnapshot.data|ConvertTo-Json -Depth 100 -Compress)
  Stop-App
  $upgradeHash=(Get-FileHash -LiteralPath (Join-Path $data 'household.db') -Algorithm SHA256).Hash
  Msi (@('/i',('"'+$msi+'"'))+$properties) (Join-Path $work 'major-upgrade.log')
  $installedProduct=$product
  $upgraded=Get-Content -LiteralPath (Join-Path $target 'package-manifest.json') -Raw -Encoding UTF8|ConvertFrom-Json
  Check ($upgraded.version -eq $newVersion -and (Product-State $oldProduct) -ne 5 -and (Product-State $product) -eq 5) ('major upgrade replaces the v'+$oldVersion+' product with v'+$newVersion)
  Check (Test-ShortcutIcons $shell) 'upgraded shortcuts use the new shared ICO'
  Check ((Get-FileHash -LiteralPath (Join-Path $data 'household.db') -Algorithm SHA256).Hash -eq $upgradeHash) 'major upgrade preserves the existing household database byte-for-byte'
  Start-App
  Check (@((Api '/state').items)[0].name -eq '安装测试旅行杯' -and @((Api '/state').items)[0].quantity -eq 2) 'the upgraded independent window continues using the preserved household inventory'
  $upgradedSnapshot=Api '/backup'
  Check (($upgradedSnapshot.data|ConvertTo-Json -Depth 100 -Compress) -ceq $upgradeFamily) 'patch upgrade preserves every household table and column without migration'
  Check ($upgradedSnapshot.version -eq $previousSnapshot.version -and @($upgradedSnapshot.data.item_photos).Count -eq 1) 'patch upgrade retains the previous backup format and the existing photograph'
  Stop-App
  $upgradedHash=(Get-FileHash -LiteralPath (Join-Path $data 'household.db') -Algorithm SHA256).Hash
  Msi @('/x',$product) (Join-Path $work 'upgrade-uninstall.log')
  $installedProduct=''
  Check ((Get-FileHash -LiteralPath (Join-Path $data 'household.db') -Algorithm SHA256).Hash -eq $upgradedHash) 'uninstall after major upgrade still preserves household data'
 }
 Write-Output ($script:count.ToString()+' installer lifecycle checks passed; only disposable synthetic data was used.')
 if($isolated){$review.installer_invoked=$true;$review.checks=$script:count}
} finally {
 if($null -ne $app -and -not $app.HasExited){$app.Kill();$app.WaitForExit()}
 if($installedProduct){Msi @('/x',$installedProduct) (Join-Path $work 'cleanup-uninstall.log');$installedProduct=''}
 if($isolated -and $review -and $review.installer_invoked){
  foreach($ownedProduct in $review.proof.product_codes){
   if((Product-State $ownedProduct) -ge 0){Msi @('/x',$ownedProduct) (Join-Path $work ('cleanup-owned-'+$ownedProduct.Trim('{}')+'.log'))}
  }
 }
 if(-not $installedProduct -and (Test-Path -LiteralPath $work)){
  $full=[IO.Path]::GetFullPath($work)
  if(([IO.Path]::GetDirectoryName($full) -eq $tempParent) -and ([IO.Path]::GetFileName($full) -match '^HomeInventory-InstallerSmoke-[a-f0-9]{32}$')){
   if($isolated){Get-ChildItem -LiteralPath $work -Filter '*.log' -File|ForEach-Object {Copy-Item -LiteralPath $_.FullName -Destination $reviewDirectory}}
   if($testInstalledHere -and (Test-Path ('HKCU:\'+$registry))){
    $location=[string](Get-ItemProperty -LiteralPath ('HKCU:\'+$registry)).InstallLocation
    if(!$location -or $location.TrimEnd('\') -eq $target.TrimEnd('\')){Remove-Item -LiteralPath ('HKCU:\'+$registry) -Recurse -Force}
   }
   Remove-Item -LiteralPath $full -Recurse -Force
  }
 }
 if($isolated -and $productionBaseline){
  foreach($original in $sourceHashes.Keys){if((Get-FileHash -LiteralPath $original -Algorithm SHA256).Hash -ne $sourceHashes[$original]){throw 'Original delivery MSI changed; no automatic repair will be attempted'}}
  $productionAfter=Read-ProductionInstallationBaseline $sourceUpgrade
  if(($productionAfter|ConvertTo-Json -Depth 20 -Compress) -cne ($productionBaseline|ConvertTo-Json -Depth 20 -Compress)){throw 'Production installation baseline changed; no automatic repair will be attempted'}
  if($review){$review.production_after=$productionAfter;$review.production_unchanged=$true;[IO.File]::WriteAllText((Join-Path $reviewDirectory 'audit.json'),($review|ConvertTo-Json -Depth 30),[Text.UTF8Encoding]::new($false))}
  Write-Output 'PASS real production registration, shortcuts, manifest program files and default household database unchanged.'
 }
}
"""


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('msi', nargs='?', type=Path, default=ROOT/'dist/家中物品-安装包-Windows-x64-v1.8.0.msi')
    parser.add_argument('--upgrade-from', type=Path, help='Also verify a real upgrade from this older MSI (normally v1.7.0)')
    parser.add_argument('--isolated',action='store_true',help='Exercise identical payloads using isolated product/component/registry/shortcut identities')
    parser.add_argument('--prepare-isolated-only',action='store_true',help='Prepare and audit isolated copies for review; never invoke msiexec')
    parser.add_argument('--review-directory',type=Path,default=ROOT/'.release/installer-isolation',help='Save isolated payload proofs and installation logs here')
    args=parser.parse_args()
    if not args.msi.is_file():
        parser.error('先生成 MSI 安装包')
    windows=subprocess.check_output(['wslpath','-w',str(args.msi.resolve())],text=True).strip()
    old=''
    if args.upgrade_from:
        if not args.upgrade_from.is_file():parser.error('找不到旧版 MSI')
        old=subprocess.check_output(['wslpath','-w',str(args.upgrade_from.resolve())],text=True).strip()
    script=SCRIPT.replace('__MSI__',windows.replace("'","''")).replace('__UPGRADE_MSI__',old.replace("'","''"))
    script=script.replace('__ICON_SHA256__',hashlib.sha256((ROOT/'desktop/windows/app.ico').read_bytes()).hexdigest())
    review=args.review_directory.resolve();review.mkdir(parents=True,exist_ok=True)
    review_windows=subprocess.check_output(['wslpath','-w',str(review.resolve())],text=True).strip()
    script=script.replace('__ISOLATED__','$true' if args.isolated or args.prepare_isolated_only else '$false')
    script=script.replace('__PREPARE_ONLY__','$true' if args.prepare_isolated_only else '$false')
    script=script.replace('__REVIEW_DIRECTORY__',review_windows.replace("'","''"))
    script=script.replace('__ISOLATION_HELPERS__',(ROOT/'test/msi_isolation.ps1').read_text())
    entry="[Console]::InputEncoding=New-Object Text.UTF8Encoding($false); [Console]::OutputEncoding=New-Object Text.UTF8Encoding($false); try { & ([ScriptBlock]::Create([Console]::In.ReadToEnd())) } catch { [Console]::Error.WriteLine($_.Exception.ToString()); exit 1 }"
    command=base64.b64encode(entry.encode('utf-16le')).decode()
    result=subprocess.run([POWERSHELL,'-NoProfile','-NonInteractive','-EncodedCommand',command],input=script.encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=480)
    print(result.stdout.decode('utf-8',errors='replace'),end='')
    if result.returncode:
        print(result.stderr.decode('utf-8',errors='replace'))
        raise SystemExit(result.returncode)


if __name__=='__main__':
    main()
