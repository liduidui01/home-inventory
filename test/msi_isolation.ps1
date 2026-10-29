# Test-only MSI metadata isolation. No installer is launched by these helpers.
# Every writable namespace must be unique before Windows Installer can run.
function Release-IsolationCom($value) {
 if($null -ne $value -and [Runtime.InteropServices.Marshal]::IsComObject($value)){
  $null=[Runtime.InteropServices.Marshal]::FinalReleaseComObject($value)
 }
}
function Read-IsolationRows($database,[string]$table,[string[]]$columns) {
 $tick=[char]96;$view=$null;$record=$null;$result=New-Object Collections.ArrayList
 try{
  $names=@($columns|ForEach-Object {$tick+$_+$tick}) -join ','
  $view=$database.OpenView('SELECT '+$names+' FROM '+$tick+$table+$tick)
  $null=$view.Execute()
  while($record=$view.Fetch()){
   $row=[ordered]@{}
   for($i=0;$i -lt $columns.Count;$i++){$row[$columns[$i]]=[string]$record.StringData($i+1)}
   $null=$result.Add([pscustomobject]$row)
   Release-IsolationCom $record;$record=$null
  }
  return $result.ToArray()
 }finally{Release-IsolationCom $record;Release-IsolationCom $view}
}
function Invoke-IsolationSql($database,[string]$sql) {
 $view=$null
 try{$view=$database.OpenView($sql);$null=$view.Execute()}catch{throw ('Isolation metadata command failed: '+$sql+'; '+$_.Exception.Message)}finally{Release-IsolationCom $view}
}
function Quote-IsolationSql([string]$value) {return "'"+$value.Replace("'","''")+"'"}
function Set-IsolationCell($database,[string]$table,[string]$column,[string]$keyColumn,[string]$key,[string]$value) {
 $tick=[char]96
 Invoke-IsolationSql $database ('UPDATE '+$tick+$table+$tick+' SET '+$tick+$column+$tick+' = '+(Quote-IsolationSql $value)+' WHERE '+$tick+$keyColumn+$tick+' = '+(Quote-IsolationSql $key))
}
function Initialize-IsolationNative {
 if('HomeInventoryMsiIsolation' -as [type]){return}
 Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
public static class HomeInventoryMsiIsolation {
 [DllImport("msi.dll",CharSet=CharSet.Unicode)] static extern uint MsiOpenDatabase(string path,IntPtr persist,out uint handle);
 [DllImport("msi.dll",CharSet=CharSet.Unicode)] static extern uint MsiDatabaseOpenView(uint database,string query,out uint view);
 [DllImport("msi.dll")] static extern uint MsiViewExecute(uint view,uint record);
 [DllImport("msi.dll")] static extern uint MsiViewFetch(uint view,out uint record);
 [DllImport("msi.dll")] static extern uint MsiRecordReadStream(uint record,uint field,[Out] byte[] buffer,ref uint count);
 [DllImport("msi.dll")] static extern uint MsiCloseHandle(uint handle);
 [DllImport("msi.dll",CharSet=CharSet.Unicode)] static extern uint MsiGetSummaryInformation(uint database,string path,uint count,out uint summary);
 [DllImport("msi.dll",CharSet=CharSet.Unicode)] static extern uint MsiSummaryInfoSetProperty(uint summary,uint property,uint type,int integer,IntPtr time,string value);
 [DllImport("msi.dll")] static extern uint MsiSummaryInfoPersist(uint summary);
 static void Ensure(uint result){if(result!=0)throw new IOException("Windows Installer metadata operation failed: "+result);}
 public static string ComponentGuid(string space,string original){
  using(var hash=SHA256.Create()){
   byte[] digest=hash.ComputeHash(Encoding.UTF8.GetBytes(space.ToUpperInvariant()+"|"+original.ToUpperInvariant()));
   byte[] bytes=new byte[16];Array.Copy(digest,bytes,16);bytes[7]=(byte)((bytes[7]&15)|80);bytes[8]=(byte)((bytes[8]&63)|128);
   return new Guid(bytes).ToString("B").ToUpperInvariant();
  }
 }
 public static void SetPackageCode(string path,string code){
  uint summary=0;try{Ensure(MsiGetSummaryInformation(0,path,1,out summary));Ensure(MsiSummaryInfoSetProperty(summary,9,30,0,IntPtr.Zero,code));Ensure(MsiSummaryInfoPersist(summary));}
  finally{if(summary!=0)MsiCloseHandle(summary);}
 }
 public static string CabinetHash(string path,string cabinet){
  uint db=0,view=0,record=0;
  try{
   Ensure(MsiOpenDatabase(path,IntPtr.Zero,out db));
   Ensure(MsiDatabaseOpenView(db,"SELECT `Data` FROM `_Streams` WHERE `Name` = '"+cabinet.Replace("'","''")+"'",out view));
   Ensure(MsiViewExecute(view,0));Ensure(MsiViewFetch(view,out record));
   using(var hash=SHA256.Create()){
    byte[] buffer=new byte[65536];uint length;
    do{length=(uint)buffer.Length;Ensure(MsiRecordReadStream(record,1,buffer,ref length));if(length>0)hash.TransformBlock(buffer,0,(int)length,buffer,0);}while(length>0);
    hash.TransformFinalBlock(new byte[0],0,0);return BitConverter.ToString(hash.Hash).Replace("-","").ToLowerInvariant();
   }
  }finally{if(record!=0)MsiCloseHandle(record);if(view!=0)MsiCloseHandle(view);if(db!=0)MsiCloseHandle(db);}
 }
}
'@
}
function Read-IsolationMetadata([string]$file) {
 $automation=$null;$database=$null;$summary=$null
 try{
  $automation=New-Object -ComObject WindowsInstaller.Installer;$database=$automation.OpenDatabase($file,0)
  $properties=@{};foreach($row in (Read-IsolationRows $database 'Property' @('Property','Value'))){$properties[$row.Property]=$row.Value}
  $summary=$database.SummaryInformation(0);$packageCode=[string]$summary.Property(9)
  $tables=@((Read-IsolationRows $database '_Tables' @('Name'))|ForEach-Object {$_.Name})
  $metadata=[ordered]@{
   product=$properties['ProductCode'];upgrade=$properties['UpgradeCode'];package=$packageCode;name=$properties['ProductName'];registryProperty=$properties['APP_REGISTRY_KEY'];
   components=@(Read-IsolationRows $database 'Component' @('Component','ComponentId','Directory_','KeyPath'))
   registry=@(Read-IsolationRows $database 'Registry' @('Registry','Root','Key','Name','Value'))
   regLocators=@(Read-IsolationRows $database 'RegLocator' @('Signature_','Root','Key','Name','Type'))
   shortcuts=@(Read-IsolationRows $database 'Shortcut' @('Shortcut','Directory_','Name','Component_','Target'))
   directories=@(Read-IsolationRows $database 'Directory' @('Directory','Directory_Parent','DefaultDir'))
   upgrades=@(Read-IsolationRows $database 'Upgrade' @('UpgradeCode','VersionMin','VersionMax','Language','Attributes','Remove','ActionProperty'))
   removeFiles=@(Read-IsolationRows $database 'RemoveFile' @('FileKey','Component_','FileName','DirProperty','InstallMode'))
   createFolders=@()
   files=@(Read-IsolationRows $database 'File' @('File','Component_','FileName','FileSize','Version','Language','Attributes','Sequence'))
   media=@(Read-IsolationRows $database 'Media' @('DiskId','LastSequence','Cabinet'))
   customActions=@(Read-IsolationRows $database 'CustomAction' @('Action','Type','Source','Target'))
   extraWriteTables=[ordered]@{}
  }
  if($tables -contains 'CreateFolder'){$metadata.createFolders=@(Read-IsolationRows $database 'CreateFolder' @('Directory_','Component_'))}
  foreach($table in @('ServiceInstall','ServiceControl','MsiServiceConfig','MsiServiceConfigFailureActions','Environment','IniFile','RemoveIniFile','MoveFile','DuplicateFile','RemoveRegistry','AppId','Class','ProgId','TypeLib','Extension','MIME','SelfReg','Font','ODBCDataSource','ODBCDriver','ODBCTranslator','LockPermissions','MsiLockPermissionsEx','ShortcutProperty','IsolatedComponent','Complus')){
   if($tables -contains $table){
    # These tables are absent in this app. Refuse a newly added subsystem until
    # its targets receive a separate isolation design and review.
    $tick=[char]96;$view=$database.OpenView('SELECT * FROM '+$tick+$table+$tick)
    try{$null=$view.Execute();$record=$view.Fetch();if($record){Release-IsolationCom $record;throw ('Unexpected writable MSI subsystem requires review: '+$table)}}finally{Release-IsolationCom $view}
   }
   $metadata.extraWriteTables[$table]='absent or empty'
  }
  return [pscustomobject]$metadata
 }finally{Release-IsolationCom $summary;Release-IsolationCom $database;Release-IsolationCom $automation}
}
function New-IsolatedMsi([string]$original,[string]$destination,[string]$space,[string]$name,[string]$registryKey) {
 Initialize-IsolationNative
 $before=Read-IsolationMetadata $original
 Copy-Item -LiteralPath $original -Destination $destination
 $product=[Guid]::NewGuid().ToString('B').ToUpperInvariant();$package=[Guid]::NewGuid().ToString('B').ToUpperInvariant()
 $suffix=$space.Replace('{','').Replace('}','').Replace('-','').Substring(0,8)
 $automation=$null;$database=$null
 try{
  $automation=New-Object -ComObject WindowsInstaller.Installer;$database=$automation.OpenDatabase($destination,1)
  foreach($pair in @(@('ProductCode',$product),@('UpgradeCode',$space),@('ProductName',$name),@('APP_REGISTRY_KEY',$registryKey))){Set-IsolationCell $database 'Property' 'Value' 'Property' $pair[0] $pair[1]}
  foreach($row in $before.components){
   if(!$row.ComponentId){throw 'Isolation requires a registered GUID for every component'}
   Set-IsolationCell $database 'Component' 'ComponentId' 'Component' $row.Component ([HomeInventoryMsiIsolation]::ComponentGuid($space,$row.ComponentId))
  }
  foreach($row in $before.registry){
   if($row.Root -ne '1'){throw ('Unexpected writable registry root: '+$row.Root)}
   if($row.Key -eq 'Software\HomeInventory\Installer'){Set-IsolationCell $database 'Registry' 'Key' 'Registry' $row.Registry $registryKey}
   elseif($row.Key -ne '[APP_REGISTRY_KEY]' -and !$row.Key.StartsWith('[APP_REGISTRY_KEY]\')){throw ('Unexpected writable registry target: '+$row.Key)}
  }
  foreach($row in $before.regLocators){if($row.Key -eq 'Software\HomeInventory\Installer'){Set-IsolationCell $database 'RegLocator' 'Key' 'Signature_' $row.Signature_ $registryKey}}
  foreach($row in $before.shortcuts){Set-IsolationCell $database 'Shortcut' 'Name' 'Shortcut' $row.Shortcut ('H'+$suffix.Substring(0,6)+'|'+$name)}
  Set-IsolationCell $database 'Directory' 'DefaultDir' 'Directory' 'ApplicationProgramsFolder' ('HIM'+$suffix.Substring(0,5)+'|'+$name)
  Set-IsolationCell $database 'Directory' 'DefaultDir' 'Directory' 'INSTALLFOLDER' ('HIT'+$suffix.Substring(0,5)+'|HomeInventoryTest-'+$suffix)
  foreach($row in $before.upgrades){
   if($row.UpgradeCode -ne $before.upgrade){throw 'Unexpected second upgrade family in source MSI'}
  }
  # UpgradeCode is part of a primary key; MSI SQL cannot UPDATE it in place.
  Invoke-IsolationSql $database 'DELETE FROM `Upgrade`'
  foreach($row in $before.upgrades){
   $values=@((Quote-IsolationSql $space))
   foreach($column in @('VersionMin','VersionMax','Language')){$values+=if($row.$column){Quote-IsolationSql $row.$column}else{'NULL'}}
   $values+=([int]$row.Attributes).ToString()
   $values+=if($row.Remove){Quote-IsolationSql $row.Remove}else{'NULL'}
   $values+=(Quote-IsolationSql $row.ActionProperty)
   Invoke-IsolationSql $database ('INSERT INTO `Upgrade` (`UpgradeCode`,`VersionMin`,`VersionMax`,`Language`,`Attributes`,`Remove`,`ActionProperty`) VALUES ('+($values -join ',')+')')
  }
  foreach($row in $before.removeFiles){
   if($row.DirProperty -eq 'ProgramsFolder'){
    if($row.FileKey -ne 'RemoveEmptyProgramsParent' -or $row.FileName){throw 'Unexpected shared-directory removal action'}
    Invoke-IsolationSql $database ('DELETE FROM `RemoveFile` WHERE `FileKey` = '+(Quote-IsolationSql $row.FileKey))
   }
  }
  $null=$database.Commit()
 }finally{Release-IsolationCom $database;Release-IsolationCom $automation}
 [HomeInventoryMsiIsolation]::SetPackageCode($destination,$package)
 $after=Read-IsolationMetadata $destination
 $cabinets=@()
 foreach($media in $before.media){
  if(!$media.Cabinet.StartsWith('#')){throw 'Isolation expects embedded cabinets only'}
  $cabinet=$media.Cabinet.Substring(1);$originalHash=[HomeInventoryMsiIsolation]::CabinetHash($original,$cabinet);$cloneHash=[HomeInventoryMsiIsolation]::CabinetHash($destination,$cabinet)
  if($originalHash -ne $cloneHash){throw 'Embedded payload changed while isolating MSI identity'}
  $cabinets+=@{name=$cabinet;sha256=$originalHash;unchanged=$true}
 }
 if(($before.files|ConvertTo-Json -Depth 10 -Compress) -cne ($after.files|ConvertTo-Json -Depth 10 -Compress)){throw 'File payload table changed during isolation'}
 return [pscustomobject]@{original=$original;source_delivery=$original;clone=$destination;source_sha256=(Get-FileHash -LiteralPath $original -Algorithm SHA256).Hash.ToLowerInvariant();clone_sha256=(Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant();before=$before;after=$after;cabinets=$cabinets}
}
function Test-IsolationOwnedDirectory($directories,[string]$id) {
 $seen=@{}
 while($id){
  if($id -in @('INSTALLFOLDER','ApplicationProgramsFolder')){return $true}
  if($seen.ContainsKey($id)){throw 'Cycle in MSI directory ancestry'}
  $seen[$id]=$true;$row=@($directories|Where-Object {$_.Directory -eq $id})
  if($row.Count -ne 1){return $false}
  $id=$row[0].Directory_Parent
 }
 return $false
}
function Assert-IsolatedMsiPair($audits,[string]$space,[string]$name,[string]$registryKey) {
 $production=@{};$testProducts=@{};$testPackages=@{};$mapped=@{}
 foreach($audit in $audits){
  foreach($id in @($audit.before.product,$audit.before.upgrade,$audit.before.package)+@($audit.before.components|ForEach-Object {$_.ComponentId})){if($id){$production[$id.ToUpperInvariant()]=$true}}
 }
 $automation=New-Object -ComObject WindowsInstaller.Installer
 try{
  foreach($audit in $audits){
   $m=$audit.after
   foreach($id in @($m.product,$m.upgrade,$m.package)+@($m.components|ForEach-Object {$_.ComponentId})){if($production.ContainsKey($id.ToUpperInvariant())){throw 'Test MSI identity overlaps source or production identity'}}
   if($m.upgrade -ne $space -or $m.name -ne $name -or $m.registryProperty -ne $registryKey){throw 'Test product properties are not isolated'}
   if($testProducts.ContainsKey($m.product)-or $testPackages.ContainsKey($m.package)){throw 'Each test package must have a unique product and package code'}
   $testProducts[$m.product]=$true;$testPackages[$m.package]=$true
   if($automation.ProductState($m.product) -ge 0){throw 'Test product code is unexpectedly registered'}
   foreach($component in $m.components){
    $expected=[HomeInventoryMsiIsolation]::ComponentGuid($space,($audit.before.components|Where-Object {$_.Component -eq $component.Component})[0].ComponentId)
    if($component.ComponentId -ne $expected){throw 'Test component GUID is not deterministically namespaced'}
    if(!$mapped.ContainsKey($component.ComponentId)){
     try{$clients=@($automation.ComponentClients($component.ComponentId))}
     catch{if(($_.Exception.HResult -band 65535) -ne 1607){throw};$clients=@()} # ERROR_UNKNOWN_COMPONENT
     if($clients.Count -ne 0){throw 'Test component unexpectedly has an installed client'}
     $mapped[$component.ComponentId]=$true
    }
   }
   foreach($row in $m.registry){
    $expanded=$row.Key.Replace('[APP_REGISTRY_KEY]',$registryKey)
    if($row.Root -ne '1' -or ($expanded -ne $registryKey -and !$expanded.StartsWith($registryKey+'\'))){throw 'Test registry writes leave the isolated key'}
   }
   if(@($m.regLocators|Where-Object {$_.Key -eq 'Software\HomeInventory\Installer'}).Count){throw 'Test package still searches production install location'}
   if(@($m.shortcuts|Where-Object {($_.Name -split '\|')[-1] -ne $name -or $_.Directory_ -notin @('DesktopFolder','ApplicationProgramsFolder')}).Count){throw 'Test shortcut name or location is not isolated'}
   $menu=($m.directories|Where-Object {$_.Directory -eq 'ApplicationProgramsFolder'})[0]
   $install=($m.directories|Where-Object {$_.Directory -eq 'INSTALLFOLDER'})[0]
   if(($menu.DefaultDir -split '\|')[-1] -ne $name -or $install.DefaultDir -notmatch 'HomeInventoryTest-'){throw 'Test default directories overlap production'}
   if(@($m.upgrades|Where-Object {$_.UpgradeCode -ne $space}).Count){throw 'Test upgrade search leaves the test family'}
   foreach($row in $m.removeFiles){if(!(Test-IsolationOwnedDirectory $m.directories $row.DirProperty)){throw 'Test package removes a shared folder'}}
   foreach($row in $m.createFolders){if(!(Test-IsolationOwnedDirectory $m.directories $row.Directory_)){throw 'Test package creates a shared folder'}}
   if((Get-FileHash -LiteralPath $audit.original -Algorithm SHA256).Hash.ToLowerInvariant() -ne $audit.source_sha256){throw 'Original MSI changed during preparation'}
  }
  if(@($automation.RelatedProducts($space)).Count -ne 0){throw 'Isolated upgrade family unexpectedly exists'}
 }finally{Release-IsolationCom $automation}
 return [pscustomobject]@{passed=$true;test_upgrade=$space;test_name=$name;test_registry=$registryKey;product_codes=@($testProducts.Keys);package_codes=@($testPackages.Keys);component_count=$mapped.Count;source_identities_disjoint=$true;no_registered_test_components=$true;embedded_cabinets_unchanged=$true}
}
function Read-ProductionInstallationBaseline([string]$upgradeCode) {
 $automation=New-Object -ComObject WindowsInstaller.Installer;$products=@()
 try{
  foreach($code in @($automation.RelatedProducts($upgradeCode))){
   if($code){$products+=[pscustomobject]@{code=[string]$code;state=$automation.ProductState([string]$code);version=[string]$automation.ProductInfo([string]$code,'VersionString')}}
  }
 }finally{Release-IsolationCom $automation}
 $paths=@(
  (Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) '家中物品.lnk'),
  (Join-Path ([Environment]::GetFolderPath('Programs')) '家中物品/家中物品.lnk')
 )
 $links=@();$programs=@();$programRoots=@{};$shell=$null
 try{
  $shell=New-Object -ComObject WScript.Shell
  foreach($path in $paths){
   $entry=[ordered]@{path=$path;exists=(Test-Path -LiteralPath $path)}
   if($entry.exists){
    $entry.sha256=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
    $shortcut=$shell.CreateShortcut($path)
    try{$entry.target=[string]$shortcut.TargetPath}finally{Release-IsolationCom $shortcut}
    if(Test-Path -LiteralPath $entry.target){$programRoots[[IO.Path]::GetDirectoryName($entry.target)]=$true}
   }
   $links+=[pscustomobject]$entry
  }
 }finally{Release-IsolationCom $shell}
 foreach($root in $programRoots.Keys){
  $manifestPath=Join-Path $root 'package-manifest.json'
  if(!(Test-Path -LiteralPath $manifestPath)){throw 'Cannot audit production program files without its manifest'}
  $manifest=Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8|ConvertFrom-Json
  $base=[IO.Path]::GetFullPath($root).TrimEnd('\')+'\'
  foreach($name in @('package-manifest.json')+@($manifest.files.PSObject.Properties|ForEach-Object {$_.Name})){
   $file=[IO.Path]::GetFullPath((Join-Path $base $name))
   if(!$file.StartsWith($base,[StringComparison]::OrdinalIgnoreCase)){throw 'Production manifest contains an external path'}
   $programs+=[pscustomobject]@{path=$file;sha256=(Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash}
  }
 }
 $key='HKCU:\Software\HomeInventory\Installer';$registry=[ordered]@{exists=(Test-Path -LiteralPath $key)}
 if($registry.exists){$value=Get-ItemProperty -LiteralPath $key;$registry.installLocation=[string]$value.InstallLocation}
 $database=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'HomeInventory/data/household.db'
 $data=[ordered]@{path=$database;exists=(Test-Path -LiteralPath $database)}
 if($data.exists){$data.sha256=(Get-FileHash -LiteralPath $database -Algorithm SHA256).Hash}
 return [pscustomobject]@{products=@($products|Sort-Object code);shortcuts=$links;programs=@($programs|Sort-Object path -Unique);registry=[pscustomobject]$registry;default_household_database=[pscustomobject]$data}
}
