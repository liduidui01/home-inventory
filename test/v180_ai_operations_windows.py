#!/usr/bin/env python3
"""Isolated offline Windows PHP/ICU runtime, SQLite mutation and cross-platform goldens."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PHP_ZIP = ROOT.parent / 'grocy-desktop/embedded_dependencies/php.zip'
VC_ZIP = ROOT.parent / 'grocy-desktop/embedded_dependencies/vcredist.zip'


def win(path):
    return subprocess.check_output(['wslpath', '-w', str(path.resolve())], text=True).strip()


def main():
    spec = importlib.util.spec_from_file_location('windows_build', ROOT / 'scripts/build-windows.py')
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    with tempfile.TemporaryDirectory(prefix='v180-operations-runtime-', dir=ROOT / '.release') as directory:
        temp = Path(directory)
        runtime = temp / 'runtime'
        runtime.mkdir()
        build.extract_selected(PHP_ZIP, build.RUNTIME_FILES, runtime)
        build.extract_selected(VC_ZIP, build.VC_FILES, runtime)
        for name in build.RUNTIME_FILES:
            if name.endswith(('.exe', '.dll')):
                build.check_x64(runtime / name)
        shutil.copyfile(ROOT / 'desktop/windows/php.ini', runtime / 'php.ini')
        php = runtime / 'php.exe'
        php.chmod(0o755)
        common = [str(php), '-c', win(runtime / 'php.ini')]
        checked = subprocess.run(common + [win(ROOT / 'desktop/windows/runtime-check.php')], cwd=runtime, capture_output=True, check=True, text=True, timeout=30)
        status = json.loads(checked.stdout)
        assert status['status'] == 'ok' and {'intl', 'mbstring'} <= set(status['extensions']), status
        print('PASS isolated Windows x64 PHP loads intl, mbstring, ICU and existing extensions', flush=True)
        source = r'''<?php
require __STORE__;
date_default_timezone_set('Asia/Shanghai');
$golden=json_decode(file_get_contents(__GOLDEN__),true,512,JSON_THROW_ON_ERROR);
$wire=json_decode(file_get_contents(__GOLDEN__),false,512,JSON_THROW_ON_ERROR);
function normalizedWire($value,$key=''){
 if($key==='generation')return str_repeat('0',32);
 if($key==='revision')return str_repeat('1',64);
 if($key==='hash')return str_repeat('2',64);
 if(in_array($key,['created_at','updated_at','undone_at','archived_at'],true)&&$value!==null)return str_contains($value,'T')?'2026-11-07T09:00:00+08:00':'2026-11-07 09:00:00';
 if(is_object($value)){foreach($value as $k=>$child)$value->$k=normalizedWire($child,$k);return $value;}
 if(is_array($value)){foreach($value as $k=>$child)$value[$k]=normalizedWire($child,(string)$k);return $value;}
 return $value;
}
function wireEqual($actual,$expected){return Household\HouseholdImport::canonical(normalizedWire(json_decode(json_encode($actual))))===Household\HouseholdImport::canonical(normalizedWire(json_decode(json_encode($expected))));}
$count=0;
foreach($golden['cases'] as $index=>$case){
 $expectedCase=$wire->cases[$index];
 $temporary=sys_get_temp_dir().DIRECTORY_SEPARATOR.'household-v180-operation-'.bin2hex(random_bytes(8));mkdir($temporary);
 try{
 $store=new Household\Store($temporary);$generation=$store->aiContext()['generation'];
 $seed=['generation'=>$generation,'mode'=>'daily','document'=>$golden['document']];$preview=$store->previewAiAction($seed);$store->commitAiAction([...$seed,'request_id'=>'seed','preview_hash'=>$preview['hash']]);
 $plan=[...$case['plan'],'generation'=>$generation];$before=json_encode($store->backup());$local=$store->all('SELECT * FROM local_state ORDER BY key');
 $preview=$store->previewAiAction($plan);
 if(!wireEqual($preview,$expectedCase->preview))throw new RuntimeException('Windows preview mismatch '.$case['id']);
 if($before!==json_encode($store->backup())||$local!==$store->all('SELECT * FROM local_state ORDER BY key'))throw new RuntimeException('Windows preview performed a write');
 if($preview['can_commit']){
  $body=[...$plan,'request_id'=>'golden_'.$case['id'],'preview_hash'=>$preview['hash']];$receipt=$store->commitAiAction($body);
  if(!wireEqual($receipt,$expectedCase->receipt))throw new RuntimeException('Windows receipt mismatch '.$case['id']);
  $stable=json_encode($store->backup());$store->commitAiAction($body);if($stable!==json_encode($store->backup()))throw new RuntimeException('Windows duplicate commit wrote data');
  $undo=$store->undoAiAction('golden_'.$case['id'],['generation'=>$generation]);if(!wireEqual($undo,$expectedCase->undo))throw new RuntimeException('Windows undo mismatch '.$case['id']);
  $restored=$store->all('SELECT * FROM items ORDER BY id');foreach($restored as &$row){$row['tags']=json_decode($row['tags_json']);$row['custom_values']=json_decode($row['custom_json']);unset($row['tags_json'],$row['custom_json']);}unset($row);
  if(!wireEqual($restored,$expectedCase->after_undo_items))throw new RuntimeException('Windows restored items mismatch '.$case['id']);
 }
 echo 'PASS actual Windows SQLite preview/commit/replay/undo '.$case['id'].PHP_EOL;$count++;
 if($case['id']==='quantity'){
  $fresh=$store->previewAiAction($plan);$cancel=$store->cancelAiMutation('windows_cancelled',$plan);
  if(!$cancel['cancelled'])throw new RuntimeException('Windows cancel was not durable');
  try{$store->commitAiAction([...$plan,'request_id'=>'windows_cancelled','preview_hash'=>$fresh['hash']]);throw new RuntimeException('Windows cancelled nonce committed');}catch(Household\AiActionException $e){if($e->codeName!=='AI_REQUEST_CANCELLED')throw $e;}
  try{$store->aiAction('windows_cancelled',$generation);throw new RuntimeException('Windows cancelled nonce was not queryable');}catch(Household\AiActionException $e){if($e->codeName!=='AI_REQUEST_CANCELLED')throw $e;}
  echo 'PASS actual Windows SQLite cancelled nonce blocks late commit and survives result queries'.PHP_EOL;$count++;
 }
 }finally{unset($store);foreach(glob($temporary.DIRECTORY_SEPARATOR.'*') as $file)unlink($file);rmdir($temporary);}
}
echo $count.' actual Windows operation wire checks passed (isolated runtime, no model network).'.PHP_EOL;
'''
        values = {'__STORE__': win(ROOT / 'server/Store.php'), '__GOLDEN__': win(ROOT / 'test/fixtures/v180/operations-golden.json')}
        for key, value in values.items():
            source = source.replace(key, json.dumps(value, ensure_ascii=False))
        script = temp / 'probe.php'
        script.write_text(source)
        result = subprocess.run(common + [win(script)], cwd=runtime, capture_output=True, text=True, timeout=70)
        print(result.stdout, end='')
        if result.returncode:
            raise AssertionError(result.stderr or 'Windows PHP query probe failed')


if __name__ == '__main__':
    main()
