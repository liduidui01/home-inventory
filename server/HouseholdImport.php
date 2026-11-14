<?php
namespace Household;

use InvalidArgumentException;

/** Append-only, optional-field-tolerant input shared with the Android adapter. */
class HouseholdImport
{
    private array $warnings=[];
    private array $errors=[];
    private string $section='';
    private int $row=0;
    public function __construct(private Store $store){}
    public static function canonical(mixed $value,string $key=''):string{
        $normalize=function(mixed $v,string $field='')use(&$normalize):mixed{
            if(is_object($v)){$values=get_object_vars($v);ksort($values,SORT_STRING);foreach($values as $k=>$child)$values[$k]=$normalize($child,(string)$k);return (object)$values;}
            if(!is_array($v))return $v;
            if($v===[]&&$field==='custom_values')return (object)[];
            if(!array_is_list($v)){ksort($v,SORT_STRING);foreach($v as $k=>$child)$v[$k]=$normalize($child,(string)$k);return (object)$v;}
            return array_map(fn($child)=>$normalize($child),$v);
        };
        return json_encode($normalize($value,$key),JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR);
    }
    private function issue(string $field,string $message,bool $error=false):void{
        $issue=['section'=>$this->section,'row'=>$this->row,'field'=>$field,'message'=>$message];if($error)$this->errors[]=$issue;else $this->warnings[]=$issue;
    }
    private function optional(array $raw,string $key,mixed $default,callable $validate):mixed{
        $value=$raw[$key]??null;if($value===null||$value==='')return $default;
        try{return $validate($value);}catch(\Throwable){$this->issue($key,'选填字段 '.$key.' 格式不正确，已忽略');return $default;}
    }
    private function text(mixed $value,bool $required=false):string{
        if(!is_string($value)&&!is_int($value)&&!is_float($value))throw new InvalidArgumentException('需要文字');$value=trim((string)$value);
        if(($required&&$value==='')||strlen($value)>500)throw new InvalidArgumentException('文字为空或太长');return $value;
    }
    private function longText(mixed $value):string{if(!is_string($value)&&!is_int($value)&&!is_float($value))throw new InvalidArgumentException('需要文字');return trim((string)$value);}
    private function integer(mixed $value,int $min=0):int{if(filter_var($value,FILTER_VALIDATE_INT)===false||(int)$value<$min||(int)$value>100000)throw new InvalidArgumentException('需要有效整数');return (int)$value;}
    private function time(mixed $value):string{if(!is_string($value)||!preg_match('/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/D',$value))throw new InvalidArgumentException('需要有效时刻');return $value;}
    private function number(mixed $value,float $min=0):float{return $this->store->number($value,$min,'数量');}
    private function rowObject(mixed $raw):array{if(!is_array($raw)||array_is_list($raw))throw new InvalidArgumentException('记录应是对象');return $raw;}
    public function preview(mixed $document):array{
        $this->warnings=[];$this->errors=[];
        if(!is_array($document)||($document['format']??null)!=='household-import'||($document['version']??null)!==1)throw new InvalidArgumentException('请选择 household-import v1 家庭整理文件');
        if(strlen(self::canonical($document))>5*1024*1024)throw new InvalidArgumentException('家庭整理文件不能超过5 MiB');
        $sourceHash=hash('sha256',self::canonical($document));$records=['metadata'=>[],'items'=>[],'reminders'=>[],'lists'=>[]];$total=0;
        foreach(array_keys($records) as $section){$rows=$document[$section]??[];if(!is_array($rows)||!array_is_list($rows))throw new InvalidArgumentException($section.' 应为数组');$total+=count($rows);foreach($rows as $row)if($section==='lists'&&is_array($row)&&isset($row['entries'])&&is_array($row['entries']))$total+=count($row['entries']);}
        if($total>20000)throw new InvalidArgumentException('一次最多导入20,000条业务记录');
        $metadata=[];foreach($this->store->state()['metadata'] as $entry)$metadata[$entry['kind']][$entry['value']]=$entry;
        $this->section='metadata';
        foreach($document['metadata']??[] as $index=>$raw){$this->row=$index+1;try{
            $raw=$this->rowObject($raw);$kind=$raw['kind']??'';if(!in_array($kind,['location','category','state','tag','brand'],true))throw new InvalidArgumentException('基础资料 kind 不正确');$value=$this->text($raw['value']??'',true);
            $fields=$this->optional($raw,'fields',[],function($v){if(!is_array($v)||!array_is_list($v))throw new InvalidArgumentException();foreach($v as $field)if(!in_array($field,Store::FIELDS,true))throw new InvalidArgumentException();return array_values(array_unique($v));});
            $custom=$this->optional($raw,'custom_fields',[],function($v){if(!is_array($v)||!array_is_list($v)||count($v)>20)throw new InvalidArgumentException();$out=[];$keys=[];foreach($v as $i=>$field){$field=$this->rowObject($field);$key=$this->text($field['key']??('field_'.($i+1)),true);if(isset($keys[$key]))throw new InvalidArgumentException();$keys[$key]=true;$type=$field['type']??'text';if(!in_array($type,['text','number','date'],true))throw new InvalidArgumentException();$out[]=['key'=>$key,'label'=>$this->text($field['label']??'',true),'type'=>$type];}return $out;});
            $record=['kind'=>$kind,'value'=>$value,'fields'=>$fields,'custom_fields'=>$custom];
            if(isset($metadata[$kind][$value])){$this->issue('value','已有同名资料，保留现有配置');continue;}
            $this->store->validateMetadata($record);$metadata[$kind][$value]=$record;$records['metadata'][]=$record;
        }catch(\Throwable $e){$this->issue('', $e->getMessage(),true);}}
        $this->section='items';$keys=[];$knownNames=array_fill_keys(array_column($this->store->state()['items'],'name'),true);
        foreach($document['items']??[] as $index=>$raw){$this->row=$index+1;try{
            $raw=$this->rowObject($raw);$name=$this->text($raw['name']??'',true);if(!array_key_exists('quantity',$raw))throw new InvalidArgumentException('物品数量不能为空');$quantity=$this->number($raw['quantity']);
            $r=['name'=>$name,'quantity'=>$quantity];
            foreach(['location','category','state','brand','unit','season','note'] as $key)$r[$key]=$this->optional($raw,$key,$key==='unit'?'件':'',fn($v)=>$key==='note'?$this->longText($v):$this->text($v));
            if($r['unit']==='')$r['unit']='件';
            if($r['category']===''||!isset($metadata['category'][$r['category']])){if($r['category']!==''&&$r['category']!=='未分类')$this->issue('category','未知分类，已放入未分类');$r['category']='未分类';}
            foreach(['min_quantity','price'] as $key)$r[$key]=$this->optional($raw,$key,null,fn($v)=>$this->number($v));
            foreach(['due_date','purchased_date'] as $key)$r[$key]=$this->optional($raw,$key,null,fn($v)=>$this->store->date($v));
            $r['shelf_life_days']=$this->optional($raw,'shelf_life_days',null,fn($v)=>$this->integer($v));
            $r['reminder_days']=$this->optional($raw,'reminder_days',$this->store->defaultReminderDays(),fn($v)=>$this->integer($v));
            $r['reminder_time']=$this->optional($raw,'reminder_time','09:00',fn($v)=>$this->time($v));
            $r['tags']=$this->optional($raw,'tags',[],function($v){if(!is_array($v)||!array_is_list($v)||count($v)>30||array_filter($v,fn($tag)=>!is_string($tag)))throw new InvalidArgumentException();return array_values(array_unique(array_filter(array_map(fn($tag)=>$this->text($tag),$v),fn($tag)=>$tag!=='')));});
            $custom=$this->optional($raw,'custom_values',[],function($v){if(!is_array($v)||($v!==[]&&array_is_list($v)))throw new InvalidArgumentException();return $v;});
            $config=$metadata['category'][$r['category']]['custom_fields']??[];$types=array_column($config,'type','key');$r['custom_values']=[];
            foreach($custom as $key=>$value){try{if($value===null||$value==='')continue;$r['custom_values'][$key]=match($types[$key]??'text'){'number'=>$this->number($value,-PHP_FLOAT_MAX),'date'=>$this->store->date($value),default=>$this->longText($value)};}catch(\Throwable){$this->issue('custom_values.'.$key,'自定义选填字段格式不正确，已忽略');}}
            if(isset($raw['key'])&&$raw['key']!==''){$key=$this->optional($raw,'key','',fn($v)=>$this->text($v,true));if($key!==''&&!isset($keys[$key])){$r['key']=$key;$keys[$key]=true;}elseif($key!=='')$this->issue('key','物品关联标识重复，已忽略');}
            // Categories declared in this file may have different field definitions.
            // Individual optional values above have already been validated.
            if(isset($knownNames[$name]))$this->issue('name','已有同名物品，本次会新增一条记录');
            $r['custom_values']=(object)$r['custom_values'];$records['items'][]=$r;
        }catch(\Throwable $e){$this->issue('', $e->getMessage(),true);}}
        $this->section='reminders';
        foreach($document['reminders']??[] as $index=>$raw){$this->row=$index+1;try{
            $raw=$this->rowObject($raw);$r=['name'=>$this->text($raw['name']??'',true),'due_date'=>$this->store->date($raw['due_date']??null)];if(!$r['due_date'])throw new InvalidArgumentException('事项日期不能为空');
            $r['reminder_days']=$this->optional($raw,'reminder_days',7,fn($v)=>$this->integer($v));$r['reminder_time']=$this->optional($raw,'reminder_time','09:00',fn($v)=>$this->time($v));$r['period_interval']=$this->optional($raw,'period_interval',1,fn($v)=>$this->integer($v,1));$r['period_unit']=$this->optional($raw,'period_unit','none',function($v){if(!in_array($v,['none','day','week','month','year'],true))throw new InvalidArgumentException();return $v;});$r['note']=$this->optional($raw,'note','',fn($v)=>$this->longText($v));$records['reminders'][]=$r;
        }catch(\Throwable $e){$this->issue('', $e->getMessage(),true);}}
        $this->section='lists';
        foreach($document['lists']??[] as $index=>$raw){$this->row=$index+1;try{
            $raw=$this->rowObject($raw);
            $kind=$this->optional($raw,'kind','outing',function($v){if(!in_array($v,Store::LIST_KINDS,true))throw new InvalidArgumentException();return $v;});
            $scene=$kind==='outfit'?null:$this->optional($raw,'scene','custom',function($v){if(!in_array($v,Store::LIST_SCENES,true))throw new InvalidArgumentException();return $v;});
            if($kind==='outfit'&&isset($raw['scene'])&&$raw['scene']!=='')$this->issue('scene','穿搭不使用出门场景，已忽略');
            $r=['name'=>$this->text($raw['name']??'',true),'note'=>$this->optional($raw,'note','',fn($v)=>$this->longText($v)),'kind'=>$kind,'scene'=>$scene,'entries'=>[]];
            $entries=$this->optional($raw,'entries',[],function($v){if(!is_array($v)||!array_is_list($v))throw new InvalidArgumentException();return $v;});
            foreach($entries as $entryIndex=>$entry){try{
                $entry=$this->rowObject($entry);
                $checked=$this->optional($entry,'checked',false,function($v){if(!is_bool($v))throw new InvalidArgumentException();return $v;});
                if($kind==='outfit'&&$checked){$this->issue('entries.checked','穿搭不使用待办勾选，已忽略');$checked=false;}
                $slot=null;
                if($kind==='outfit'){
                    $slot=$this->optional($entry,'slot','accessory',function($v){if(!in_array($v,Store::OUTFIT_SLOTS,true))throw new InvalidArgumentException();return $v;});
                    if(!isset($entry['slot'])||$entry['slot']==='')$this->issue('entries.slot','穿搭未填部位，暂放配饰');
                }elseif(isset($entry['slot'])&&$entry['slot']!=='')$this->issue('entries.slot','出门清单不使用穿搭部位，已忽略');
                $e=['title'=>$this->text($entry['title']??'',true),'quantity'=>$this->optional($entry,'quantity',1,fn($v)=>$this->number($v,0.000001)),'checked'=>$checked,'slot'=>$slot];
                $key=$this->optional($entry,'item_key','',fn($v)=>$this->text($v));if($key!==''&&isset($keys[$key]))$e['item_key']=$key;elseif($key!=='')$this->issue('entries.item_key','清单关联不存在，作为普通文字项目');
                $r['entries'][]=$e;
            }catch(\Throwable $e){$this->issue('entries.'.($entryIndex+1),$e->getMessage(),true);}}
            $records['lists'][]=$r;
        }catch(\Throwable $e){$this->issue('', $e->getMessage(),true);}}
        $summary=['metadata'=>count($records['metadata']),'items'=>count($records['items']),'reminders'=>count($records['reminders']),'lists'=>count($records['lists']),'list_entries'=>array_sum(array_map(fn($r)=>count($r['entries']),$records['lists'])),'total_quantity'=>array_sum(array_column($records['items'],'quantity'))];
        if(array_sum(array_slice($summary,0,4))===0&&!$this->errors)$this->errors[]=['section'=>'document','row'=>0,'field'=>'','message'=>'没有可新增的记录'];
        $duplicate=$this->store->one('SELECT hash FROM import_batches WHERE hash=?',[$sourceHash])!==null;
        return ['records'=>$records,'summary'=>$summary,'errors'=>$this->errors,'warnings'=>$this->warnings,'hash'=>hash('sha256',self::canonical(['document'=>$document,'records'=>$records])),'source_hash'=>$sourceHash,'duplicate'=>$duplicate,'can_commit'=>!$this->errors&&!$duplicate];
    }
    public function commit(array $d):array{
        return $this->store->transaction(function()use($d){
            $this->store->putLocal('import-write-lock','1');$preview=$this->preview($d['document']??null);
            if($preview['duplicate'])return ['count'=>0,'summary'=>$preview['summary'],'skipped'=>true,'duplicate'=>true];
            if(!is_string($d['hash']??null)||!hash_equals($preview['hash'],$d['hash']))throw new InvalidArgumentException('预览已变化，请重新预览');if($preview['errors'])throw new InvalidArgumentException('必填信息有误，请修正后重新预览');
            $this->appendRecords($preview['records']);
            $this->store->run('INSERT INTO import_batches(hash) VALUES(?)',[$preview['source_hash']]);
            return ['count'=>$preview['summary']['items'],'summary'=>$preview['summary'],'skipped'=>false,'duplicate'=>false];
        });
    }
    /** Append already validated preview records; file deduplication stays in commit(). */
    public function appendRecords(array $records):array{
        return $this->store->transaction(function()use($records){
            // Take the write lock before observing metadata so this difference
            // includes only this batch, including saveItem's implicit metadata.
            $this->store->putLocal('import-write-lock','1');
            $before=array_fill_keys(array_column($this->store->all('SELECT id FROM metadata'),'id'),true);
            foreach($records['metadata'] as $record)$this->store->saveMetadata($record);
            $items=[];$ids=[];
            foreach($records['items'] as $record){
                $record['custom_values']=(array)$record['custom_values'];$result=$this->store->saveItem($record);
                $ids[]=(int)$result['id'];if(isset($record['key']))$items[$record['key']]=$result['id'];
            }
            $reminders=[];$lists=[];$entries=[];
            foreach($records['reminders'] as $record)$reminders[]=(int)$this->store->saveReminder($record)['id'];
            foreach($records['lists'] as $record){
                foreach($record['entries'] as &$entry)$entry['item_id']=isset($entry['item_key'])?($items[$entry['item_key']]??null):null;unset($entry);
                $list=(int)$this->store->saveList($record)['id'];$lists[]=$list;
                foreach($this->store->all('SELECT id FROM list_entries WHERE list_id=? ORDER BY id',[$list]) as $entry)$entries[]=(int)$entry['id'];
            }
            $metadata=[];foreach($this->store->all('SELECT id FROM metadata ORDER BY id') as $row)if(!isset($before[$row['id']]))$metadata[]=(int)$row['id'];
            return ['item_ids'=>$ids,'metadata_ids'=>$metadata,'reminder_ids'=>$reminders,'list_ids'=>$lists,'list_entry_ids'=>$entries];
        });
    }
}
