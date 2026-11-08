#!/usr/bin/env python3
"""Isolated offline Windows PHP/ICU runtime, SQLite query and cross-platform goldens."""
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
    with tempfile.TemporaryDirectory(prefix='v180-query-runtime-', dir=ROOT / '.release') as directory:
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
$temporary=sys_get_temp_dir().DIRECTORY_SEPARATOR.'household-v180-query-'.bin2hex(random_bytes(8));mkdir($temporary);
try{
$store=new Household\Store($temporary);$generation=$store->aiContext()['generation'];
$doc=$golden['document'];$body=['generation'=>$generation,'mode'=>'daily','document'=>$doc];
$preview=$store->previewAiAction($body);$receipt=$store->commitAiAction([...$body,'request_id'=>'windows_query_seed','preview_hash'=>$preview['hash']]);
$ids=array_combine(array_column($doc['items'],'key'),$receipt['item_ids']);
foreach($golden['archive_keys'] as $key)$store->archive($ids[$key],true);
$before=json_encode($store->backup()['data']);$local=$store->all('SELECT * FROM local_state ORDER BY key');$changes=$store->db->query('SELECT total_changes()')->fetchColumn();$count=0;
foreach($golden['cases'] as $case){
 $request=['version'=>1,'generation'=>$generation,'query'=>$case['query']];foreach(['page','page_size'] as $k)if(isset($case[$k]))$request[$k]=$case[$k];
 $actual=$store->queryAiInventory($request,$golden['reference_date']);$actual['generation']='$GENERATION';$actual['revision']='$REVISION';
 if(json_decode(json_encode($actual),true)!=$case['expected'])throw new RuntimeException('Windows golden mismatch: '.$case['id']);
 echo 'PASS actual Windows SQLite golden '.$case['id'].PHP_EOL;$count++;
}
if($changes!=$store->db->query('SELECT total_changes()')->fetchColumn()||$before!==json_encode($store->backup()['data'])||$local!==$store->all('SELECT * FROM local_state ORDER BY key'))throw new RuntimeException('Read-only query performed a write');
echo 'PASS actual Windows SQLite queries preserve every family row and local state'.PHP_EOL;$count++;
$item=$store->saveItem(['name'=>'ＡＰＰＬＥ　ＣＡＦÉ','category'=>'电子产品','quantity'=>1,'unit'=>'台','location'=>'合成厨房 / 冰箱','tags'=>['ＮＦＣ']])['id'];
$result=$store->queryAiInventory(['version'=>1,'generation'=>$generation,'query'=>['text'=>"apple\ncafe\u{0301}",'semantic_group'=>'electronics']],$golden['reference_date']);
if(array_column($result['items'],'id')!==[$item])throw new RuntimeException('Windows Unicode normalization mismatch');
echo 'PASS actual Windows ICU NFKC, Unicode lower, composed accents and whitespace'.PHP_EOL;$count++;
$result=$store->queryAiInventory(['version'=>1,'generation'=>$generation,'query'=>['location'=>'合成厨房/冰箱','text'=>'nfc']],$golden['reference_date']);
if(array_column($result['items'],'id')!==[$item])throw new RuntimeException('Windows Unicode tags or Chinese path mismatch');
echo 'PASS actual Windows Chinese path and normalized tags'.PHP_EOL;$count++;
echo $count.' actual Windows PHP query checks passed (isolated runtime, no model network).'.PHP_EOL;
}finally{unset($store);foreach(glob($temporary.DIRECTORY_SEPARATOR.'*') as $file)unlink($file);rmdir($temporary);}
'''
        values = {'__STORE__': win(ROOT / 'server/Store.php'), '__GOLDEN__': win(ROOT / 'test/fixtures/v180/query-golden.json')}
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
