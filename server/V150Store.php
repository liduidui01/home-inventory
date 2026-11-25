<?php
namespace Household;

use InvalidArgumentException;

/** Household data additions; authorization and recovery stay device-local. */
trait V150Store
{
    public const DEFAULT_UNITS=['件','个','盒','瓶','包','袋','套','双','克','千克','毫升','升','厘米','米'];
    private const BACKUP_TABLES=['settings','members','metadata','items','item_history','reminders','reminder_logs','lists','list_entries','import_sources','item_photos','import_batches'];
    private function reminderTime(mixed $value,bool $optional=false):string{
        if($value===null||$value==='')return $optional?'':'09:00';
        if(!is_string($value)||!preg_match('/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/D',$value))throw new InvalidArgumentException('提醒时刻应为 HH:mm');
        return $value;
    }
    private function normalizeUnits(mixed $value):array{
        if(!is_array($value)||!array_is_list($value)||count($value)>100)throw new InvalidArgumentException('常用单位应为最多100项的列表');
        $units=[];foreach($value as $unit){if(!is_string($unit)||trim($unit)===''||preg_match_all('/./us',$unit)>50)throw new InvalidArgumentException('单位须为1至50字的文字');$units[]=trim($unit);}return array_values(array_unique($units));
    }
    public function units():array{$raw=$this->setting('units');return $raw===null?self::DEFAULT_UNITS:$this->normalizeUnits($this->jsonArray($raw,'常用单位'));}
    public function batchItems(array $d):array{
        $operation=$d['operation']??'';if(!in_array($operation,['archive','delete'],true))throw new InvalidArgumentException('批量操作不正确');
        $ids=$this->itemIds($d['ids']??null);if(!$ids)throw new InvalidArgumentException('请选择物品');
        return $this->transaction(function()use($d,$ids,$operation){
            $this->putLocal('batch-write-lock','1');
            if(isset($d['expected_revision'])&&(!is_string($d['expected_revision'])||!hash_equals($this->revision(),$d['expected_revision'])))throw new InvalidArgumentException('本地数据已变化，请重新确认');
            foreach($ids as $id){$item=$this->one('SELECT id,archived_at FROM items WHERE id=?',[$id]);if(!$item||($operation==='archive'?($item['archived_at']!==null):($item['archived_at']===null)))throw new InvalidArgumentException('部分物品已变化，请刷新后重新选择');}
            foreach($ids as $id){if($operation==='archive')$this->archive($id,true);else $this->deleteItem($id);}return ['count'=>count($ids),'operation'=>$operation];
        });
    }
    private function itemIds(mixed $raw):array{
        if(!is_array($raw)||!array_is_list($raw)||count($raw)>20000)throw new InvalidArgumentException('物品编号列表不正确');$ids=[];
        foreach($raw as $id){if(!is_int($id)||$id<1)throw new InvalidArgumentException('物品编号不正确');$ids[]=$id;}sort($ids,SORT_NUMERIC);return array_values(array_unique($ids));
    }
    public function clearArchive(array $d):array{
        $ids=$this->itemIds($d['expected_ids']??null);
        return $this->transaction(function()use($ids){$this->putLocal('batch-write-lock','1');$current=array_map('intval',array_column($this->all('SELECT id FROM items WHERE archived_at IS NOT NULL ORDER BY id'),'id'));if($current!==$ids)throw new InvalidArgumentException('归档物品已变化，请重新确认清空');if($current)$this->batchItems(['operation'=>'delete','ids'=>$current]);return ['count'=>count($current),'deleted'=>true];});
    }
    /** Validate the exact bytes retained and shared, rather than trusting MIME. */
    private function decodePhoto(mixed $d):array{
        if(!is_array($d)||($d['mime']??null)!=='image/jpeg'||!is_string($d['data']??null)||strlen($d['data'])>131072)throw new InvalidArgumentException('请选择压缩后的 JPEG 图片（最多96 KiB）');
        $bytes=base64_decode($d['data'],true);if($bytes===false||$bytes===''||strlen($bytes)>98304)throw new InvalidArgumentException('图片内容为空、损坏或超过96 KiB');
        if(!str_starts_with($bytes,"\xFF\xD8")||!str_ends_with($bytes,"\xFF\xD9"))throw new InvalidArgumentException('图片不是完整 JPEG');
        $info=@getimagesizefromstring($bytes);if(!$info||$info[2]!==IMAGETYPE_JPEG||$info[0]<1||$info[1]<1||max($info[0],$info[1])>960)throw new InvalidArgumentException('图片尺寸应不超过960像素');
        // Canvas/native re-encoding removes source metadata. Reject APP1/APP13/COM
        // if a client bypasses the compressor, including GPS/EXIF/XMP/IPTC.
        $offset=2;$size=strlen($bytes);
        while($offset<$size){
            if(ord($bytes[$offset])!==255)throw new InvalidArgumentException('JPEG 数据损坏');while($offset<$size&&ord($bytes[$offset])===255)$offset++;
            if($offset>=$size)throw new InvalidArgumentException('JPEG 数据损坏');$marker=ord($bytes[$offset++]);
            if($marker===0xDA||$marker===0xD9)break;
            if(($marker>=0xE1&&$marker<=0xEF)||$marker===0xFE)throw new InvalidArgumentException('图片含原始拍摄信息，请重新选择以压缩处理');
            if($marker===0x01||($marker>=0xD0&&$marker<=0xD7))continue;
            if($offset+2>$size)throw new InvalidArgumentException('JPEG 数据损坏');$length=unpack('n',substr($bytes,$offset,2))[1];if($length<2||$offset+$length>$size)throw new InvalidArgumentException('JPEG 数据损坏');$offset+=$length;
        }
        return ['mime'=>'image/jpeg','data'=>$bytes,'hash'=>hash('sha256',$bytes)];
    }
    private function writePhoto(int $id,?array $photo):void{
        if($photo===null){$this->run('DELETE FROM item_photos WHERE item_id=?',[$id]);return;}
        $statement=$this->db->prepare('INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?) ON CONFLICT(item_id) DO UPDATE SET mime=excluded.mime,data=excluded.data,hash=excluded.hash');
        $statement->bindValue(1,$id,\PDO::PARAM_INT);$statement->bindValue(2,$photo['mime'],\PDO::PARAM_STR);$statement->bindValue(3,$photo['data'],\PDO::PARAM_LOB);$statement->bindValue(4,$photo['hash'],\PDO::PARAM_STR);$statement->execute();
    }
    public function photo(int $id):?array{$row=$this->one('SELECT mime,data,hash FROM item_photos WHERE item_id=?',[$id]);if($row)$row['data']=base64_encode($row['data']);return $row;}
    public function savePhoto(int $id,?array $d):array{
        $photo=$d===null?null:$this->decodePhoto($d);
        return $this->transaction(function()use($id,$photo){if(!$this->one('SELECT id FROM items WHERE id=?',[$id]))throw new InvalidArgumentException('物品不存在');$this->writePhoto($id,$photo);$this->run('UPDATE items SET updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?',[$this->memberId,$id]);$this->history($id,'photo',$photo===null?'移除物品主图':'保存物品主图');return ['saved'=>true,'photo_hash'=>$photo['hash']??null];});
    }
    private function backupCurrent():array{
        return $this->transaction(function(){
            $data=[];$version=4;
            foreach(self::BACKUP_TABLES as $table){
                $data[$table]=$this->all("SELECT * FROM $table");
                if($table==='item_photos')foreach($data[$table] as &$row)$row['data']=base64_encode($row['data']);
                if($table==='reminders')foreach($data[$table] as &$row){
                    if($row['due_date']===''||$row['reminder_time']===''||$row['sort_order']!==null)$version=5;
                    if($row['sort_order']===null)unset($row['sort_order']);
                }
                if($table==='reminder_logs')foreach($data[$table] as $log)if($log['scheduled_date']==='')$version=5;
                unset($row);
            }
            return ['format'=>'household-backup','version'=>$version,'exported_at'=>date(DATE_ATOM),'data'=>$data];
        });
    }
    private function restoreCurrent(array $body):array{
        if(($body['format']??'')!=='household-backup'||!in_array($body['version']??0,[1,2,3,4,5],true)||!is_array($body['data']??null))throw new InvalidArgumentException('不是此应用的完整备份，较新格式请升级应用');
        if($body['version']===1)$body['data']['import_sources']=[];
        if($body['version']<3){$body['data']['item_photos']=[];$body['data']['import_batches']=[];foreach(['items','reminders'] as $table){foreach($body['data'][$table]??[] as $index=>$row){$row['reminder_time']='09:00';$body['data'][$table][$index]=$row;}}}
        if($body['version']<4){
            foreach($body['data']['lists']??[] as $index=>$row){$row['kind']='outing';$row['scene']='custom';$body['data']['lists'][$index]=$row;}
            foreach($body['data']['list_entries']??[] as $index=>$row){$row['slot']=null;$body['data']['list_entries'][$index]=$row;}
        }
        foreach(self::BACKUP_TABLES as $table)if(!is_array($body['data'][$table]??null))throw new InvalidArgumentException('备份缺少数据表：'.$table);
        if(array_diff(array_keys($body['data']),self::BACKUP_TABLES))throw new InvalidArgumentException('备份包含未知数据表');
        $this->validateBackup($body['data']);
        if(!array_filter($body['data']['members'],fn($m)=>($m['id']??null)===1))throw new InvalidArgumentException('备份缺少家庭创建者');
        return $this->transaction(function()use($body){
            $this->db->exec('PRAGMA defer_foreign_keys=ON');foreach(array_reverse(self::BACKUP_TABLES) as $table)$this->run("DELETE FROM $table");
            foreach(self::BACKUP_TABLES as $table){$columns=array_column($this->all("PRAGMA table_info($table)"),'name');foreach($body['data'][$table] as $row){if(!is_array($row)||!$row||array_diff(array_keys($row),$columns))throw new InvalidArgumentException('备份字段不正确');if($table==='item_photos'){$this->writePhoto((int)$row['item_id'],$this->decodePhoto($row));continue;}$names=array_keys($row);$this->run("INSERT INTO $table (".implode(',',$names).') VALUES('.implode(',',array_fill(0,count($names),'?')).')',array_values($row));}}
            $this->enforceRevocations();if($this->all('PRAGMA foreign_key_check'))throw new InvalidArgumentException('备份关联数据不完整');$this->rememberRestoredMemberAccess();$this->resetAiGeneration();return ['restored'=>true];
        });
    }
    public function previewHouseholdImport(array $d):array{require_once __DIR__.'/HouseholdImport.php';return (new HouseholdImport($this))->preview($d['document']??null);}
    public function commitHouseholdImport(array $d):array{require_once __DIR__.'/HouseholdImport.php';return (new HouseholdImport($this))->commit($d);}
    public function validateReminder(array $d):void{
        $this->text($d,'name','待办名称');
        $this->validateReminderSchedule($d);
        $this->integer($d['reminder_days']??0,0,'提前天数');$this->integer($d['period_interval']??1,1,'重复间隔');
        $this->optionalText($d['note']??'','备注',null,false);
    }
    private function validateReminderSchedule(array $d):void{
        $date=$this->date($d['due_date']??null);
        $time=$this->reminderTime($d['reminder_time']??null,true);
        $unit=$d['period_unit']??'none';
        if(!in_array($unit,['none','day','week','month','year'],true))throw new InvalidArgumentException('重复周期不正确');
        if(!$date&&($time!==''||$unit!=='none'))throw new InvalidArgumentException('设置提醒或重复前，请先选择日期');
    }
    public function validateMetadata(array $d):void{$this->metadataValues($d);}
}
