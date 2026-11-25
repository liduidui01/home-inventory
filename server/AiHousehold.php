<?php
namespace Household;

use InvalidArgumentException;

/** Executable household tools; provider data never names a PHP method or SQL statement. */
trait AiHousehold
{
    private const HOUSEHOLD_TABLES=['metadata','items','reminders','lists','item_history','reminder_logs','list_entries','import_sources'];
    public function householdAudit(string $resource,string $action,?int $id,callable $fn):mixed{
        return $this->transaction(function()use($resource,$action,$id,$fn){
            $before=$id?$this->one("SELECT * FROM $resource WHERE id=?",[$id]):null;$result=$fn();$target=$id??($result['id']??null);$after=$target?$this->one("SELECT * FROM $resource WHERE id=?",[$target]):null;
            $public=function($row){if(!$row)return null;unset($row['updated_by'],$row['created_by']);return $row;};
            $this->householdJournal($action,['resource'=>$resource,'id'=>$target,'before'=>$public($before),'after'=>$public($after)]);return $result;
        });
    }
    private function householdSnapshot():array{
        $out=[];foreach(self::HOUSEHOLD_TABLES as $table){$key=$table==='import_sources'?'source_key':'id';$out[$table]=$this->all("SELECT * FROM $table ORDER BY $key");}return $out;
    }
    private function householdDiff(array $before,array $after):array{
        $out=[];foreach(self::HOUSEHOLD_TABLES as $table){$key=$table==='import_sources'?'source_key':'id';$a=array_column($before[$table],null,$key);$b=array_column($after[$table],null,$key);
            foreach(array_unique([...array_keys($a),...array_keys($b)]) as $id)if(HouseholdImport::canonical($a[$id]??null)!==HouseholdImport::canonical($b[$id]??null))$out[]=['table'=>$table,'id'=>$id,'before'=>$a[$id]??null,'after'=>$b[$id]??null];
        }return $out;
    }
    public function householdJournal(string $action,array $details):void{
        $generation=$this->aiGeneration();
        $event=['id'=>bin2hex(random_bytes(12)),'generation'=>$generation,'action'=>$action,'created_at'=>date(DATE_ATOM),'details'=>$details];
        $this->putLocal('ai:event:'.$event['id'],json_encode($event,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
    }
    public function householdQuery(array $d):array{
        require_once __DIR__.'/HouseholdImport.php';
        return $this->transaction(function()use($d){
            $generation=$this->aiExpected($d['generation']??null);$this->aiMember();
            $resource=$d['resource']??'history';$limit=$this->integer($d['limit']??100,1,'条数',200);$offset=$this->integer($d['offset']??0,0,'偏移',1000000);
            $text=$d['text']??'';if(!is_string($text))throw new InvalidArgumentException('查询关键词应为文字');
            if($resource==='history'){
                $rows=[];
                foreach($this->all("SELECT value FROM local_state WHERE key LIKE 'ai:event:%' OR key LIKE 'ai:receipt:%'") as $r){$v=json_decode($r['value'],true,512,JSON_THROW_ON_ERROR);if(isset($v['receipt'])){$receipt=$v['receipt'];$v=['id'=>$receipt['id'],'generation'=>$receipt['generation'],'action'=>$receipt['operation']??'add','status'=>$receipt['status'],'created_at'=>$receipt['created_at'],'details'=>['items'=>array_map(fn($i)=>array_intersect_key($i,array_flip(['id','name','quantity','unit','category','purchased_date','due_date'])),$receipt['items']),'summary'=>$receipt['summary']]];}if(($v['generation']??null)===$generation){if(isset($v['details']['request_id'])&&($raw=$this->localValue('ai:household:'.$v['details']['request_id']))){$receipt=json_decode($raw,true);$v['status']=$receipt['status'];$v['details']['changes']=array_map(fn($c)=>['resource'=>$c['table'],'id'=>$c['id'],'name'=>($c['after']??$c['before'])['name']??($c['after']??$c['before'])['title']??($c['after']??$c['before'])['value']??''],$receipt['changes']);}$rows[]=$v;}}
                foreach($this->all('SELECT h.id,h.item_id,h.action,h.detail,h.created_at,i.name FROM item_history h JOIN items i ON i.id=h.item_id ORDER BY h.id DESC LIMIT 500') as $r)$rows[]=['id'=>'item_'.$r['id'],'action'=>$r['action'],'created_at'=>$r['created_at'],'details'=>['item_id'=>$r['item_id'],'name'=>$r['name'],'detail'=>$r['detail']]];
                usort($rows,fn($a,$b)=>(strtotime($b['created_at'])?:0)<=>(strtotime($a['created_at'])?:0));
            }else{
                if(!in_array($resource,['items','metadata','reminders','lists','list_entries'],true))throw new InvalidArgumentException('不支持的家庭数据类型');
                $rows=$this->all("SELECT * FROM $resource ORDER BY id DESC");
                foreach($rows as &$r){unset($r['updated_by'],$r['created_by']);foreach(['tags_json'=>'tags','custom_json'=>'custom_values','fields_json'=>'fields','custom_fields_json'=>'custom_fields'] as $from=>$to)if(isset($r[$from])){$r[$to]=json_decode($r[$from],true);unset($r[$from]);}}unset($r);
            }
            $rows=array_values(array_filter($rows,function($r)use($d,$text){if(isset($d['ids'])&&(!is_array($d['ids'])||!in_array($r['id'],$d['ids'],true)))return false;$date=substr($r['created_at']??'',0,10);if(isset($d['from'])&&$date<$d['from']||isset($d['to'])&&$date>$d['to'])return false;return $text===''||mb_stripos(json_encode($r,JSON_UNESCAPED_UNICODE),$text)!==false;}));
            return ['version'=>4,'generation'=>$generation,'resource'=>$resource,'matched_count'=>count($rows),'offset'=>$offset,'rows'=>array_slice($rows,$offset,$limit),'history_note'=>'旧版物品历史与本机回执可能重叠；历史不完整时不能据此断言从未操作。'];
        });
    }
    private function householdPlan(array $d,int $limit=100):array{
        $this->aiKeys($d,['version','generation','operations','request_id','preview_hash','confirmed_delete']);
        if(($d['version']??null)!==4||!is_array($d['operations']??null)||!array_is_list($d['operations'])||count($d['operations'])<1||count($d['operations'])>$limit)throw new InvalidArgumentException('家庭操作需要1至100项');
        foreach($d['operations'] as $op){if(!is_array($op))throw new InvalidArgumentException('家庭操作格式不正确');$this->aiKeys($op,['resource','action','id','values']);if(isset($op['id'])&&(!is_int($op['id'])||$op['id']<1))throw new InvalidArgumentException('目标编号不正确');if(isset($op['values'])&&(!is_array($op['values'])||array_is_list($op['values'])&&$op['values']!==[]))throw new InvalidArgumentException('操作字段应为对象');}
        return $d['operations'];
    }
    private function householdApply(array $op):array{
        $r=$op['resource']??'';$a=$op['action']??'';$id=$op['id']??null;$v=$op['values']??[];
        if(!in_array($r,['items','metadata','reminders','lists','list_entries'],true))throw new InvalidArgumentException('不支持的家庭数据类型');
        $old=$id?$this->one("SELECT * FROM $r WHERE id=?",[$id]):null;if($a!=='create'&&!$old)throw new AiActionException('AI_TARGET_CHANGED','目标不存在，请重新查询');
        if($r==='items'){
            if(in_array($a,['create','update'],true)){$this->aiKeys($v,array_keys(self::aiPatchColumns()));$merged=$a==='update'?array_replace($this->aiMutationPublic($old),$v):$v;if($a==='update'&&isset($v['custom_values']))$merged['custom_values']=array_replace(json_decode($old['custom_json'],true),(array)$v['custom_values']);if(!empty($merged['category'])&&!$this->one("SELECT id FROM metadata WHERE kind='category' AND value=?",[$merged['category']]))$this->ensureImportCategory($merged['category']);if(isset($merged['custom_values']))$merged['custom_values']=(array)$merged['custom_values'];if($a==='create')$this->aiMutationNumber($merged['quantity']??null);if($a==='create'&&empty($merged['purchased_date']))$merged['purchased_date']=date('Y-m-d');return $this->saveItem($merged,$a==='create'?null:$id);}
            if($a==='consume'){$this->aiKeys($v,['quantity']);return $this->consume($id,$v);}
            if($a==='restock'){$this->aiKeys($v,['quantity']);$amount=$this->number($v['quantity']??null,0.000001,'补货数量');if($old['archived_at']!==null)throw new InvalidArgumentException('请先恢复归档物品');$next=round($old['quantity']+$amount,6);if(!is_finite($next)||$next>1e12)throw new InvalidArgumentException('补货数量过大');$this->run('UPDATE items SET quantity=?,updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?',[$next,$this->memberId,$id]);$this->history($id,'restock','补货 '.$amount.' '.$old['unit']);return ['id'=>$id,'quantity'=>$next];}
            if(in_array($a,['archive','restore'],true))return $this->archive($id,$a==='archive');
            if($a==='delete'){if($old['archived_at']===null)$this->archive($id,true);return $this->deleteItem($id);}
        }
        if($r==='metadata'){$this->aiKeys($v,['kind','value','fields','custom_fields']);if(in_array($a,['create','update'],true)){if($a==='create'&&($existing=$this->one('SELECT id FROM metadata WHERE kind=? AND value=?',[$v['kind']??'',$v['value']??''])))return $existing;if($old)$v=array_replace(['kind'=>$old['kind'],'value'=>$old['value'],'fields'=>json_decode($old['fields_json'],true),'custom_fields'=>json_decode($old['custom_fields_json'],true)],$v);return $this->saveMetadata($v,$a==='create'?null:$id);}if($a==='delete')return $this->deleteMetadata($id);}
        if($r==='reminders'&&$a==='reorder')return $this->reorderReminder($id,$v['anchor'],$v['date'],$v['position']);
        if($r==='reminders'){$this->aiKeys($v,['name','due_date','reminder_days','reminder_time','period_unit','period_interval','note','renew_date']);if(in_array($a,['create','update'],true))return $this->saveReminder(array_replace($old??[],$v),$a==='create'?null:$id);if(in_array($a,['complete','renew'],true))return $this->completeReminder($id,$v);if($a==='delete')return $this->deleteReminder($id);}
        if($r==='lists'){$this->aiKeys($v,['name','kind','scene','note','entries']);if(in_array($a,['create','update'],true))return $this->saveList(array_replace($old??[],$v),$a==='create'?null:$id);if($a==='reset')return $this->resetList($id);if($a==='delete')return $this->deleteList($id);}
        if($r==='list_entries'){$this->aiKeys($v,['list_id','item_id','title','quantity','checked','slot']);if($a==='create'){$list=$v['list_id']??null;if(!is_int($list)||$list<1)throw new InvalidArgumentException('请选择清单');unset($v['list_id']);return $this->saveListEntry($list,$v);}if($a==='update'){if(array_keys($v)===['checked'])return $this->toggleEntry($id,$v);$list=$this->one('SELECT * FROM lists WHERE id=?',[$old['list_id']]);$merged=array_replace($old,$v);[$item,$title,$quantity,$checked,$slot]=$this->listEntryValues($merged,$list['kind']);$this->run('UPDATE list_entries SET item_id=?,title=?,quantity=?,checked=?,slot=? WHERE id=?',[$item,$title,$quantity,$checked,$slot,$id]);return ['id'=>$id];}if($a==='delete')return $this->deleteEntry($id);}
        throw new InvalidArgumentException('不支持的家庭操作');
    }
    private function householdPrepare(array $operations,string $generation):array{
        $before=$this->householdSnapshot();$revision=$this->revision();$this->db->exec('SAVEPOINT household_preview');
        try{foreach($operations as $op)$this->householdApply($op);$changes=$this->householdDiff($before,$this->householdSnapshot());}finally{$this->db->exec('ROLLBACK TO household_preview');$this->db->exec('RELEASE household_preview');}
        $hash=hash('sha256',HouseholdImport::canonical([$generation,$revision,$operations]));
        return ['version'=>4,'generation'=>$generation,'hash'=>$hash,'can_commit'=>(bool)$changes,'operations'=>$operations,'changes'=>$changes,'irreversible'=>(bool)array_filter($operations,fn($op)=>($op['action']??'')==='delete'),'errors'=>[]];
    }
    public function householdPreview(array $d):array{
        require_once __DIR__.'/HouseholdImport.php';$plan=$this->householdPlan($d);
        $this->requireManualDeletion($plan);
        return $this->transaction(function()use($d,$plan){$this->aiMember();return $this->householdPrepare($plan,$this->aiExpected($d['generation']??null));});
    }
    public function householdCommit(array $d,string $scope='ai'):array{
        require_once __DIR__.'/HouseholdImport.php';$plan=$this->householdPlan($d,$scope==='ui'?10000:100);$id=$this->aiId($d['request_id']??null);$requestHash=hash('sha256',HouseholdImport::canonical($plan));
        return $this->transaction(function()use($d,$plan,$id,$requestHash,$scope){$this->aiLock();$this->aiMember();$gen=$this->aiExpected($d['generation']??null);
            if($raw=$this->localValue($scope.':household:'.$id)){$old=json_decode($raw,true);if($old['generation']!==$gen||$old['request_hash']!==$requestHash)throw new AiActionException('AI_REQUEST_CONFLICT','请求编号已用于其他操作');return $this->householdReceipt($id,$gen,$scope);}
            if($this->localValue($scope.':household-cancel:'.$id))throw new AiActionException('AI_REQUEST_CANCELLED','这次操作已取消');
            if($scope==='ai')$this->requireManualDeletion($plan);
            $p=$this->householdPrepare($plan,$gen);if(($d['preview_hash']??'')!==$p['hash'])throw new AiActionException('AI_TARGET_CHANGED','数据已变化，请重新预览并确认');if(!$p['can_commit'])throw new InvalidArgumentException('本次没有实际变化');if($p['irreversible']&&($d['confirmed_delete']??false)!==true)throw new InvalidArgumentException('请确认永久删除的目标和影响');
            $before=$this->householdSnapshot();$results=[];foreach($plan as $op)$results[]=$this->householdApply($op);$changes=$this->householdDiff($before,$this->householdSnapshot());
            $receipt=['version'=>4,'request_id'=>$id,'generation'=>$gen,'request_hash'=>$requestHash,'status'=>'committed','created_at'=>date(DATE_ATOM),'operations'=>$plan,'results'=>$results,'changes'=>$changes,'can_undo'=>!$p['irreversible']];
            $this->putLocal($scope.':household:'.$id,json_encode($receipt,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));$this->putLocal($scope.':household-latest',$id);if($scope==='ai')$this->run("DELETE FROM local_state WHERE key IN ('ai:latest','ai:undo')");$this->householdJournal('household',['request_id'=>$id,'operations'=>$plan]);return $receipt;
        });
    }
    private function requireManualDeletion(array $plan):void{
        foreach($plan as $operation){
            if(($operation['action']??null)==='delete')throw new InvalidArgumentException('永久删除请在对应页面核对并确认');
            if(($operation['action']??null)==='reorder')throw new InvalidArgumentException('请在待办列表移动待办');
        }
    }
    public function householdReceipt(string $id,string $generation,string $scope='ai'):array{
        $this->aiMember();$this->aiExpected($generation);$raw=$this->localValue($scope.':household:'.$this->aiId($id));if(!$raw)throw new AiActionException('AI_ACTION_NOT_FOUND','未找到本次操作回执',404);$r=json_decode($raw,true);if($r['generation']!==$generation)throw new AiActionException('AI_STALE_GENERATION','家庭数据已替换');$r['can_undo']=$r['can_undo']&&$r['status']==='committed'&&$this->localValue($scope.':household-latest')===$id;return $r;
    }
    public function householdCancel(string $id,array $d,string $scope='ai'):array{
        return $this->transaction(function()use($id,$d,$scope){$this->aiMember();$this->aiExpected($d['generation']??null);$id=$this->aiId($id);if($this->localValue($scope.':household:'.$id))return ['cancelled'=>false,'receipt'=>$this->householdReceipt($id,$d['generation'],$scope)];$this->putLocal($scope.':household-cancel:'.$id,'1');return ['cancelled'=>true];});
    }
    public function householdUndo(string $id,array $d,string $scope='ai'):array{
        require_once __DIR__.'/HouseholdImport.php';return $this->transaction(function()use($id,$d,$scope){$r=$this->householdReceipt($id,$d['generation']??'',$scope);if($r['status']==='undone')return $r;if(!$r['can_undo'])throw new AiActionException('AI_UNDO_CONFLICT','这次操作不可撤销');
            foreach($r['changes'] as $c){$table=$c['table'];$key=$table==='import_sources'?'source_key':'id';$now=$this->one("SELECT * FROM $table WHERE $key=?",[$c['id']]);if(HouseholdImport::canonical($now)!==HouseholdImport::canonical($c['after']))throw new AiActionException('AI_UNDO_CONFLICT','相关数据已被后续修改');}
            $changed=[];foreach($r['changes'] as $c)$changed[$c['table']][(string)$c['id']]=true;
            foreach($r['changes'] as $c)if($c['before']===null||$c['table']==='metadata'&&($c['before']['value']??null)!==($c['after']['value']??null)){$id=$c['id'];if($c['table']==='items'){foreach($this->all('SELECT id FROM list_entries WHERE item_id=?',[$id]) as $ref)if(!isset($changed['list_entries'][(string)$ref['id']]))throw new AiActionException('AI_UNDO_CONFLICT','物品已被其他清单引用');foreach($this->all('SELECT source_key FROM import_sources WHERE item_id=?',[$id]) as $ref)if(!isset($changed['import_sources'][$ref['source_key']]))throw new AiActionException('AI_UNDO_CONFLICT','物品已有订单关联');if($this->one('SELECT item_id FROM item_photos WHERE item_id=?',[$id]))throw new AiActionException('AI_UNDO_CONFLICT','物品已有图片');}if(in_array($c['table'],['items','lists','reminders'],true)){$references=$c['table']==='items'?[['item_history','item_id']]:($c['table']==='lists'?[['list_entries','list_id']]:[['reminder_logs','reminder_id']]);foreach($references as [$table,$column])foreach($this->all("SELECT id FROM $table WHERE $column=?",[$id]) as $ref)if(!isset($changed[$table][(string)$ref['id']]))throw new AiActionException('AI_UNDO_CONFLICT','记录已有后续关联，不能撤销');}if($c['table']==='metadata')foreach($this->all('SELECT * FROM items') as $item){if(isset($changed['items'][(string)$item['id']]))continue;$m=$c['after'];if(($m['kind']==='tag'&&in_array($m['value'],json_decode($item['tags_json'],true),true))||($m['kind']!=='tag'&&($item[$m['kind']]??null)===$m['value']))throw new AiActionException('AI_UNDO_CONFLICT','分类或位置已被其他物品使用');}}
            foreach(array_reverse($r['changes']) as $c){$table=$c['table'];$key=$table==='import_sources'?'source_key':'id';if($c['before']===null)$this->run("DELETE FROM $table WHERE $key=?",[$c['id']]);else{$row=$c['before'];$columns=array_keys($row);$exists=$this->one("SELECT * FROM $table WHERE $key=?",[$c['id']]);if($exists){$sets=array_map(fn($column)=>$column.'=?',$columns);$this->run("UPDATE $table SET ".implode(',',$sets)." WHERE $key=?",[...array_values($row),$c['id']]);}else $this->run("INSERT INTO $table (".implode(',',$columns).') VALUES('.implode(',',array_fill(0,count($columns),'?')).')',array_values($row));}}
            $r['status']='undone';$r['can_undo']=false;$this->putLocal($scope.':household:'.$r['request_id'],json_encode($r,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));$this->householdJournal('undo',['request_id'=>$r['request_id']]);return $r;
        });
    }
}
