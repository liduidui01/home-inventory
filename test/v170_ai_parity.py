#!/usr/bin/env python3
"""Generate/check synthetic Android AI expectations from the real PHP implementation."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'web/android/app/src/test/resources/fixtures/v170-ai-parity.json'
GENERATION='0123456789abcdef0123456789abcdef'


def document(items=None,metadata=None):
    return dict(format='household-import',version=1,metadata=metadata or [],items=items or [])


def inputs():
    return [
        dict(id='oranges',mode='daily',setup=[dict(kind='location',value='冰箱 / 冷藏')],document=document([dict(name='橘子',quantity=5,unit='个',location='冰箱 / 冷藏',category='食品')])),
        dict(id='single_room',mode='setup',document=document(metadata=[dict(kind='location',value=value) for value in ['单间','单间 / 置物架','单间 / 置物架 / 第1层','单间 / 置物架 / 第2层']])),
        dict(id='custom_dates',mode='daily',document=document([dict(name='合成茶叶',quantity=2.5,unit='盒',category='合成茶类',location='厨房 / 柜子',purchased_date='2026-01-02',due_date='2028-02-29',price=19.75,reminder_time='18:45',custom_values={'grams':'12.75','warranty':'2028-02-29','description':'茶 / 杯 ☕'},tags=['饮品',' 茶 ','饮品'],note='第一行\n第二行 https://example.invalid/a/b')],metadata=[dict(kind='category',value='合成茶类',fields=['expiry','purchase','price'],custom_fields=[dict(key='grams',label='净重',type='number'),dict(key='warranty',label='保修日期',type='date'),dict(key='description',label='描述',type='text')])])),
        dict(id='existing_category',mode='daily',setup=[dict(kind='category',value='既有分类',fields=['purchase','price'],custom_fields=[dict(key='grams',label='净重',type='number')])],document=document([dict(name='沿用资料',quantity=1.25,category='既有分类',state='在用',brand='合成品牌',custom_values={'grams':'4.25','other':'文字'})],metadata=[dict(kind='category',value='既有分类',fields=['expiry'],custom_fields=[])])),
        dict(id='optional_defaults',mode='daily',document=document([dict(name='零库存物品',quantity=0,category='未知分类',unit='',min_quantity='bad',price=-2,purchased_date='2026-02-30',due_date='not-date',reminder_days=-1,reminder_time='25:61',shelf_life_days='wrong',tags=['tag',None],custom_values={})])),
        dict(id='file_deduplication',mode='daily',file_duplicate=True,document=document([dict(name='文件已导入的合成物品',quantity=2,category='食品',location='合成柜子 / 上层')])),
        dict(id='unicode_and_empty_object',mode='daily',document=document([dict(name='合成杯子 🏠',quantity=0.25,category='工具',unit='杯',custom_values={'长/宽':'杯 / 碟','\ue000':'BMP','🏠':'emoji'},note='特殊字符："\\/\n\t<& 和中文\u2028换行\u2029结束')],metadata=[dict(kind='location',value='单间 / 柜子',fields=[],custom_fields=[])])),
        dict(id='small_quantity',mode='daily',document=document([dict(name='少量合成物品',quantity=0.00000001,category='食品',price=0.0001,custom_values={})])),
        dict(id='large_price',mode='daily',document=document([dict(name='合成数值边界',quantity=1,category='工具',price=1e17,custom_values={})])),
        dict(id='invalid_optional_custom_key',mode='daily',document=document([dict(name='合成选填警告',quantity=1,category='合成错误字段')],metadata=[dict(kind='category',value='合成错误字段',custom_fields=[dict(key=[],label='合成',type='text')])])),
    ]


PHP=r'''<?php
require __STORE__;
date_default_timezone_set('Asia/Shanghai');
$input=json_decode(stream_get_contents(STDIN),true,512,JSON_THROW_ON_ERROR);
$results=[];
foreach($input['cases'] as $case){
 $store=new Household\Store($input['root'].'/'.$case['id']);
 $store->putLocal('ai:generation',$input['generation']);
 foreach($case['setup']??[] as $entry)$store->saveMetadata($entry);
 if($case['file_duplicate']??false){$p=$store->previewHouseholdImport(['document'=>$case['document']]);$store->commitHouseholdImport(['document'=>$case['document'],'hash'=>$p['hash']]);}
 $body=['generation'=>$input['generation'],'mode'=>$case['mode'],'document'=>$case['document']];
 $preview=$store->previewAiAction($body);
 $receipt=$store->commitAiAction([...$body,'request_id'=>'parity_'.$case['id'],'preview_hash'=>$preview['hash']]);
 $subset=array_intersect_key($receipt,array_flip(['id','request_id','generation','mode','document_hash','status','item_ids','metadata_ids','items','metadata','summary','can_undo','undo_reason']));
 foreach($subset['items'] as &$item){unset($item['created_at'],$item['updated_at']);}unset($item);
 $warnings=array_map(fn($w)=>array_intersect_key($w,array_flip(['section','row','field'])),$preview['warnings']);
 $results[]=[...$case,'expected'=>['records'=>$preview['records'],'hash'=>$preview['hash'],'source_hash'=>$preview['source_hash'],'summary'=>$preview['summary'],'warnings'=>$warnings,'receipt'=>$subset]];
}
echo json_encode(['fixture_format'=>'home-inventory-v170-ai-parity','fixture_version'=>1,'synthetic_only'=>true,'generation'=>$input['generation'],'cases'=>$results],JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR);
'''


def generate():
    # Both real clients serialize application data with JSON.stringify before
    # sending it. In particular 1e17 is an integral JSON token on that wire;
    # normalizing only the commit side would test a different input document.
    wire=subprocess.run(['node','--input-type=module','-e',
        'process.stdin.setEncoding("utf8");let text="";for await(const chunk of process.stdin)text+=chunk;process.stdout.write(JSON.stringify(JSON.parse(text)));'],
        input=json.dumps(inputs(),ensure_ascii=False),text=True,capture_output=True,check=True,timeout=10)
    cases=json.loads(wire.stdout)
    with tempfile.TemporaryDirectory(prefix='household-ai-parity-') as directory:
        root=Path(directory);script=root/'probe.php'
        script.write_text(PHP.replace('__STORE__',json.dumps(str(ROOT/'server/Store.php'))))
        proc=subprocess.run(['php',str(script)],input=json.dumps(dict(root=str(root/'databases'),generation=GENERATION,cases=cases),ensure_ascii=False),text=True,capture_output=True,check=True,cwd=ROOT,timeout=30)
        result=json.loads(proc.stdout)
        # PHP's associative input decoder collapses {} to []; only its actual
        # expectations are authoritative here, never a rewritten input case.
        original={case['id']:case for case in cases}
        result['cases']=[dict(original[case['id']],expected=case['expected']) for case in result['cases']]
        for case in result['cases']:
            for item in case['expected']['records']['items']:
                assert isinstance(item['custom_values'],dict),'Normalized custom_values must remain an object'
        return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    result=generate()
    if args.check:
        assert json.loads(OUTPUT.read_text())==result,'PHP expectations differ; regenerate the synthetic fixture after reviewing behavior changes'
        print(str(len(result['cases']))+' PHP-generated AI parity fixtures verified.')
    else:
        OUTPUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
        print('Generated '+str(len(result['cases']))+' real PHP AI parity fixtures: '+str(OUTPUT))


if __name__=='__main__':main()
