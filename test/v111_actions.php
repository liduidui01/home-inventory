<?php
require $argv[1].'/server/Store.php';
$s=new Household\Store($argv[2]);$checks=[];
function ok($v,$label){global $checks;if(!$v)throw new Exception($label);$checks[]=$label;}
function fail($fn,$label){try{$fn();}catch(Throwable $e){ok(true,$label);return;}throw new Exception($label);}
$item=$s->saveItem(['name'=>'纸巾','category'=>'日用品','location'=>'客厅','quantity'=>5,'unit'=>'包','brand'=>'原品牌','purchased_date'=>'2026-01-01','due_date'=>'2028-01-01','custom_values'=>['备注'=>'原值']])['id'];
function request($action,$ids,$values=[],$rid=null){global $s;return [...$s->uiContext(),'request_id'=>$rid??bin2hex(random_bytes(10)),'action'=>$action,'ids'=>$ids,'values'=>$values];}
$d=request('consume',[$item],['quantity'=>2]);$r=$s->uiCommit($d);ok($s->one('SELECT quantity FROM items WHERE id=?',[$item])['quantity']==3,'consume updates actual quantity');
$s->uiCommit($d);ok($s->one('SELECT quantity FROM items WHERE id=?',[$item])['quantity']==3,'same request is idempotent');
fail(fn()=>$s->uiCommit([...$d,'values'=>['quantity'=>1]]),'request id cannot change intent');
ok($s->uiReceipt($r['request_id'],$r['generation'])['can_undo'],'manual receipt is undoable without model');$s->uiUndo($r['request_id'],['generation'=>$r['generation']]);ok($s->one('SELECT quantity FROM items WHERE id=?',[$item])['quantity']==5,'undo restores quantity');$s->uiUndo($r['request_id'],['generation'=>$r['generation']]);ok(true,'undo is idempotent');
$r=$s->uiCommit(request('restock',[$item],['quantity'=>2]));$i=$s->one('SELECT * FROM items WHERE id=?',[$item]);ok($i['quantity']==7&&$i['purchased_date']==='2026-01-01'&&$i['due_date']==='2028-01-01'&&$i['brand']==='原品牌','restock retains batch fields');
$revision=$s->revision();fail(fn()=>$s->uiCommit(request('consume',[$item],['quantity'=>999])),'overconsumption rejected');ok($s->revision()===$revision,'failed action rolls back all data');
$r=$s->uiCommit(request('move',[$item],['location'=>'卧室 / 抽屉']));ok($s->one('SELECT location FROM items WHERE id=?',[$item])['location']==='卧室 / 抽屉','move writes selected field');$s->uiUndo($r['request_id'],['generation'=>$r['generation']]);ok($s->one('SELECT location FROM items WHERE id=?',[$item])['location']==='客厅','move undo restores position');
$r=$s->uiCommit(request('categorize',[$item],['category'=>'家庭耗材']));ok($s->one("SELECT id FROM metadata WHERE kind='category' AND value='家庭耗材'"),'category is created by shared domain');
$before=$s->revision();fail(fn()=>$s->uiCommit(request('move',[$item,999999],['location'=>'测试'])),'batch invalid target rejected');ok($before===$s->revision(),'batch is atomic');
$d=request('archive',[$item]);$s->saveItem(['name'=>'后来的物品','quantity'=>1]);fail(fn()=>$s->uiCommit($d),'stale revision rejected');
$r=$s->uiCommit(request('archive',[$item]));ok($s->one('SELECT archived_at FROM items WHERE id=?',[$item])['archived_at']!==null,'archive writes state');$s->uiUndo($r['request_id'],['generation'=>$r['generation']]);ok($s->one('SELECT archived_at FROM items WHERE id=?',[$item])['archived_at']===null,'archive undo restores state');
$r=$s->uiCommit(request('consume',[$item],['quantity'=>1]));$s->consume($item,['quantity'=>1]);$before=$s->revision();fail(fn()=>$s->uiUndo($r['request_id'],['generation'=>$r['generation']]),'later writes block unsafe undo');ok($before===$s->revision(),'blocked undo preserves new data');
$d=request('restock',[$item],['quantity'=>2]);$s->uiCancel($d['request_id'],['generation'=>$d['generation']]);fail(fn()=>$s->uiCommit($d),'cancel tombstone prevents later commit');
$reminder=$s->saveReminder(['name'=>'换滤芯','due_date'=>'2026-11-16','period_unit'=>'month','period_interval'=>3])['id'];$r=$s->uiCommit(request('complete',[$reminder]));ok($r['results'][0]['next_date']!==null,'recurring reminder schedules next date');$s->uiUndo($r['request_id'],['generation'=>$r['generation']]);ok($s->one('SELECT due_date FROM reminders WHERE id=?',[$reminder])['due_date']==='2026-11-16','undo restores reminder schedule');
fail(fn()=>$s->uiCommit(request('delete',[$item])),'permanent delete not exposed as reversible quick action');
fail(fn()=>$s->uiReceipt($r['request_id'],str_repeat('0',32)),'stale generation cannot read receipt');
ok($s->one("SELECT value FROM local_state WHERE key='ai:household-latest'")===null,'manual actions do not overwrite AI receipt pointer');
$d=request('save_item',[],['name'=>'暖宝宝','quantity'=>3,'unit'=>'片','category'=>'日用品']);$r=$s->uiCommit($d);$new=$r['results'][0]['id'];$count=count($s->state()['items']);$s->uiCommit($d);ok(count($s->state()['items'])===$count,'form retry does not create duplicate');ok(!$r['can_undo'],'form save has no misleading photo undo');ok($s->uiReceipt($r['request_id'],$r['generation'])['results'][0]['id']===$new,'uncertain form result can be queried');
fail(fn()=>$s->uiCommit([...$d,'values'=>['name'=>'另一个物品','quantity'=>1]]),'form id cannot change intent');fail(fn()=>$s->uiCommit([...request('consume',[$new],['quantity'=>1]),'request_id'=>$r['request_id']]),'form id cannot be reused by quantity action');
$d=request('save_list',[],['name'=>'出门检查','kind'=>'outing','entries'=>[['title'=>'钥匙','quantity'=>1]]]);$r=$s->uiCommit($d);ok(count($s->state()['lists'])===1,'list form saves entries');$s->uiCommit($d);ok(count($s->state()['lists'])===1,'list form is idempotent');
$d=request('save_reminder',[],['name'=>'洗床单','due_date'=>'2027-01-01']);$s->uiCommit($d);$s->uiCommit($d);ok(count($s->state()['reminders'])===2,'reminder form is idempotent');
$d=request('save_item',[],['name'=>'不应保存','quantity'=>1]);$s->uiCancel($d['request_id'],['generation'=>$d['generation']]);fail(fn()=>$s->uiCommit($d),'cancelled form cannot commit later');
echo count($checks)." direct action checks passed\n";
