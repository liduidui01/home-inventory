<?php
namespace Household;

use InvalidArgumentException;

/** Confirmed subset mutations. They never restore authorization or a family snapshot. */
trait AiMutations
{
    private static function aiPatchColumns():array{return ['name'=>'name','location'=>'location','category'=>'category','state'=>'state','brand'=>'brand','quantity'=>'quantity','unit'=>'unit','min_quantity'=>'min_quantity','reminder_days'=>'reminder_days','reminder_time'=>'reminder_time','due_date'=>'due_date','purchased_date'=>'purchased_date','shelf_life_days'=>'shelf_life_days','price'=>'price','season'=>'season','tags'=>'tags_json','custom_values'=>'custom_json','note'=>'note'];}
    private function aiMutationNumber(mixed $v,bool $integer=false):int|float{
        if((!is_int($v)&&!is_float($v))||!is_finite((float)$v)||$v<0||($integer&&!is_int($v)))throw new InvalidArgumentException('AI 修改数字格式不正确');
        return $v;
    }
    private function aiMutationChanges(mixed $raw):array{
        if(is_object($raw))$raw=get_object_vars($raw);
        if(!is_array($raw)||!$raw||array_is_list($raw))throw new InvalidArgumentException('AI 修改字段应为非空对象');
        $this->aiKeys($raw,array_keys(self::aiPatchColumns()));$out=[];
        foreach($raw as $key=>$value){
            if(in_array($key,['name','location','category','state','brand','unit','season','note'],true)){
                if(!is_string($value))throw new InvalidArgumentException('AI 修改文字格式不正确');
                $out[$key]=$key==='note'?$value:trim($value);
                if($key==='name'&&$out[$key]==='')throw new InvalidArgumentException('物品名称不能为空');
                if($key==='unit'&&$out[$key]==='')$out[$key]='件';
            }elseif($key==='quantity'||$key==='reminder_days')$out[$key]=$this->aiMutationNumber($value,$key==='reminder_days');
            elseif(in_array($key,['min_quantity','price','shelf_life_days'],true))$out[$key]=$value===null||$value===''?null:$this->aiMutationNumber($value,$key==='shelf_life_days');
            elseif($key==='due_date'||$key==='purchased_date'){
                if($value===null||$value==='')$out[$key]=null;
                else{
                    if(!is_string($value)||!preg_match('/^([0-9]{4})-([0-9]{2})-([0-9]{2})$/D',$value,$m)||!checkdate((int)$m[2],(int)$m[3],(int)$m[1]))throw new InvalidArgumentException('AI 修改日期格式不正确');
                    $out[$key]=$value;
                }
            }elseif($key==='reminder_time'){
                if(!is_string($value)||!preg_match('/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/D',$value))throw new InvalidArgumentException('AI 修改提醒时间格式不正确');
                $out[$key]=$value;
            }elseif($key==='tags'){
                if(!is_array($value)||!array_is_list($value)||count($value)>30||array_filter($value,fn($v)=>!is_string($v)))throw new InvalidArgumentException('AI 修改标签应为文字数组');
                $out[$key]=array_values(array_unique(array_filter(array_map('trim',$value),fn($v)=>$v!=='')));
            }elseif($key==='custom_values'){
                if(is_object($value))$value=get_object_vars($value);
                if(!is_array($value)||($value!==[]&&array_is_list($value)))throw new InvalidArgumentException('AI 自定义字段应为对象');
                foreach($value as $field=>$v)if($this->aiSensitiveKey((string)$field)||(!is_string($v)&&!is_int($v)&&!is_float($v)&&$v!==null)||(is_float($v)&&!is_finite($v)))throw new InvalidArgumentException('AI 自定义字段不能包含嵌套数据、凭据、权限或图片');
                $out[$key]=(object)$value;
            }
        }
        ksort($out,SORT_STRING);return $out;
    }
    private function aiMutationInput(array $d,bool $commit):array{
        require_once __DIR__.'/HouseholdImport.php';
        $operation=$d['operation']??null;
        if(($d['version']??null)!==2||!in_array($operation,['update_items','archive_items'],true))throw new AiActionException('AI_UNSUPPORTED_OPERATION','当前不支持此 AI 操作',422);
        $this->aiKeys($d,['version','generation','operation',$operation==='update_items'?'updates':'ids',...($commit?['request_id','preview_hash']:[])]);
        $raw=$d[$operation==='update_items'?'updates':'ids']??null;
        if(!is_array($raw)||!array_is_list($raw)||!$raw||count($raw)>200)throw new InvalidArgumentException('AI 操作一次需要1至200件物品');
        $entries=[];$ids=[];
        foreach($raw as $entry){
            if($operation==='update_items'){
                if(!is_array($entry)||array_is_list($entry))throw new InvalidArgumentException('AI 修改目标格式不正确');
                $this->aiKeys($entry,['id','changes']);$id=$entry['id']??null;$changes=$this->aiMutationChanges($entry['changes']??null);
            }else{$id=$entry;$changes=[];}
            if(!is_int($id)||$id<1||$id>9007199254740991||in_array($id,$ids,true))throw new InvalidArgumentException('AI 目标编号需要有效且不能重复');
            $ids[]=$id;$entries[]=['id'=>$id,'changes'=>$changes];
        }
        usort($entries,fn($a,$b)=>$a['id']<=>$b['id']);$ids=array_column($entries,'id');
        return ['version'=>2,'operation'=>$operation,...($operation==='update_items'?['updates'=>$entries]:['ids'=>$ids])];
    }
    private function aiMutationPublic(array $row):array{
        $row['tags']=json_decode($row['tags_json'],true,512,JSON_THROW_ON_ERROR);$row['custom_values']=(object)json_decode($row['custom_json'],true,512,JSON_THROW_ON_ERROR);unset($row['tags_json'],$row['custom_json']);return $row;
    }
    private function aiMutationExpected(mixed $expected):string{
        $this->aiMember();$actual=$this->localValue('ai:generation');
        if(!is_string($expected)||!preg_match('/^[a-f0-9]{32}$/D',$expected))throw new InvalidArgumentException('AI 数据代次不正确');
        if(!is_string($actual)||!hash_equals($actual,$expected))throw new AiActionException('AI_STALE_GENERATION','家庭数据已被替换，请重新预览');
        return $actual;
    }
    private function aiMutationPreview(string $generation,array $plan):array{
        $ids=$plan['operation']==='update_items'?array_column($plan['updates'],'id'):$plan['ids'];
        $rows=$this->aiRows('items','id',$ids);
        if(count($rows)!==count($ids)||array_filter($rows,fn($row)=>$row['archived_at']!==null))throw new AiActionException('AI_TARGET_CHANGED','目标不存在或已归档，请重新选择当前物品');
        $records=[];$changed=[];$needed=[];
        foreach($rows as $index=>$row){
            $before=$this->aiMutationPublic($row);$after=$row;$patch=[];
            if($plan['operation']==='update_items'){
                $patch=$plan['updates'][$index]['changes'];$merged=array_replace($before,$patch);
                $merged['custom_values']=array_replace((array)$before['custom_values'],(array)($patch['custom_values']??[]));
                [$values]=$this->prepareItem($merged);
                $prepared=array_combine(['name','location','category','state','brand','quantity','unit','min_quantity','reminder_days','due_date','purchased_date','shelf_life_days','price','season','tags_json','custom_json','note','reminder_time','updated_by'],$values);
                $actual=[];
                foreach($patch as $field=>$value){
                    $column=self::aiPatchColumns()[$field];$oldValue=$row[$column];$newValue=$prepared[$column];
                    if(in_array($column,['tags_json','custom_json'],true)){$oldValue=json_decode($oldValue,false,512,JSON_THROW_ON_ERROR);$newValue=json_decode($newValue,false,512,JSON_THROW_ON_ERROR);}
                    if(HouseholdImport::canonical($oldValue)!==HouseholdImport::canonical($newValue)){$after[$column]=$prepared[$column];$actual[$field]=$value;}
                }
                if(!$actual)continue;
                $patch=$actual;
            }
            $publicAfter=$this->aiMutationPublic($after);
            $records[]=['id'=>$row['id'],'before'=>$before,'after'=>$plan['operation']==='archive_items'?null:$publicAfter,'changes'=>(object)$patch];
            $changed[]=['before'=>$row,'after'=>$after,'patch'=>$patch];
            if($plan['operation']==='update_items'){
                foreach(['location','category','state','brand'] as $kind)if($after[$kind]!=='')$needed[$kind][$after[$kind]]=true;
                foreach($publicAfter['tags'] as $tag)$needed['tag'][$tag]=true;
            }
        }
        $metadata=$this->all('SELECT * FROM metadata ORDER BY id');
        foreach($metadata as $meta)unset($needed[$meta['kind']][$meta['value']]);
        $newMetadata=[];
        foreach($needed as $kind=>$names)foreach($names as $value=>$_)$newMetadata[]=['kind'=>$kind,'value'=>(string)$value,'fields'=>[],'custom_fields'=>[]];
        usort($newMetadata,fn($a,$b)=>strcmp($a['kind'],$b['kind'])?:strcmp($a['value'],$b['value']));
        $photos=[];foreach($ids as $id){$photo=$this->one('SELECT item_id,hash,mime FROM item_photos WHERE item_id=?',[$id]);if($photo)$photos[]=$photo;}
        $revision=$this->revision();$hash=hash('sha256',HouseholdImport::canonical(['version'=>2,'generation'=>$generation,'revision'=>$revision,'plan'=>$plan,'targets'=>$rows,'photos'=>$photos,'metadata'=>$metadata]));
        return ['public'=>['version'=>2,'operation'=>$plan['operation'],'generation'=>$generation,'revision'=>$revision,'hash'=>$hash,'can_commit'=>(bool)$records,'errors'=>[],'warnings'=>[],'summary'=>['items'=>count($records),'metadata'=>count($newMetadata),'total_quantity'=>array_sum(array_map(fn($r)=>($r['after']??$r['before'])['quantity'],$records))],'records'=>['items'=>$records,'metadata'=>$newMetadata]],'changed'=>$changed,'all_metadata'=>$metadata];
    }
    public function previewAiMutation(array $d):array{
        $plan=$this->aiMutationInput($d,false);
        return $this->transaction(fn()=>$this->aiMutationPreview($this->aiMutationExpected($d['generation']??null),$plan)['public']);
    }
    private function aiMutationRelated(array $rows):array{
        $wanted=[];foreach($rows as $row){foreach(['location','category','state','brand'] as $kind)$wanted[$kind][$row[$kind]]=true;foreach(json_decode($row['tags_json'],true,512,JSON_THROW_ON_ERROR) as $tag)$wanted['tag'][$tag]=true;}
        return array_values(array_filter($this->all('SELECT * FROM metadata ORDER BY id'),fn($row)=>isset($wanted[$row['kind']][$row['value']])));
    }
    private function aiMutationBundle(array $ids,array $relatedRows):array{
        $photos=[];$lists=[];$sources=[];
        foreach($ids as $id){
            if($photo=$this->one('SELECT item_id,hash,mime FROM item_photos WHERE item_id=?',[$id]))$photos[]=$photo;
            $lists=[...$lists,...$this->all('SELECT * FROM list_entries WHERE item_id=? ORDER BY id',[$id])];
            $sources=[...$sources,...$this->all('SELECT * FROM import_sources WHERE item_id=? ORDER BY source_key',[$id])];
        }
        return ['items'=>$this->aiRows('items','id',$ids),'history'=>$this->aiRows('item_history','item_id',$ids),'photos'=>$photos,'lists'=>$lists,'sources'=>$sources,'related_metadata'=>$this->aiMutationRelated($relatedRows)];
    }
    private function aiCancelled(string $id):?array{
        $raw=$this->localValue('ai:cancelled:'.$id);
        return $raw===null?null:json_decode($raw,true,512,JSON_THROW_ON_ERROR);
    }
    public function cancelAiMutation(string $id,array $d):array{
        if(($d['version']??null)===3)return $this->cancelAiOrganize($id,$d);
        $id=$this->aiId($id);$plan=$this->aiMutationInput($d,false);$requestHash=hash('sha256',HouseholdImport::canonical($plan));
        return $this->transaction(function()use($id,$d,$plan,$requestHash){
            $this->aiLock();$generation=$this->aiMutationExpected($d['generation']??null);
            if($old=$this->aiStored($id)){
                if(($old['receipt']['generation']??null)!==$generation||!hash_equals($old['request_hash'],$requestHash))throw new AiActionException('AI_REQUEST_CONFLICT','此请求编号已经用于其他操作');
                return ['cancelled'=>false,'request_id'=>$id,'generation'=>$generation,'operation'=>$plan['operation'],'receipt'=>$this->aiReceipt($old['receipt'])];
            }
            if($cancelled=$this->aiCancelled($id)){
                if(($cancelled['generation']??null)!==$generation||!hash_equals($cancelled['request_hash'],$requestHash))throw new AiActionException('AI_REQUEST_CONFLICT','此请求编号已经用于其他操作');
            }else $this->putLocal('ai:cancelled:'.$id,json_encode(['generation'=>$generation,'request_hash'=>$requestHash],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
            return ['cancelled'=>true,'request_id'=>$id,'generation'=>$generation,'operation'=>$plan['operation']];
        });
    }
    public function commitAiMutation(array $d):array{
        $plan=$this->aiMutationInput($d,true);$id=$this->aiId($d['request_id']??null);$requestHash=hash('sha256',HouseholdImport::canonical($plan));
        return $this->transaction(function()use($d,$plan,$id,$requestHash){
            $this->aiLock();$generation=$this->aiMutationExpected($d['generation']??null);
            if($old=$this->aiStored($id)){
                if(($old['receipt']['generation']??null)!==$generation||!hash_equals($old['request_hash'],$requestHash))throw new AiActionException('AI_REQUEST_CONFLICT','此请求编号已经用于其他操作');
                return $this->aiReceipt($old['receipt']);
            }
            if($cancelled=$this->aiCancelled($id)){
                if(($cancelled['generation']??null)!==$generation||!hash_equals($cancelled['request_hash'],$requestHash))throw new AiActionException('AI_REQUEST_CONFLICT','此请求编号已经用于其他操作');
                throw new AiActionException('AI_REQUEST_CANCELLED','此操作请求已被放弃，迟到的提交不会再执行');
            }
            $prepared=$this->aiMutationPreview($generation,$plan);$preview=$prepared['public'];
            if(!is_string($d['preview_hash']??null)||!preg_match('/^[a-f0-9]{64}$/D',$d['preview_hash']))throw new InvalidArgumentException('请先预览并确认本次操作');
            if(!hash_equals($preview['hash'],$d['preview_hash']))throw new AiActionException('AI_TARGET_CHANGED','数据在预览后已变化，请重新预览并确认');
            if(!$preview['can_commit'])throw new InvalidArgumentException('本次没有实际变化，未保存操作或撤销点');
            $before=[];$ids=[];
            foreach($prepared['changed'] as $change){
                $row=$change['before'];$before[]=$row;$ids[]=$row['id'];
                if($plan['operation']==='archive_items')$this->run('UPDATE items SET archived_at=?,updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?',[date('Y-m-d H:i:s'),$this->memberId,$row['id']]);
                else{
                    $sets=[];$args=[];foreach($change['patch'] as $field=>$_){$column=self::aiPatchColumns()[$field];$sets[]=$column.'=?';$args[]=$change['after'][$column];}
                    $this->run('UPDATE items SET '.implode(',',$sets).',updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?',[...$args,$this->memberId,$row['id']]);
                    $after=$change['after'];foreach(['location','category','state','brand'] as $kind)$this->registerItemMetadata($kind,$after[$kind]);
                    foreach(json_decode($after['tags_json'],true,512,JSON_THROW_ON_ERROR) as $tag)$this->registerItemMetadata('tag',$tag);
                }
                $this->history($row['id'],$plan['operation']==='archive_items'?'archive':'save',$plan['operation']==='archive_items'?'AI 确认归档物品':'AI 确认修改物品');
            }
            $existing=array_fill_keys(array_column($prepared['all_metadata'],'id'),true);$newMetadata=array_values(array_filter($this->all('SELECT * FROM metadata ORDER BY id'),fn($row)=>!isset($existing[$row['id']])));
            $after=$this->aiRows('items','id',$ids);$related=[...$before,...$after];
            $receipt=['version'=>2,'operation'=>$plan['operation'],'id'=>$id,'request_id'=>$id,'generation'=>$generation,'mode'=>'daily','document_hash'=>$requestHash,'status'=>'committed','created_at'=>date(DATE_ATOM),'undone_at'=>null,'item_ids'=>$ids,'metadata_ids'=>array_column($newMetadata,'id'),'items'=>array_map(fn($row)=>$this->aiMutationPublic($row),$after),'metadata'=>array_map(fn($row)=>['id'=>$row['id'],'kind'=>$row['kind'],'value'=>$row['value'],'fields'=>json_decode($row['fields_json'],true,512,JSON_THROW_ON_ERROR),'custom_fields'=>json_decode($row['custom_fields_json'],true,512,JSON_THROW_ON_ERROR)],$newMetadata),'summary'=>['items'=>count($ids),'metadata'=>count($newMetadata),'total_quantity'=>array_sum(array_column($after,'quantity'))],'warnings'=>[]];
            $this->putLocal('ai:receipt:'.$id,json_encode(['request_hash'=>$requestHash,'receipt'=>$receipt],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
            $point=['version'=>2,'operation'=>$plan['operation'],'request_id'=>$id,'generation'=>$generation,'before'=>$before,'metadata'=>$newMetadata,'related_rows'=>$related,'after'=>$this->aiMutationBundle($ids,$related)];
            $this->putLocal('ai:undo',json_encode($point,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));$this->putLocal('ai:latest',$id);$this->run("DELETE FROM local_state WHERE key='ai:household-latest'");
            return $this->aiReceipt($receipt);
        });
    }
    private function aiMutationUndoConflict(array $point):?string{
        require_once __DIR__.'/HouseholdImport.php';$ids=array_column($point['before'],'id');
        if(HouseholdImport::canonical($point['after'])!==HouseholdImport::canonical($this->aiMutationBundle($ids,$point['related_rows'])))return '本批物品、历史、图片、清单、订单或分类配置已有后续变化，不能整批撤销';
        $owned=array_fill_keys($ids,true);$wanted=[];foreach($point['metadata'] as $row)$wanted[$row['kind']][$row['value']]=true;
        if($wanted)foreach($this->all('SELECT id,location,category,state,brand,tags_json FROM items') as $row){
            if(isset($owned[$row['id']]))continue;
            foreach(['location','category','state','brand'] as $kind)if(isset($wanted[$kind][$row[$kind]]))return '本批新增资料已被其他物品使用，不能撤销';
            foreach(json_decode($row['tags_json'],true,512,JSON_THROW_ON_ERROR) as $tag)if(isset($wanted['tag'][$tag]))return '本批新增标签已被其他物品使用，不能撤销';
        }
        return null;
    }
    private function undoAiMutation(array $stored,array $point):array{
        $receipt=$stored['receipt'];
        if($reason=$this->aiMutationUndoConflict($point))throw new AiActionException('AI_UNDO_CONFLICT',$reason);
        foreach($point['before'] as $row){
            $columns=[...array_values(self::aiPatchColumns()),'archived_at'];$sets=[];$args=[];
            foreach($columns as $column){$sets[]=$column.'=?';$args[]=$row[$column];}
            $this->run('UPDATE items SET '.implode(',',$sets).',updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?',[...$args,$this->memberId,$row['id']]);
            $this->history($row['id'],$point['operation']==='archive_items'?'restore':'save',$point['operation']==='archive_items'?'撤销 AI 归档物品':'撤销 AI 修改物品');
        }
        foreach($point['metadata'] as $row)$this->run('DELETE FROM metadata WHERE id=?',[$row['id']]);
        $receipt['status']='undone';$receipt['undone_at']=date(DATE_ATOM);$stored['receipt']=$receipt;
        $this->putLocal('ai:receipt:'.$receipt['id'],json_encode($stored,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
        $this->run("DELETE FROM local_state WHERE key IN ('ai:latest','ai:undo')");
        return $this->aiReceipt($receipt);
    }
}
