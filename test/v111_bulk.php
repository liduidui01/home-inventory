<?php
/** Owned synthetic SQLite: check maximum-size manual batches without a model. */
require $argv[1].'/server/Store.php';
$s=new Household\Store($argv[2]);$checks=[];
function check($value,$label){global $checks;if(!$value)throw new Exception($label);$checks[]=$label;}
$s->transaction(function()use($s){$q=$s->db->prepare("INSERT INTO items(name,quantity,unit,category,location,brand,purchased_date,due_date,note) VALUES(?,3,'包','日用品','合成原柜','保留品牌','2026-01-01','2028-01-01','保留原备注')");for($n=1;$n<=10000;$n++)$q->execute(['合成批量物品'.$n]);});
$ids=array_column($s->all('SELECT id FROM items ORDER BY id'),'id');$start=microtime(true);
$d=[...$s->uiContext(),'request_id'=>'bulk_move_10000','action'=>'move','ids'=>$ids,'values'=>['location'=>'合成新柜']];$r=$s->uiCommit($d);
check($s->one("SELECT COUNT(*) AS n FROM items WHERE location='合成新柜'")['n']==10000,'10000 selected records move atomically');
check($s->one("SELECT COUNT(*) AS n FROM items WHERE quantity=3 AND brand='保留品牌' AND purchased_date='2026-01-01' AND due_date='2028-01-01' AND note='保留原备注'")['n']==10000,'batch preserves every unrelated field');
$s->uiCommit($d);check($s->one('SELECT COUNT(*) AS n FROM items')['n']==10000,'10000-record retry creates no duplicate');
$s->uiUndo($r['request_id'],['generation'=>$r['generation']]);check($s->one("SELECT COUNT(*) AS n FROM items WHERE location='合成原柜'")['n']==10000,'batch undo restores all 10000 original locations');
$revision=$s->revision();try{$s->uiCommit([...$s->uiContext(),'request_id'=>'bulk_invalid','action'=>'categorize','ids'=>[...array_slice($ids,0,9999),99999999],'values'=>['category'=>'不得残留分类']]);throw new Exception('Invalid target unexpectedly committed');}catch(Household\AiActionException $e){check($s->revision()===$revision,'one missing batch target rolls back all changes and category creation');}
echo count($checks).' maximum-batch checks passed; elapsed '.round(microtime(true)-$start,2)."s\n";
