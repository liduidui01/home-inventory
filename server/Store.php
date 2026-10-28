<?php
namespace Household;

use DateTimeImmutable;
use InvalidArgumentException;
use PDO;

class Store
{
    public PDO $db;
    public int $memberId;
    public const FIELDS = ['expiry','purchase','shelf_life','price','season','daily_cost','brand','tags','state','note'];
    public function __construct(string $directory, int $memberId = 1)
    {
        if (!is_dir($directory)) mkdir($directory,0700,true);
        $this->db=new PDO('sqlite:'.$directory.'/household.db',null,null,[PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION,PDO::ATTR_DEFAULT_FETCH_MODE=>PDO::FETCH_ASSOC]);
        $this->db->exec('PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000');
        $version=(int)$this->db->query('PRAGMA user_version')->fetchColumn();
        if($version>2)throw new \RuntimeException('数据库版本较新，请使用匹配的应用版本');
        if($version===0)$this->transaction(function(){
            $this->db->exec(file_get_contents(__DIR__.'/schema.sql'));
            $this->run("INSERT INTO settings VALUES('family_name','我的家')");
            $this->run("INSERT INTO members(id,name,joined_at) VALUES(1,'我',CURRENT_TIMESTAMP)");
            foreach(['食品'=>['expiry','purchase','shelf_life','price','tags','note'],'药品'=>['expiry','purchase','shelf_life','brand','note'],'日用品'=>['expiry','purchase','price','brand','tags','note'],'衣物'=>['purchase','price','season','daily_cost','brand','tags','note'],'工具'=>['purchase','price','brand','tags','note'],'家电'=>['purchase','price','daily_cost','brand','note']] as $name=>$fields)$this->run("INSERT INTO metadata(kind,value,fields_json) VALUES('category',?,?)",[$name,json_encode($fields)]);
            foreach(['在用','备用','闲置','待处理'] as $value)$this->run("INSERT INTO metadata(kind,value) VALUES('state',?)",[$value]);
        });
        if($version<2)$this->transaction(function(){
            $this->db->exec("CREATE TABLE IF NOT EXISTS import_sources (source_key TEXT PRIMARY KEY, item_id INTEGER REFERENCES items(id) ON DELETE SET NULL, source_file TEXT NOT NULL, source_row INTEGER NOT NULL, imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); PRAGMA user_version=2");
        });
        $this->memberId=$memberId;
        if(!$this->one('SELECT id FROM members WHERE id=?',[$memberId]))$this->memberId=1;
    }
    public function run(string $sql,array $args=[]):\PDOStatement{$s=$this->db->prepare($sql);$s->execute($args);return $s;}
    public function one(string $sql,array $args=[]):?array{$r=$this->run($sql,$args)->fetch();return $r?:null;}
    public function all(string $sql,array $args=[]):array{return $this->run($sql,$args)->fetchAll();}
    public function transaction(callable $fn):mixed{
        if($this->db->inTransaction())return $fn();
        $this->db->beginTransaction();try{$r=$fn();$this->db->commit();return $r;}catch(\Throwable $e){if($this->db->inTransaction())$this->db->rollBack();throw $e;}
    }
    public function state():array{
        $items=$this->all('SELECT i.*,m.name AS updated_by_name FROM items i LEFT JOIN members m ON m.id=i.updated_by ORDER BY i.updated_at DESC,i.id DESC');
        foreach($items as &$i){
            $i['tags']=json_decode($i['tags_json'],true);$i['custom_values']=json_decode($i['custom_json'],true);unset($i['tags_json'],$i['custom_json']);
            $i['days_left']=$this->days($i['due_date']);$i['attention']=$i['days_left']!==null&&$i['days_left']<=(int)$i['reminder_days'];
            $i['low_stock']=$i['min_quantity']!==null&&$i['quantity']<=$i['min_quantity'];
            $i['daily_cost']=$i['price']!==null&&$i['purchased_date']&&$i['purchased_date']<=date('Y-m-d')?round((float)$i['price']/max(1,1-(int)$this->days($i['purchased_date'])),2):null;
        }unset($i);
        $metadata=$this->all('SELECT * FROM metadata ORDER BY kind,id');foreach($metadata as &$m){$m['fields']=json_decode($m['fields_json'],true);$m['custom_fields']=json_decode($m['custom_fields_json'],true);unset($m['fields_json'],$m['custom_fields_json']);}unset($m);
        $reminders=$this->all('SELECT * FROM reminders ORDER BY done,due_date,id');foreach($reminders as &$r){$r['days_left']=$this->days($r['due_date']);$r['attention']=!$r['done']&&$r['days_left']<=$r['reminder_days'];}unset($r);
        $lists=$this->all('SELECT * FROM lists ORDER BY id');foreach($lists as &$l)$l['entries']=$this->all('SELECT e.*,i.location,i.quantity AS available,i.unit,i.archived_at FROM list_entries e LEFT JOIN items i ON i.id=e.item_id WHERE e.list_id=? ORDER BY e.id',[$l['id']]);unset($l);
        return ['items'=>$items,'metadata'=>$metadata,'reminders'=>$reminders,'lists'=>$lists,'members'=>$this->all('SELECT id,name,joined_at FROM members ORDER BY id'),'current_member_id'=>$this->memberId,'family_name'=>$this->setting('family_name'),'reminder_days'=>(int)($this->setting('reminder_days')??7),'demo'=>(bool)$this->setting('demo')];
    }
    public function setting(string $key):?string{return $this->one('SELECT value FROM settings WHERE key=?',[$key])['value']??null;}
    public function saveSettings(array $d):array{
        $name=$this->text($d,'family_name','家庭名称');$days=$this->integer($d['reminder_days']??7,0,'提前提醒天数');
        $this->transaction(function()use($name,$days){foreach(['family_name'=>$name,'reminder_days'=>(string)$days] as $k=>$v)$this->run('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',[$k,$v]);});return ['saved'=>true];
    }
    public function saveItem(array $d,?int $id=null):array{
        $existing=$id?$this->one('SELECT * FROM items WHERE id=?',[$id]):null;if($id&&!$existing)throw new InvalidArgumentException('物品不存在');
        $name=$this->text($d,'name','名称');$quantity=$this->number($d['quantity']??1,0,'数量');$min=$this->optionalNumber($d['min_quantity']??null,'库存下限');
        $due=$this->date($d['due_date']??null);$purchase=$this->date($d['purchased_date']??null);$price=$this->optionalNumber($d['price']??null,'购买总价');
        $shelf=($d['shelf_life_days']??'')===''||$d['shelf_life_days']===null?null:$this->integer($d['shelf_life_days'],0,'保质期');
        $tags=$d['tags']??[];if(!is_array($tags)||count($tags)>30)throw new InvalidArgumentException('标签格式不正确');$tags=array_values(array_unique(array_filter(array_map(fn($t)=>trim((string)$t),$tags))));
        $custom=$d['custom_values']??[];if(!is_array($custom))throw new InvalidArgumentException('自定义字段格式不正确');
        $category=trim((string)($d['category']??''));$config=$this->one("SELECT custom_fields_json FROM metadata WHERE kind='category' AND value=?",[$category]);
        foreach(json_decode($config['custom_fields_json']??'[]',true) as $field){$v=$custom[$field['key']]??'';if($v==='')continue;if($field['type']==='number'&&(!is_numeric($v)||!is_finite((float)$v)))throw new InvalidArgumentException($field['label'].'需要填写数字');if($field['type']==='date')$this->date($v);}
        $values=[$name,trim((string)($d['location']??'')),$category,trim((string)($d['state']??'')),trim((string)($d['brand']??'')),$quantity,trim((string)($d['unit']??''))?:'件',$min,$this->integer($d['reminder_days']??($this->setting('reminder_days')??7),0,'提前天数'),$due,$purchase,$shelf,$price,trim((string)($d['season']??'')),json_encode($tags,JSON_UNESCAPED_UNICODE),json_encode((object)$custom,JSON_UNESCAPED_UNICODE),(string)($d['note']??''),$this->memberId];
        return $this->transaction(function()use($id,$values,$tags){
            if($id)$this->run('UPDATE items SET name=?,location=?,category=?,state=?,brand=?,quantity=?,unit=?,min_quantity=?,reminder_days=?,due_date=?,purchased_date=?,shelf_life_days=?,price=?,season=?,tags_json=?,custom_json=?,note=?,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',[...$values,$id]);
            else{$this->run('INSERT INTO items(name,location,category,state,brand,quantity,unit,min_quantity,reminder_days,due_date,purchased_date,shelf_life_days,price,season,tags_json,custom_json,note,updated_by) VALUES('.implode(',',array_fill(0,18,'?')).')',$values);$id=(int)$this->db->lastInsertId();}
            foreach(['location'=>$values[1],'category'=>$values[2],'state'=>$values[3],'brand'=>$values[4]] as $kind=>$value)if($value!=='')$this->run('INSERT OR IGNORE INTO metadata(kind,value) VALUES(?,?)',[$kind,$value]);foreach($tags as $tag)$this->run("INSERT OR IGNORE INTO metadata(kind,value) VALUES('tag',?)",[$tag]);
            $this->history($id,'save','保存物品资料');return ['id'=>$id];
        });
    }
    public function consume(int $id,array $d):array{
        $amount=$this->number($d['quantity']??1,0.000001,'使用数量');
        return $this->transaction(function()use($id,$amount){$item=$this->one('SELECT * FROM items WHERE id=? AND archived_at IS NULL',[$id]);if(!$item)throw new InvalidArgumentException('物品不存在或已归档');if($amount>$item['quantity'])throw new InvalidArgumentException('使用数量不能超过剩余数量');$this->run('UPDATE items SET quantity=ROUND(quantity-?,6),updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?',[$amount,$this->memberId,$id]);$this->history($id,'consume','用掉 '.$amount.' '.$item['unit']);return ['id'=>$id];});
    }
    public function archive(int $id,bool $archive):array{
        return $this->transaction(function()use($id,$archive){if(!$this->one('SELECT id FROM items WHERE id=?',[$id]))throw new InvalidArgumentException('物品不存在');$this->run('UPDATE items SET archived_at=?,updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?',[$archive?date('Y-m-d H:i:s'):null,$this->memberId,$id]);$this->history($id,$archive?'archive':'restore',$archive?'归档物品':'恢复物品');return ['id'=>$id];});
    }
    public function deleteItem(int $id):array{if(!$this->one('SELECT id FROM items WHERE id=? AND archived_at IS NOT NULL',[$id]))throw new InvalidArgumentException('请先归档物品再永久删除');$this->run('DELETE FROM items WHERE id=?',[$id]);return ['deleted'=>true];}
    private function history(int $id,string $action,string $detail):void{$this->run('INSERT INTO item_history(item_id,action,detail,member_id) VALUES(?,?,?,?)',[$id,$action,$detail,$this->memberId]);}
    public function itemHistory(int $id):array{return $this->all('SELECT h.*,m.name AS member_name FROM item_history h LEFT JOIN members m ON m.id=h.member_id WHERE item_id=? ORDER BY h.id DESC',[$id]);}
    public function saveMetadata(array $d,?int $id=null):array{
        $kind=$d['kind']??'';if(!in_array($kind,['location','category','state','tag','brand'],true))throw new InvalidArgumentException('基础资料类型不正确');$value=$this->text($d,'value','名称');
        $fields=$d['fields']??[];if(!is_array($fields)||array_diff($fields,self::FIELDS))throw new InvalidArgumentException('分类字段不正确');
        $custom=$d['custom_fields']??[];if(!is_array($custom)||count($custom)>20)throw new InvalidArgumentException('自定义字段最多20个');
        foreach($custom as &$c){$c=['key'=>$c['key']??bin2hex(random_bytes(6)),'label'=>$this->text($c,'label','字段名称'),'type'=>$c['type']??'text'];if(!in_array($c['type'],['text','number','date'],true))throw new InvalidArgumentException('字段类型不正确');}unset($c);
        return $this->transaction(function()use($id,$kind,$value,$fields,$custom){
            if($id){$old=$this->one('SELECT * FROM metadata WHERE id=?',[$id]);if(!$old||$old['kind']!==$kind)throw new InvalidArgumentException('基础资料不存在');$this->run('UPDATE metadata SET value=?,fields_json=?,custom_fields_json=? WHERE id=?',[$value,json_encode(array_values($fields)),json_encode($custom,JSON_UNESCAPED_UNICODE),$id]);if($old['value']!==$value){if($kind!=='tag')$this->run("UPDATE items SET $kind=? WHERE $kind=?",[$value,$old['value']]);else foreach($this->all('SELECT id,tags_json FROM items') as $i){$tags=json_decode($i['tags_json'],true);if(in_array($old['value'],$tags,true))$this->run('UPDATE items SET tags_json=? WHERE id=?',[json_encode(array_values(array_unique(array_map(fn($t)=>$t===$old['value']?$value:$t,$tags))),JSON_UNESCAPED_UNICODE),$i['id']]);}}}
            else{$this->run('INSERT INTO metadata(kind,value,fields_json,custom_fields_json) VALUES(?,?,?,?)',[$kind,$value,json_encode(array_values($fields)),json_encode($custom,JSON_UNESCAPED_UNICODE)]);$id=(int)$this->db->lastInsertId();}return ['id'=>$id];
        });
    }
    public function deleteMetadata(int $id):array{$this->run('DELETE FROM metadata WHERE id=?',[$id]);return ['deleted'=>true];}
    public function saveReminder(array $d,?int $id=null):array{
        $name=$this->text($d,'name','事项名称');$date=$this->date($d['due_date']??null);if(!$date)throw new InvalidArgumentException('请选择提醒日期');$days=$this->integer($d['reminder_days']??7,0,'提前天数');$interval=$this->integer($d['period_interval']??1,1,'重复间隔');$unit=$d['period_unit']??'none';if(!in_array($unit,['none','day','week','month','year'],true))throw new InvalidArgumentException('重复周期不正确');
        if($id){if(!$this->one('SELECT id FROM reminders WHERE id=?',[$id]))throw new InvalidArgumentException('事项不存在');$this->run('UPDATE reminders SET name=?,due_date=?,reminder_days=?,period_unit=?,period_interval=?,note=? WHERE id=?',[$name,$date,$days,$unit,$interval,(string)($d['note']??''),$id]);}
        else{$this->run('INSERT INTO reminders(name,due_date,reminder_days,period_unit,period_interval,note,series_id) VALUES(?,?,?,?,?,?,?)',[$name,$date,$days,$unit,$interval,(string)($d['note']??''),bin2hex(random_bytes(12))]);$id=(int)$this->db->lastInsertId();}return ['id'=>$id];
    }
    public function completeReminder(int $id,array $d=[]):array{
        return $this->transaction(function()use($id,$d){$r=$this->one('SELECT * FROM reminders WHERE id=? AND done=0',[$id]);if(!$r)throw new InvalidArgumentException('事项不存在或已完成');$next=null;
            if(isset($d['renew_date'])){$next=$this->date($d['renew_date']);if(!$next||$next<=$r['due_date'])throw new InvalidArgumentException('续期日期应晚于原日期');$this->run('UPDATE reminders SET done=1 WHERE id=?',[$id]);$this->run('INSERT INTO reminders(name,due_date,reminder_days,period_unit,period_interval,note,series_id) VALUES(?,?,?,?,?,?,?)',[$r['name'],$next,$r['reminder_days'],$r['period_unit'],$r['period_interval'],$r['note'],$r['series_id']]);}
            elseif($r['period_unit']==='none')$this->run('UPDATE reminders SET done=1 WHERE id=?',[$id]);
            else{$next=self::nextDate(max($r['due_date'],date('Y-m-d')),$r['period_unit'],(int)$r['period_interval']);$this->run('UPDATE reminders SET due_date=? WHERE id=?',[$next,$id]);}
            $this->run('INSERT INTO reminder_logs(reminder_id,scheduled_date,next_date,member_id) VALUES(?,?,?,?)',[$id,$r['due_date'],$next,$this->memberId]);return ['next_date'=>$next];
        });
    }
    public static function nextDate(string $date,string $unit,int $interval):string{
        $d=new DateTimeImmutable($date);if($unit==='day'||$unit==='week')return $d->modify('+'.($interval*($unit==='week'?7:1)).' days')->format('Y-m-d');
        $first=$d->modify('first day of this month')->modify('+'.($interval*($unit==='year'?12:1)).' months');return $first->setDate((int)$first->format('Y'),(int)$first->format('n'),min((int)$d->format('j'),(int)$first->format('t')))->format('Y-m-d');
    }
    public function deleteReminder(int $id):array{$this->run('DELETE FROM reminders WHERE id=?',[$id]);return ['deleted'=>true];}
    public function saveList(array $d,?int $id=null):array{
        $name=$this->text($d,'name','清单名称');if($id){if(!$this->one('SELECT id FROM lists WHERE id=?',[$id]))throw new InvalidArgumentException('清单不存在');$this->run('UPDATE lists SET name=?,note=? WHERE id=?',[$name,(string)($d['note']??''),$id]);}else{$this->run('INSERT INTO lists(name,note) VALUES(?,?)',[$name,(string)($d['note']??'')]);$id=(int)$this->db->lastInsertId();}return ['id'=>$id];
    }
    public function saveListEntry(int $list,array $d):array{
        if(!$this->one('SELECT id FROM lists WHERE id=?',[$list]))throw new InvalidArgumentException('清单不存在');$item=isset($d['item_id'])&&$d['item_id']!==''?$this->one('SELECT * FROM items WHERE id=?',[(int)$d['item_id']]):null;
        if(!empty($d['item_id'])&&!$item)throw new InvalidArgumentException('关联物品不存在');$title=trim((string)($d['title']??''))?:($item['name']??'');if($title==='')throw new InvalidArgumentException('请选择物品或填写清单项目');$quantity=$this->number($d['quantity']??1,0.000001,'数量');$this->run('INSERT INTO list_entries(list_id,item_id,title,quantity) VALUES(?,?,?,?)',[$list,$item['id']??null,$title,$quantity]);return ['id'=>(int)$this->db->lastInsertId()];
    }
    public function toggleEntry(int $id,array $d):array{if(!is_bool($d['checked']??null))throw new InvalidArgumentException('勾选状态不正确');$this->run('UPDATE list_entries SET checked=? WHERE id=?',[$d['checked']?1:0,$id]);return ['saved'=>true];}
    public function resetList(int $id):array{$this->run('UPDATE list_entries SET checked=0 WHERE list_id=?',[$id]);return ['saved'=>true];}
    public function deleteList(int $id):array{$this->run('DELETE FROM lists WHERE id=?',[$id]);return ['deleted'=>true];}
    public function deleteEntry(int $id):array{$this->run('DELETE FROM list_entries WHERE id=?',[$id]);return ['deleted'=>true];}
    public function invite(array $d):array{$name=$this->text($d,'name','成员昵称');$token=bin2hex(random_bytes(24));$this->run('INSERT INTO members(name,invite_token) VALUES(?,?)',[$name,$token]);return ['token'=>$token,'name'=>$name];}
    public function invitation(string $token):array{$m=$this->one('SELECT id,name FROM members WHERE invite_token=?',[$token]);if(!$m)throw new InvalidArgumentException('邀请不存在');return ['name'=>$m['name'],'family_name'=>$this->setting('family_name'),'member_id'=>$m['id']];}
    public function join(string $token):array{$m=$this->invitation($token);$this->run('UPDATE members SET joined_at=COALESCE(joined_at,CURRENT_TIMESTAMP) WHERE id=?',[$m['member_id']]);return ['member_id'=>$m['member_id']];}
    public function switchMember(array $d):array{$id=(int)($d['member_id']??0);if(!$this->one('SELECT id FROM members WHERE id=? AND joined_at IS NOT NULL',[$id]))throw new InvalidArgumentException('成员尚未加入');return ['member_id'=>$id];}
    public function backup():array{
        return $this->transaction(function(){$data=[];foreach(['settings','members','metadata','items','item_history','reminders','reminder_logs','lists','list_entries','import_sources'] as $table)$data[$table]=$this->all("SELECT * FROM $table");return ['format'=>'household-backup','version'=>2,'exported_at'=>date(DATE_ATOM),'data'=>$data];});
    }
    public function restore(array $body):array{
        if(($body['format']??'')!=='household-backup'||!in_array($body['version']??0,[1,2],true)||!is_array($body['data']??null))throw new InvalidArgumentException('不是此应用的完整备份');
        $tables=['settings','members','metadata','items','item_history','reminders','reminder_logs','lists','list_entries','import_sources'];if(($body['version']??0)===1)$body['data']['import_sources']=[];foreach($tables as $t)if(!is_array($body['data'][$t]??null))throw new InvalidArgumentException('备份缺少数据表：'.$t);
        if(!array_filter($body['data']['members'],fn($m)=>($m['id']??null)===1))throw new InvalidArgumentException('备份缺少家庭创建者');
        return $this->transaction(function()use($tables,$body){$this->db->exec('PRAGMA defer_foreign_keys=ON');foreach(array_reverse($tables) as $t)$this->run("DELETE FROM $t");foreach($tables as $t){$columns=array_column($this->all("PRAGMA table_info($t)"),'name');foreach($body['data'][$t] as $row){if(!is_array($row)||array_diff(array_keys($row),$columns))throw new InvalidArgumentException('备份字段不正确');$names=array_keys($row);$this->run("INSERT INTO $t (".implode(',',$names).') VALUES('.implode(',',array_fill(0,count($names),'?')).')',array_values($row));}}if($this->all('PRAGMA foreign_key_check'))throw new InvalidArgumentException('备份关联数据不完整');return ['restored'=>true];});
    }
    public function previewImport(array $d):array{
        require_once __DIR__.'/OrderImport.php';
        return (new OrderImport($this))->preview($d);
    }
    public function commitImport(array $d):array{
        $records=$d['records']??[];
        if(!is_array($records)||!$records||count($records)>20000||!hash_equals(hash('sha256',json_encode($records)),(string)($d['hash']??'')))throw new InvalidArgumentException('预览已变化，请重新预览');
        return $this->transaction(function()use($records){
            $count=0;$skipped=0;
            foreach($records as $record){
                $key=$record['_source_key']??null;
                if($key!==null&&(!is_string($key)||!preg_match('/^[a-f0-9]{64}$/',$key)))throw new InvalidArgumentException('订单来源标识不正确，请重新预览');
                if($key!==null&&$this->one('SELECT source_key FROM import_sources WHERE source_key=?',[$key])){$skipped++;continue;}
                $this->ensureImportCategory((string)($record['category']??'未分类'));
                $result=$this->saveItem($record);$count++;
                if($key!==null)$this->run('INSERT INTO import_sources(source_key,item_id,source_file,source_row) VALUES(?,?,?,?)',[$key,$result['id'],(string)($record['_source_file']??''),(int)($record['_row']??0)]);
            }
            return ['count'=>$count,'skipped'=>$skipped,'total'=>count($records)];
        });
    }
    private function ensureImportCategory(string $category):void{
        $defaults=match($category){
            '衣物'=>['purchase','price','season','daily_cost','brand','tags','state','note'],
            '食品','药品','日用品'=>['expiry','purchase','shelf_life','price','brand','tags','state','note'],
            default=>['purchase','price','brand','tags','state','note']
        };
        $this->run("INSERT OR IGNORE INTO metadata(kind,value,fields_json) VALUES('category',?,?)",[$category,json_encode($defaults)]);
        // Original built-in consumable categories did not display the existing shelf-life field.
        if(in_array($category,['食品','药品','日用品'],true)){
            $row=$this->one("SELECT id,fields_json FROM metadata WHERE kind='category' AND value=?",[$category]);
            $fields=json_decode($row['fields_json'],true);
            if(in_array('expiry',$fields,true)&&!in_array('shelf_life',$fields,true)){$fields[]='shelf_life';$this->run('UPDATE metadata SET fields_json=? WHERE id=?',[json_encode($fields),$row['id']]);}
        }
    }
    public function text(array $d,string $key,string $label):string{$v=$d[$key]??'';if(!is_scalar($v)||trim((string)$v)==='')throw new InvalidArgumentException($label.'不能为空');if(strlen((string)$v)>500)throw new InvalidArgumentException($label.'太长');return trim((string)$v);}
    public function number(mixed $v,float $min,string $label):float{if(!is_numeric($v)||!is_finite((float)$v)||(float)$v<$min)throw new InvalidArgumentException($label.'不是有效数量');return(float)$v;}
    private function optionalNumber(mixed $v,string $label):?float{return $v===null||$v===''?null:$this->number($v,0,$label);}
    private function integer(mixed $v,int $min,string $label):int{if(filter_var($v,FILTER_VALIDATE_INT)===false||(int)$v<$min||(int)$v>100000)throw new InvalidArgumentException($label.'需要填写有效整数');return(int)$v;}
    public function date(mixed $v):?string{if($v===null||$v==='')return null;if(!is_string($v)||!($d=DateTimeImmutable::createFromFormat('!Y-m-d',$v))||$d->format('Y-m-d')!==$v)throw new InvalidArgumentException('日期应为有效的 YYYY-MM-DD');return$v;}
    private function days(?string $date):?int{return $date?(int)(new DateTimeImmutable('today'))->diff(new DateTimeImmutable($date))->format('%r%a'):null;}
}
