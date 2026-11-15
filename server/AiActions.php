<?php
namespace Household;

use InvalidArgumentException;

class AiActionException extends InvalidArgumentException
{
    public function __construct(public string $codeName,string $message,public int $status=409){parent::__construct($message);}
}

/** Local receipts and one subset undo point; never credentials or a family snapshot. */
trait AiActions
{
    private function aiLock():void{$this->putLocal('ai:write-lock','1');}
    private function aiGeneration():string{
        $value=$this->localValue('ai:generation');
        if($value===null){$value=bin2hex(random_bytes(16));$this->putLocal('ai:generation',$value);}
        if(!preg_match('/^[a-f0-9]{32}$/D',$value))throw new \RuntimeException('AI local generation is invalid');
        return $value;
    }
    private function aiMember():void{
        if(!$this->memberActive($this->memberId))throw new AiActionException('AI_ACCESS_DENIED','成员已被移除，不能继续登记或撤销',403);
    }
    public function aiContext():array{
        return $this->transaction(function(){$this->aiLock();$this->aiMember();return ['generation'=>$this->aiGeneration(),'intent_version'=>2,'supported_operations'=>['ask','query','add_items','setup_draft','update_items','archive_items'],'features'=>['organizer_full','household_tools_v4']];});
    }
    public function resetAiGeneration():void{
        $this->transaction(function(){
            $this->aiLock();$this->putLocal('ai:generation',bin2hex(random_bytes(16)));
            $this->run("DELETE FROM local_state WHERE key IN ('ai:latest','ai:undo')");
        });
    }
    private function aiExpected(mixed $expected):string{
        $current=$this->aiGeneration();
        if(!is_string($expected)||!preg_match('/^[a-f0-9]{32}$/D',$expected))throw new InvalidArgumentException('AI 数据代次不正确，请重新读取');
        if(!hash_equals($current,$expected))throw new AiActionException('AI_STALE_GENERATION','家庭数据已被替换，请重新整理后再登记');
        return $current;
    }
    private function aiId(mixed $id):string{
        if(!is_string($id)||!preg_match('/^[a-zA-Z0-9_-]{1,80}$/D',$id))throw new InvalidArgumentException('AI 请求编号不正确');
        return $id;
    }
    private function aiKeys(array $data,array $allowed):void{
        if(array_diff(array_keys($data),$allowed))throw new InvalidArgumentException('AI 数据包含不支持的字段');
    }
    private function aiOrganizeScalars(array $row,array $structures=[],bool $checked=false):void{
        foreach($row as $key=>$value){
            if(in_array($key,$structures,true))continue;
            if($value!==null&&!is_string($value)&&!is_int($value)&&!(is_float($value)&&is_finite($value))&&!($checked&&$key==='checked'&&is_bool($value)))throw new InvalidArgumentException('AI 整理字段不能包含嵌套数据或不支持的值');
        }
    }
    private function aiDocument(mixed $document,string $mode):array{
        if(!is_array($document)||array_is_list($document))throw new InvalidArgumentException('AI 整理文档应为对象');
        $this->aiKeys($document,['format','version','metadata','items','reminders','lists']);
        if(($document['format']??null)!=='household-import'||($document['version']??null)!==1)throw new InvalidArgumentException('AI 整理文档版本不正确');
        if($mode==='organize'){
            foreach(['metadata','items','reminders','lists'] as $section)if(!array_key_exists($section,$document))$document[$section]=[];
            if(is_array($document['lists']))foreach($document['lists'] as &$list)if(is_array($list)&&!array_key_exists('entries',$list))$list['entries']=[];unset($list);
        }
        if(strlen(HouseholdImport::canonical($document))>5*1024*1024)throw new InvalidArgumentException('AI 整理文档不能超过5 MiB');
        foreach(['metadata','items','reminders','lists'] as $section){
            if($mode==='organize'&&$document[$section]===null)throw new InvalidArgumentException($section.' 应为数组');
            if(!is_array($document[$section]??[])||!array_is_list($document[$section]??[]))throw new InvalidArgumentException($section.' 应为数组');
            if($mode!=='organize'&&in_array($section,['reminders','lists'],true)&&($document[$section]??[])!==[])throw new InvalidArgumentException('AI 本次只支持物品和收纳资料');
        }
        $metadata=$document['metadata']??[];$items=$document['items']??[];$count=count($metadata)+count($items)+count($document['reminders']??[])+count($document['lists']??[]);
        foreach($document['lists']??[] as $list)if(is_array($list)&&is_array($list['entries']??null))$count+=count($list['entries']);
        if($count===0||$count>20000||($mode==='daily'&&!$items))throw new InvalidArgumentException('AI 整理文档需要有效记录，一次最多20,000条');
        foreach($metadata as $row){
            if(!is_array($row)||array_is_list($row))throw new InvalidArgumentException('AI 基础资料应为对象');
            $this->aiKeys($row,['kind','value','fields','custom_fields']);
            if(!in_array($row['kind']??null,['location','category','state','tag','brand'],true)||!is_string($row['value']??null)||trim($row['value'])==='')throw new InvalidArgumentException('AI 基础资料名称或类型不正确');
            if($mode==='organize'){
                $this->aiOrganizeScalars($row,['fields','custom_fields']);
                if(isset($row['fields'])&&(!is_array($row['fields'])||!array_is_list($row['fields'])||array_filter($row['fields'],fn($field)=>!is_string($field))))throw new InvalidArgumentException('AI 分类字段应为文字数组');
                if(isset($row['custom_fields'])){
                    if(!is_array($row['custom_fields'])||!array_is_list($row['custom_fields']))throw new InvalidArgumentException('AI 自定义字段应为数组');
                    foreach($row['custom_fields'] as $field){if(!is_array($field)||array_is_list($field))throw new InvalidArgumentException('AI 自定义字段应为对象');$this->aiOrganizeScalars($field);}
                }
            }
            if(is_array($row['custom_fields']??null))foreach($row['custom_fields'] as $field){
                if(is_array($field)){
                    $this->aiKeys($field,['key','label','type']);
                    if(is_string($field['key']??null)&&$this->aiSensitiveKey($field['key']))throw new InvalidArgumentException('AI 自定义字段不能包含凭据、权限或图片');
                }
            }
        }
        foreach($items as $row){
            if(!is_array($row)||array_is_list($row))throw new InvalidArgumentException('AI 物品应为对象');
            $this->aiKeys($row,explode(' ','key name quantity location category state brand unit min_quantity reminder_days reminder_time due_date purchased_date shelf_life_days price season tags custom_values note'));
            $quantity=$row['quantity']??null;
            if(!is_string($row['name']??null)||trim($row['name'])===''||(!is_int($quantity)&&!is_float($quantity))||!is_finite((float)$quantity)||$quantity<0)throw new InvalidArgumentException('AI 物品需要名称和有效的实际数量');
            if($mode==='organize'){
                $this->aiOrganizeScalars($row,['tags','custom_values']);
                if(isset($row['tags'])&&(!is_array($row['tags'])||!array_is_list($row['tags'])||array_filter($row['tags'],fn($tag)=>!is_string($tag))))throw new InvalidArgumentException('AI 标签应为文字数组');
            }
            if(isset($row['custom_values'])){
                $custom=$row['custom_values'];if(is_object($custom))$custom=get_object_vars($custom);
                if(!is_array($custom)||($custom!==[]&&array_is_list($custom)))throw new InvalidArgumentException('AI 自定义字段应为对象');
                if($mode==='organize')$this->aiOrganizeScalars($custom);
                foreach($custom as $key=>$value)if($this->aiSensitiveKey((string)$key)||(!is_scalar($value)&&$value!==null))throw new InvalidArgumentException('AI 自定义字段不能包含嵌套数据、凭据、权限或图片');
            }
        }
        foreach($document['reminders']??[] as $row){
            if(!is_array($row)||array_is_list($row))throw new InvalidArgumentException('AI 提醒事项应为对象');
            $this->aiKeys($row,explode(' ','name due_date reminder_days reminder_time period_interval period_unit note'));
            $this->aiOrganizeScalars($row);
            if(!is_string($row['name']??null)||trim($row['name'])===''||!is_string($row['due_date']??null)||trim($row['due_date'])==='')throw new InvalidArgumentException('AI 提醒事项需要名称和日期');
        }
        foreach($document['lists']??[] as $row){
            if(!is_array($row)||array_is_list($row))throw new InvalidArgumentException('AI 清单应为对象');
            $this->aiKeys($row,['name','note','kind','scene','entries']);
            $this->aiOrganizeScalars($row,['entries']);
            if(!is_string($row['name']??null)||trim($row['name'])==='')throw new InvalidArgumentException('AI 清单需要名称');
            if(!is_array($row['entries'])||!array_is_list($row['entries']))throw new InvalidArgumentException('AI 清单项目应为数组');
            foreach($row['entries']??[] as $entry){
                if(!is_array($entry)||array_is_list($entry))throw new InvalidArgumentException('AI 清单项目应为对象');
                $this->aiKeys($entry,['title','quantity','checked','slot','item_key']);
                $this->aiOrganizeScalars($entry,[],true);
                if(!is_string($entry['title']??null)||trim($entry['title'])==='')throw new InvalidArgumentException('AI 清单项目需要名称');
            }
        }
        return $document;
    }
    private function aiSensitiveKey(string $key):bool{return (bool)preg_match('/api.?key|secret|password|token|credential|auth|permission|admin|owner|photo|image/i',$key);}
    private function aiInput(array $d,bool $commit):array{
        $organize=($d['version']??null)===3;
        $this->aiKeys($d,[...($organize?['version']:[]),'generation','mode','document',...($commit?['request_id','preview_hash']:[])]);
        $mode=$d['mode']??null;if($organize?$mode!=='organize':!in_array($mode,['daily','setup'],true))throw new InvalidArgumentException('AI 整理模式不正确');
        require_once __DIR__.'/HouseholdImport.php';
        return [$mode,$this->aiDocument($d['document']??null,$mode)];
    }
    private function aiPreview(string $generation,string $mode,array $document):array{
        $preview=(new HouseholdImport($this))->preview($document);
        $preview['duplicate']=false;$preview['can_commit']=!$preview['errors'];
        $preview['hash']=hash('sha256',HouseholdImport::canonical([...($mode==='organize'?['version'=>3]:[]),'generation'=>$generation,'mode'=>$mode,'document'=>$document,'records'=>$preview['records']]));
        return [...($mode==='organize'?['version'=>3]:[]),...$preview,'generation'=>$generation,'mode'=>$mode];
    }
    public function previewAiAction(array $d):array{
        if(($d['version']??null)===2)return $this->previewAiMutation($d);
        [$mode,$document]=$this->aiInput($d,false);
        return $this->transaction(function()use($d,$mode,$document){
            $this->aiLock();$this->aiMember();$generation=$this->aiExpected($d['generation']??null);
            return $this->aiPreview($generation,$mode,$document);
        });
    }
    private function aiStored(string $id):?array{
        $raw=$this->localValue('ai:receipt:'.$id);
        return $raw===null?null:json_decode($raw,true,512,JSON_THROW_ON_ERROR);
    }
    private function aiRows(string $table,string $column,array $ids):array{
        $rows=[];
        foreach(array_chunk($ids,400) as $chunk)$rows=[...$rows,...$this->all("SELECT * FROM $table WHERE $column IN (".implode(',',array_fill(0,count($chunk),'?')).') ORDER BY id',$chunk)];
        return $rows;
    }
    private function aiAppendRequestHash(string $mode,array $document):string{
        return hash('sha256',HouseholdImport::canonical([...($mode==='organize'?['version'=>3]:[]),'mode'=>$mode,'document'=>$document]));
    }
    private function cancelAiOrganize(string $id,array $d):array{
        $id=$this->aiId($id);[$mode,$document]=$this->aiInput($d,false);$requestHash=$this->aiAppendRequestHash($mode,$document);
        return $this->transaction(function()use($id,$d,$mode,$requestHash){
            $this->aiLock();$this->aiMember();$generation=$this->aiExpected($d['generation']??null);
            $result=['version'=>3,'cancelled'=>true,'request_id'=>$id,'generation'=>$generation,'mode'=>$mode];
            if($old=$this->aiStored($id)){
                if(($old['receipt']['generation']??null)!==$generation||!hash_equals($old['request_hash'],$requestHash))throw new AiActionException('AI_REQUEST_CONFLICT','此请求编号已经用于其他操作');
                return [...$result,'cancelled'=>false,'receipt'=>$this->aiReceipt($old['receipt'])];
            }
            if($cancelled=$this->aiCancelled($id)){
                if(($cancelled['generation']??null)!==$generation||!hash_equals($cancelled['request_hash'],$requestHash))throw new AiActionException('AI_REQUEST_CONFLICT','此请求编号已经用于其他操作');
            }else $this->putLocal('ai:cancelled:'.$id,json_encode(['generation'=>$generation,'request_hash'=>$requestHash],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
            return $result;
        });
    }
    public function commitAiAction(array $d):array{
        if(($d['version']??null)===2)return $this->commitAiMutation($d);
        [$mode,$document]=$this->aiInput($d,true);$id=$this->aiId($d['request_id']??null);
        $requestHash=$this->aiAppendRequestHash($mode,$document);
        return $this->transaction(function()use($d,$mode,$document,$id,$requestHash){
            $this->aiLock();$this->aiMember();$generation=$this->aiExpected($d['generation']??null);
            if($old=$this->aiStored($id)){
                if(($old['receipt']['generation']??null)!==$generation)throw new AiActionException('AI_REQUEST_CONFLICT','此请求编号属于旧家庭数据，请使用新编号');
                if(!hash_equals($old['request_hash'],$requestHash))throw new AiActionException('AI_REQUEST_CONFLICT','此请求编号已用于其他内容，请重新登记');
                return $this->aiReceipt($old['receipt']);
            }
            if($cancelled=$this->aiCancelled($id)){
                if($mode==='organize'&&($cancelled['generation']??null)===$generation&&hash_equals($cancelled['request_hash'],$requestHash))throw new AiActionException('AI_REQUEST_CANCELLED','此操作请求已被放弃，迟到的提交不会再执行');
                throw new AiActionException('AI_REQUEST_CONFLICT','此请求编号已被其他操作使用，请使用新编号');
            }
            $preview=$this->aiPreview($generation,$mode,$document);
            if(!is_string($d['preview_hash']??null)||!preg_match('/^[a-f0-9]{64}$/D',$d['preview_hash']))throw new InvalidArgumentException('请先核对 AI 预览再登记');
            if(!hash_equals($preview['hash'],$d['preview_hash']))throw new AiActionException('AI_PREVIEW_CHANGED','AI 预览已变化，请重新核对');
            if(!$preview['can_commit'])throw new InvalidArgumentException('AI 必填信息有误或没有新增记录，请修正后重新预览');
            $created=(new HouseholdImport($this))->appendRecords($preview['records']);
            $items=$this->aiRows('items','id',$created['item_ids']);$metadata=$this->aiRows('metadata','id',$created['metadata_ids']);
            $summary=$preview['summary'];$summary['items']=count($items);$summary['metadata']=count($metadata);$summary['total_quantity']=array_sum(array_column($items,'quantity'));
            $publicItems=array_map(function($row){$row['tags']=json_decode($row['tags_json'],true,512,JSON_THROW_ON_ERROR);$row['custom_values']=(object)json_decode($row['custom_json'],true,512,JSON_THROW_ON_ERROR);unset($row['tags_json'],$row['custom_json']);return $row;},$items);
            $publicMetadata=array_map(fn($row)=>['id'=>$row['id'],'kind'=>$row['kind'],'value'=>$row['value'],'fields'=>json_decode($row['fields_json'],true,512,JSON_THROW_ON_ERROR),'custom_fields'=>json_decode($row['custom_fields_json'],true,512,JSON_THROW_ON_ERROR)],$metadata);
            $receipt=['id'=>$id,'request_id'=>$id,'generation'=>$generation,'mode'=>$mode,'document_hash'=>hash('sha256',HouseholdImport::canonical($preview['records'])),'status'=>'committed','created_at'=>date(DATE_ATOM),'undone_at'=>null,'item_ids'=>$created['item_ids'],'metadata_ids'=>$created['metadata_ids'],'items'=>$publicItems,'metadata'=>$publicMetadata,'summary'=>$summary,'warnings'=>$preview['warnings']];
            $point=['request_id'=>$id,'generation'=>$generation,'items'=>$items,'metadata'=>$metadata,'item_history'=>$this->aiRows('item_history','item_id',$created['item_ids'])];
            if($mode==='organize'){
                $reminders=$this->aiRows('reminders','id',$created['reminder_ids']);$lists=$this->aiRows('lists','id',$created['list_ids']);$entries=$this->aiRows('list_entries','id',$created['list_entry_ids']);
                $byList=[];foreach($entries as $entry)$byList[$entry['list_id']][]=$entry;
                $publicLists=array_map(fn($list)=>[...$list,'entries'=>$byList[$list['id']]??[]],$lists);
                $receipt=[...$receipt,'version'=>3,'reminder_ids'=>$created['reminder_ids'],'list_ids'=>$created['list_ids'],'reminders'=>$reminders,'lists'=>$publicLists];
                foreach(['reminders'=>count($reminders),'lists'=>count($lists),'list_entries'=>count($entries)] as $key=>$count)$receipt['summary'][$key]=$count;
                $point=[...$point,'version'=>3,'reminders'=>$reminders,'lists'=>$lists,'list_entries'=>$entries,'reminder_logs'=>$this->aiRows('reminder_logs','reminder_id',$created['reminder_ids']),'reminder_series'=>$this->aiRows('reminders','series_id',array_values(array_unique(array_column($reminders,'series_id'))))];
            }
            $this->putLocal('ai:receipt:'.$id,json_encode(['request_hash'=>$requestHash,'receipt'=>$receipt],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
            $this->putLocal('ai:undo',json_encode($point,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
            $this->putLocal('ai:latest',$id);$this->run("DELETE FROM local_state WHERE key='ai:household-latest'");
            return $this->aiReceipt($receipt);
        });
    }
    private function aiUndoConflict(array $point,array $ownedLists=[]):?string{
        require_once __DIR__.'/HouseholdImport.php';
        $items=$point['items'];$metadata=$point['metadata'];$ids=array_column($items,'id');
        if(HouseholdImport::canonical($items)!==HouseholdImport::canonical($this->aiRows('items','id',$ids)))return '本批物品已被修改或删除，不能整批撤销';
        if(HouseholdImport::canonical($point['item_history'])!==HouseholdImport::canonical($this->aiRows('item_history','item_id',$ids)))return '本批物品已有后续操作记录，不能整批撤销';
        foreach(['item_photos','import_sources'] as $table)foreach(array_chunk($ids,400) as $chunk){
            if($this->one("SELECT item_id FROM $table WHERE item_id IN (".implode(',',array_fill(0,count($chunk),'?')).') LIMIT 1',$chunk))return '本批物品已有图片、清单或订单关联，不能整批撤销';
        }
        foreach(array_chunk($ids,400) as $chunk)foreach($this->all('SELECT list_id FROM list_entries WHERE item_id IN ('.implode(',',array_fill(0,count($chunk),'?')).')',$chunk) as $entry){
            if(!isset($ownedLists[$entry['list_id']]))return '本批物品已有图片、清单或订单关联，不能整批撤销';
        }
        if(HouseholdImport::canonical($metadata)!==HouseholdImport::canonical($this->aiRows('metadata','id',array_column($metadata,'id'))))return '本批新增资料已被修改或删除，不能整批撤销';
        if($metadata){
            $owned=array_fill_keys($ids,true);$wanted=[];
            foreach($metadata as $row)$wanted[$row['kind']][$row['value']]=true;
            foreach($this->all('SELECT id,location,category,state,brand,tags_json FROM items') as $row){
                if(isset($owned[$row['id']]))continue;
                foreach(['location','category','state','brand'] as $kind)if(isset($wanted[$kind][$row[$kind]]))return '本批新增资料已被其他物品使用，不能整批撤销';
                foreach(json_decode($row['tags_json'],true,512,JSON_THROW_ON_ERROR) as $tag)if(isset($wanted['tag'][$tag]))return '本批新增标签已被其他物品使用，不能整批撤销';
            }
        }
        return null;
    }
    private function aiOrganizeUndoConflict(array $point):?string{
        require_once __DIR__.'/HouseholdImport.php';
        $reminderIds=array_column($point['reminders'],'id');$listIds=array_column($point['lists'],'id');
        foreach(['reminders'=>$this->aiRows('reminders','id',$reminderIds),'reminder_logs'=>$this->aiRows('reminder_logs','reminder_id',$reminderIds),'reminder_series'=>$this->aiRows('reminders','series_id',array_values(array_unique(array_column($point['reminders'],'series_id'))))] as $key=>$rows){
            if(HouseholdImport::canonical($point[$key])!==HouseholdImport::canonical($rows))return '本批事项已被修改、完成、续期或关联后续记录，不能整批撤销';
        }
        foreach(['lists'=>$this->aiRows('lists','id',$listIds),'list_entries'=>$this->aiRows('list_entries','list_id',$listIds)] as $key=>$rows){
            if(HouseholdImport::canonical($point[$key])!==HouseholdImport::canonical($rows))return '本批清单或清单项目已有后续变化，不能整批撤销';
        }
        return $this->aiUndoConflict($point,array_fill_keys($listIds,true));
    }
    private function aiReceipt(array $receipt):array{
        // PHP's associative JSON decoder maps an empty object to []; keep the
        // item field contract stable across process restarts and receipt replay.
        foreach($receipt['items'] as &$item)$item['custom_values']=(object)$item['custom_values'];unset($item);
        $reason=null;$canUndo=false;
        if($receipt['status']==='undone')$reason='本批已经撤销';
        elseif($this->localValue('ai:latest')!==$receipt['request_id'])$reason='已有更新的 AI 登记或本批撤销资格已失效';
        else{
            $raw=$this->localValue('ai:undo');$point=$raw===null?null:json_decode($raw,true,512,JSON_THROW_ON_ERROR);
            if(!$point||$point['request_id']!==$receipt['request_id']||$point['generation']!==$receipt['generation'])$reason='本批撤销点已失效';
            else{$reason=match($point['version']??1){2=>$this->aiMutationUndoConflict($point),3=>$this->aiOrganizeUndoConflict($point),default=>$this->aiUndoConflict($point)};$canUndo=$reason===null;}
        }
        return [...$receipt,'can_undo'=>$canUndo,'undo_reason'=>$reason];
    }
    public function aiAction(string $id,?string $generation=null):array{
        $id=$this->aiId($id);
        return $this->transaction(function()use($id,$generation){
            $this->aiLock();$this->aiMember();$current=$generation===null?$this->aiGeneration():$this->aiExpected($generation);
            $stored=$this->aiStored($id);if(!$stored){
                $cancelled=$this->aiCancelled($id);
                if($cancelled&&($cancelled['generation']??null)===$current)throw new AiActionException('AI_REQUEST_CANCELLED','此操作请求已被放弃，迟到的提交不会再执行');
                throw new AiActionException('AI_ACTION_NOT_FOUND','没有找到此 AI 登记回执',404);
            }
            if($stored['receipt']['generation']!==$current)throw new AiActionException('AI_STALE_GENERATION','此回执属于替换前的家庭数据');
            return $this->aiReceipt($stored['receipt']);
        });
    }
    public function undoAiAction(string $id,array $d):array{
        $id=$this->aiId($id);$this->aiKeys($d,['generation']);
        return $this->transaction(function()use($id,$d){
            $this->aiLock();$this->aiMember();$generation=$this->aiExpected($d['generation']??null);
            $stored=$this->aiStored($id);if(!$stored)throw new AiActionException('AI_ACTION_NOT_FOUND','没有找到此 AI 登记回执',404);
            $receipt=$stored['receipt'];if($receipt['generation']!==$generation)throw new AiActionException('AI_STALE_GENERATION','此回执属于替换前的家庭数据');
            if($receipt['status']==='undone')return $this->aiReceipt($receipt);
            if($this->localValue('ai:latest')!==$id)throw new AiActionException('AI_NOT_LATEST','只能撤销最近一批 AI 登记');
            $point=json_decode($this->localValue('ai:undo')??'null',true,512,JSON_THROW_ON_ERROR);
            if(!$point||$point['request_id']!==$id||$point['generation']!==$generation)throw new AiActionException('AI_UNDO_CONFLICT','本批撤销点已失效');
            if(($point['version']??1)===2)return $this->undoAiMutation($stored,$point);
            if($reason=($point['version']??1)===3?$this->aiOrganizeUndoConflict($point):$this->aiUndoConflict($point))throw new AiActionException('AI_UNDO_CONFLICT',$reason);
            if(($point['version']??1)===3){
                foreach($point['list_entries'] as $entry)$this->run('DELETE FROM list_entries WHERE id=?',[$entry['id']]);
                foreach($receipt['list_ids'] as $list)$this->run('DELETE FROM lists WHERE id=?',[$list]);
                foreach($receipt['reminder_ids'] as $reminder)$this->run('DELETE FROM reminders WHERE id=?',[$reminder]);
            }
            foreach($receipt['item_ids'] as $item)$this->run('DELETE FROM items WHERE id=?',[$item]);
            foreach($receipt['metadata_ids'] as $metadata)$this->run('DELETE FROM metadata WHERE id=?',[$metadata]);
            $receipt['status']='undone';$receipt['undone_at']=date(DATE_ATOM);$stored['receipt']=$receipt;
            $this->putLocal('ai:receipt:'.$id,json_encode($stored,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
            $this->run("DELETE FROM local_state WHERE key IN ('ai:latest','ai:undo')");
            return $this->aiReceipt($receipt);
        });
    }
}
