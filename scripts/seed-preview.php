<?php
// Creates only explicitly labelled preview data in an isolated preview directory.
require dirname(__DIR__).'/server/Store.php';
date_default_timezone_set('Asia/Shanghai');
$directory=getenv('HOME_INVENTORY_DATA')?:dirname(__DIR__).'/data/preview';
$store=new Household\Store($directory);
if($store->one('SELECT id FROM items LIMIT 1')){echo "Preview data already exists; keeping edits.\n";exit;}
$store->run("INSERT INTO settings VALUES('demo','1') ON CONFLICT(key) DO UPDATE SET value='1'");
$today=new DateTimeImmutable('today');
$milk=$store->saveItem(['name'=>'牛奶','category'=>'食品','location'=>'厨房 / 冰箱','quantity'=>1,'unit'=>'盒','min_quantity'=>2,'due_date'=>$today->modify('+3 days')->format('Y-m-d'),'reminder_days'=>7,'purchased_date'=>$today->modify('-2 days')->format('Y-m-d'),'price'=>12.8,'tags'=>['早餐'],'note'=>'体验数据：试试用掉一盒、补充数量或调整有效期。'])['id'];
$store->saveItem(['name'=>'大米','category'=>'食品','location'=>'厨房 / 储物柜','quantity'=>2,'unit'=>'袋','min_quantity'=>1,'due_date'=>$today->modify('+90 days')->format('Y-m-d'),'note'=>'体验数据']);
$keys=$store->saveItem(['name'=>'备用钥匙','category'=>'工具','location'=>'玄关 / 抽屉','quantity'=>2,'unit'=>'把','tags'=>['常用','出门'],'note'=>'体验数据'])['id'];
$store->saveItem(['name'=>'冬季外套','category'=>'衣物','location'=>'卧室 / 衣柜','quantity'=>1,'unit'=>'件','price'=>390,'purchased_date'=>$today->modify('-389 days')->format('Y-m-d'),'season'=>'冬季','tags'=>['冬装'],'note'=>'体验数据：日均成本由总价和购买时间计算。']);
$store->saveItem(['name'=>'洗衣液','category'=>'日用品','location'=>'阳台 / 收纳柜','quantity'=>0,'unit'=>'瓶','min_quantity'=>1,'note'=>'体验数据：已用完，出现在库存不足中。']);
$old=$store->saveItem(['name'=>'旧充电线','category'=>'日用品','location'=>'书房 / 线材盒','quantity'=>1,'note'=>'体验数据：这是已归档的物品。'])['id'];$store->archive($old,true);
$store->saveReminder(['name'=>'更换净水器滤芯','due_date'=>$today->modify('+7 days')->format('Y-m-d'),'period_unit'=>'month','period_interval'=>3,'reminder_days'=>7,'note'=>'体验数据']);
$store->saveReminder(['name'=>'更换床单','due_date'=>$today->format('Y-m-d'),'period_unit'=>'week','period_interval'=>2,'note'=>'体验数据']);
$list=$store->saveList(['name'=>'出门必带','note'=>'体验数据：逐项勾选，下次可以重置。'])['id'];$store->saveListEntry($list,['item_id'=>$keys,'quantity'=>1]);$store->saveListEntry($list,['title'=>'手机和证件','quantity'=>1]);$store->saveListEntry($list,['title'=>'关窗、关灯','quantity'=>1]);
echo "Independent preview data is ready.\n";
