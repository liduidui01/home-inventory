<?php
namespace Household;

use DateTimeImmutable;
use InvalidArgumentException;
use PDO;
require_once __DIR__.'/SyncStore.php';
require_once __DIR__.'/V150Store.php';
require_once __DIR__.'/V160Lists.php';
require_once __DIR__.'/AiActions.php';
require_once __DIR__.'/AiQuery.php';
require_once __DIR__.'/AiMutations.php';
require_once __DIR__.'/AiHousehold.php';
require_once __DIR__.'/UiActions.php';

class Store
{
    use SyncStore, V150Store, V160Lists, AiActions, AiQuery, AiMutations, AiHousehold, UiActions;
    public PDO $db;
    public int $memberId;
    private array $statements = [];
    private ?array $itemContext = null;
    public const FIELDS = ['expiry','purchase','shelf_life','price','season','daily_cost','brand','tags','state','note'];
    public function __construct(string $directory, int $memberId = 1)
    {
        if (!is_dir($directory)) mkdir($directory,0700,true);
        $this->db=new PDO('sqlite:'.$directory.'/household.db',null,null,[PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION,PDO::ATTR_DEFAULT_FETCH_MODE=>PDO::FETCH_ASSOC]);
        $this->db->exec('PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000');
        $version=(int)$this->db->query('PRAGMA user_version')->fetchColumn();
        if($version>5)throw new \RuntimeException('数据库版本较新，请使用匹配的应用版本');
        if($version===0)$this->transaction(function(){
            $this->db->exec(file_get_contents(__DIR__.'/schema.sql'));
            $this->run("INSERT INTO settings VALUES('family_name','我的家')");
            $this->run("INSERT INTO members(id,name,joined_at) VALUES(1,'我',CURRENT_TIMESTAMP)");
            foreach(['食品'=>['expiry','purchase','shelf_life','price','tags','note'],'药品'=>['expiry','purchase','shelf_life','brand','note'],'日用品'=>['expiry','purchase','shelf_life','price','brand','tags','note'],'衣物'=>['purchase','price','season','daily_cost','brand','tags','note'],'工具'=>['purchase','price','brand','tags','note'],'家电'=>['purchase','price','daily_cost','brand','note']] as $name=>$fields)$this->run("INSERT INTO metadata(kind,value,fields_json) VALUES('category',?,?)",[$name,json_encode($fields)]);
            foreach(['在用','备用','闲置','待处理'] as $value)$this->run("INSERT INTO metadata(kind,value) VALUES('state',?)",[$value]);
        });
        $version=(int)$this->db->query('PRAGMA user_version')->fetchColumn();
        if($version<2)$this->transaction(function(){
            $this->db->exec("CREATE TABLE IF NOT EXISTS import_sources (source_key TEXT PRIMARY KEY, item_id INTEGER REFERENCES items(id) ON DELETE SET NULL, source_file TEXT NOT NULL, source_row INTEGER NOT NULL, imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); PRAGMA user_version=2");
        });
        if($version<3)$this->transaction(function(){
            foreach(['items','reminders'] as $table){$columns=array_column($this->all("PRAGMA table_info($table)"),'name');if(!in_array('reminder_time',$columns,true))$this->db->exec("ALTER TABLE $table ADD COLUMN reminder_time TEXT NOT NULL DEFAULT '09:00'");}
            $this->db->exec("CREATE TABLE IF NOT EXISTS item_photos(item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,mime TEXT NOT NULL,data BLOB NOT NULL,hash TEXT NOT NULL); CREATE TABLE IF NOT EXISTS import_batches(hash TEXT PRIMARY KEY,imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP); PRAGMA user_version=3");
        });
        $version=(int)$this->db->query('PRAGMA user_version')->fetchColumn();
        if($version<4)$this->transaction(function(){
            $this->db->exec("ALTER TABLE lists ADD COLUMN kind TEXT NOT NULL DEFAULT 'outing'; ALTER TABLE lists ADD COLUMN scene TEXT DEFAULT 'custom'; ALTER TABLE list_entries ADD COLUMN slot TEXT; PRAGMA user_version=4");
        });
        if($version<5)$this->transaction(function(){
            if(!in_array('sort_order',array_column($this->all("PRAGMA table_info(reminders)"),'name'),true))$this->db->exec('ALTER TABLE reminders ADD COLUMN sort_order INTEGER CHECK(sort_order>=0)');
            $this->db->exec('PRAGMA user_version=5');
        });
        // Local authorization and recovery state never enters a family export.
        $this->db->exec('CREATE TABLE IF NOT EXISTS local_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)');
        if(!$this->localValue('membership-initialized'))$this->transaction(function(){
            $this->putLocal('membership-initialized','1');
            foreach($this->all('SELECT id FROM members WHERE id<>1') as $row)$this->rememberMemberAccess((int)$row['id']);
        });
        $this->memberId=$memberId;
        if(!$this->one('SELECT id FROM members WHERE id=?',[$memberId]))$this->memberId=1;
    }
    public function run(string $sql,array $args=[]):\PDOStatement{
        if(!isset($this->statements[$sql])){
            if(count($this->statements)>=128)array_shift($this->statements);
            $this->statements[$sql]=$this->db->prepare($sql);
        }
        $statement=$this->statements[$sql];
        $statement->execute($args);
        return $statement;
    }
    public function one(string $sql,array $args=[]):?array{
        $statement=$this->run($sql,$args);
        try{$row=$statement->fetch();return $row?:null;}finally{$statement->closeCursor();}
    }
    public function all(string $sql,array $args=[]):array{
        $statement=$this->run($sql,$args);
        try{return $statement->fetchAll();}finally{$statement->closeCursor();}
    }
    public function transaction(callable $fn):mixed{
        if($this->db->inTransaction())return $fn();
        $this->db->beginTransaction();try{$r=$fn();$this->db->commit();return $r;}catch(\Throwable $e){if($this->db->inTransaction())$this->db->rollBack();throw $e;}
    }
    public function state():array{
        return $this->transaction(fn()=>$this->readState());
    }
    private function readState():array{
        $today=new DateTimeImmutable('today');
        $todayText=$today->format('Y-m-d');
        $dates=[];
        $days=function(?string $date)use($today,&$dates):?int{
            if(!$date)return null;
            return $dates[$date]??= (int)$today->diff(new DateTimeImmutable($date))->format('%r%a');
        };
        $items=$this->all('SELECT i.*,m.name AS updated_by_name,p.hash AS photo_hash FROM items i LEFT JOIN members m ON m.id=i.updated_by LEFT JOIN item_photos p ON p.item_id=i.id ORDER BY i.updated_at DESC,i.id DESC');
        foreach($items as &$i){
            $i['tags']=$this->jsonArray($i['tags_json'],'物品标签');$i['custom_values']=$this->jsonArray($i['custom_json'],'物品自定义字段',true);unset($i['tags_json'],$i['custom_json']);
            $i['days_left']=$days($i['due_date']);$i['attention']=$i['days_left']!==null&&$i['days_left']<=(int)$i['reminder_days'];
            $i['low_stock']=$i['min_quantity']!==null&&$i['quantity']<=$i['min_quantity'];
            $i['daily_cost']=$i['price']!==null&&$i['purchased_date']&&$i['purchased_date']<=$todayText?round((float)$i['price']/max(1,1-(int)$days($i['purchased_date'])),2):null;
        }unset($i);
        $metadata=$this->all('SELECT * FROM metadata ORDER BY kind,id');foreach($metadata as &$m){$m['fields']=$this->jsonArray($m['fields_json'],'分类字段');$m['custom_fields']=$this->jsonArray($m['custom_fields_json'],'分类自定义字段');unset($m['fields_json'],$m['custom_fields_json']);}unset($m);
        $reminders=$this->all('SELECT * FROM reminders ORDER BY done,due_date,id');foreach($reminders as &$r){$r['days_left']=$days($r['due_date']);$r['attention']=!$r['done']&&$r['days_left']!==null&&$r['days_left']<=$r['reminder_days'];}unset($r);
        $entries=[];
        foreach($this->all('SELECT e.*,i.location,i.quantity AS available,i.unit,i.archived_at FROM list_entries e LEFT JOIN items i ON i.id=e.item_id ORDER BY e.id') as $entry)$entries[$entry['list_id']][]=$entry;
        $lists=$this->all('SELECT * FROM lists ORDER BY id');foreach($lists as &$l)$l['entries']=$entries[$l['id']]??[];unset($l);
        $settings=array_column($this->all('SELECT key,value FROM settings'),'value','key');
        $members=$this->all("SELECT id,name,joined_at,CASE WHEN joined_at IS NOT NULL THEN 'active' WHEN invite_token IS NOT NULL THEN 'pending' ELSE 'removed' END AS status FROM members WHERE joined_at IS NOT NULL OR invite_token IS NOT NULL ORDER BY id");
        return ['items'=>$items,'metadata'=>$metadata,'reminders'=>$reminders,'lists'=>$lists,'members'=>$members,'current_member_id'=>$this->memberId,'family_name'=>$settings['family_name']??'我的家','reminder_days'=>(int)($settings['reminder_days']??7),'units'=>$this->units(),'demo'=>getenv('HOME_INVENTORY_PREVIEW')==='1'];
    }
    public function setting(string $key):?string{return $this->one('SELECT value FROM settings WHERE key=?',[$key])['value']??null;}
    public function saveSettings(array $d):array{
        $name=$this->text($d,'family_name','家庭名称');$days=$this->integer($d['reminder_days']??7,0,'提前提醒天数');
        $values=['family_name'=>$name,'reminder_days'=>(string)$days];
        if(array_key_exists('units',$d))$values['units']=json_encode($this->normalizeUnits($d['units']),JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
        $this->transaction(function()use($values){foreach($values as $k=>$v)$this->run('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',[$k,$v]);});return ['saved'=>true];
    }
    public function withItemContext(callable $fn):mixed{
        if($this->itemContext!==null)return $fn();
        $context=['reminder_days'=>$this->setting('reminder_days')??7,'categories'=>[],'known'=>[]];
        foreach($this->all('SELECT kind,value,custom_fields_json FROM metadata') as $row){
            $context['known'][$row['kind']][$row['value']]=true;
            if($row['kind']==='category')$context['categories'][$row['value']]=$this->jsonArray($row['custom_fields_json'],'分类自定义字段');
        }
        $this->itemContext=$context;
        try{return $fn();}
        finally{$this->itemContext=null;}
    }
    public function defaultReminderDays():int{return (int)($this->itemContext['reminder_days']??$this->setting('reminder_days')??7);}
    public function validateItem(array $d):void{$this->prepareItem($d);}
    private function prepareItem(array $d):array{
        $name=$this->text($d,'name','名称');$quantity=$this->number($d['quantity']??1,0,'数量');$min=$this->optionalNumber($d['min_quantity']??null,'库存下限');
        $due=$this->date($d['due_date']??null);$purchase=$this->date($d['purchased_date']??null);$price=$this->optionalNumber($d['price']??null,'购买总价');
        $shelf=($d['shelf_life_days']??'')===''||$d['shelf_life_days']===null?null:$this->integer($d['shelf_life_days'],0,'保质期');
        $tags=$d['tags']??[];
        if(!is_array($tags)||count($tags)>30)throw new InvalidArgumentException('标签格式不正确');
        foreach($tags as $tag)if(!is_scalar($tag)&&$tag!==null)throw new InvalidArgumentException('标签应为文字');
        $tags=array_values(array_unique(array_filter(array_map(fn($t)=>trim((string)$t),$tags),fn($t)=>$t!=='')));
        $custom=$d['custom_values']??[];
        if(!is_array($custom))throw new InvalidArgumentException('自定义字段格式不正确');
        foreach($custom as $value)if(!is_scalar($value)&&$value!==null)throw new InvalidArgumentException('自定义字段应填写文字、数字或日期');
        $category=$this->optionalText($d['category']??'','分类');
        if($this->itemContext!==null)$fields=$this->itemContext['categories'][$category]??[];
        else{$config=$this->one("SELECT custom_fields_json FROM metadata WHERE kind='category' AND value=?",[$category]);$fields=$this->jsonArray($config['custom_fields_json']??'[]','分类自定义字段');}
        foreach($fields as $field){
            $v=$custom[$field['key']]??'';if($v==='')continue;
            if($field['type']==='number'&&(!is_numeric($v)||!is_finite((float)$v)))throw new InvalidArgumentException($field['label'].'需要填写数字');
            if($field['type']==='date')$this->date($v);
        }
        $values=[$name,$this->optionalText($d['location']??'','位置'),$category,$this->optionalText($d['state']??'','状态'),$this->optionalText($d['brand']??'','品牌'),$quantity,$this->optionalText($d['unit']??'','单位')?:'件',$min,$this->integer($d['reminder_days']??$this->defaultReminderDays(),0,'提前天数'),$due,$purchase,$shelf,$price,$this->optionalText($d['season']??'','使用季节'),json_encode($tags,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR),json_encode((object)$custom,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR),$this->optionalText($d['note']??'','备注',null,false),$this->reminderTime($d['reminder_time']??null),$this->memberId];
        return [$values,$tags];
    }
    private function registerItemMetadata(string $kind,string $value):void{
        if($value===''||isset($this->itemContext['known'][$kind][$value]))return;
        $this->run('INSERT OR IGNORE INTO metadata(kind,value) VALUES(?,?)',[$kind,$value]);
        if($this->itemContext!==null)$this->itemContext['known'][$kind][$value]=true;
    }
    public function saveItem(array $d,?int $id=null):array{
        $existing=$id?$this->one('SELECT * FROM items WHERE id=?',[$id]):null;if($id&&!$existing)throw new InvalidArgumentException('物品不存在');
        [$values,$tags]=$this->prepareItem($d);
        $photo=array_key_exists('photo',$d)?($d['photo']===null?null:$this->decodePhoto($d['photo'])):false;
        return $this->transaction(function()use($id,$values,$tags,$photo){
            if($id)$this->run('UPDATE items SET name=?,location=?,category=?,state=?,brand=?,quantity=?,unit=?,min_quantity=?,reminder_days=?,due_date=?,purchased_date=?,shelf_life_days=?,price=?,season=?,tags_json=?,custom_json=?,note=?,reminder_time=?,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',[...$values,$id]);
            else{$this->run('INSERT INTO items(name,location,category,state,brand,quantity,unit,min_quantity,reminder_days,due_date,purchased_date,shelf_life_days,price,season,tags_json,custom_json,note,reminder_time,updated_by) VALUES('.implode(',',array_fill(0,19,'?')).')',$values);$id=(int)$this->db->lastInsertId();}
            foreach(['location'=>$values[1],'category'=>$values[2],'state'=>$values[3],'brand'=>$values[4]] as $kind=>$value)$this->registerItemMetadata($kind,$value);
            foreach($tags as $tag)$this->registerItemMetadata('tag',$tag);
            if($photo!==false)$this->writePhoto($id,$photo);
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
        [$kind,$value,$fields,$custom]=$this->metadataValues($d);
        return $this->transaction(function()use($id,$kind,$value,$fields,$custom){
            if($id){$old=$this->one('SELECT * FROM metadata WHERE id=?',[$id]);if(!$old||$old['kind']!==$kind)throw new InvalidArgumentException('基础资料不存在');$this->run('UPDATE metadata SET value=?,fields_json=?,custom_fields_json=? WHERE id=?',[$value,json_encode(array_values($fields)),json_encode($custom,JSON_UNESCAPED_UNICODE),$id]);if($old['value']!==$value){if($kind!=='tag')$this->run("UPDATE items SET $kind=? WHERE $kind=?",[$value,$old['value']]);else foreach($this->all('SELECT id,tags_json FROM items') as $i){$tags=json_decode($i['tags_json'],true);if(in_array($old['value'],$tags,true))$this->run('UPDATE items SET tags_json=? WHERE id=?',[json_encode(array_values(array_unique(array_map(fn($t)=>$t===$old['value']?$value:$t,$tags))),JSON_UNESCAPED_UNICODE),$i['id']]);}}}
            else{$this->run('INSERT INTO metadata(kind,value,fields_json,custom_fields_json) VALUES(?,?,?,?)',[$kind,$value,json_encode(array_values($fields)),json_encode($custom,JSON_UNESCAPED_UNICODE)]);$id=(int)$this->db->lastInsertId();}return ['id'=>$id];
        });
    }
    public function deleteMetadata(int $id):array{$this->run('DELETE FROM metadata WHERE id=?',[$id]);return ['deleted'=>true];}
    public function saveReminder(array $d,?int $id=null):array{
        $this->validateReminder($d);
        $name=$this->text($d,'name','待办名称');$date=$this->date($d['due_date']??null)??'';
        $days=$this->integer($d['reminder_days']??0,0,'提前天数');$interval=$this->integer($d['period_interval']??1,1,'重复间隔');$unit=$d['period_unit']??'none';
        $note=$this->optionalText($d['note']??'','备注',null,false);$time=$this->reminderTime($d['reminder_time']??null,true);
        if($id){if(!$this->one('SELECT id FROM reminders WHERE id=?',[$id]))throw new InvalidArgumentException('待办不存在');$this->run('UPDATE reminders SET sort_order=CASE WHEN due_date=? THEN sort_order END,name=?,due_date=?,reminder_days=?,period_unit=?,period_interval=?,note=?,reminder_time=? WHERE id=?',[$date,$name,$date,$days,$unit,$interval,$note,$time,$id]);}
        else{$this->run('INSERT INTO reminders(name,due_date,reminder_days,period_unit,period_interval,note,series_id,reminder_time) VALUES(?,?,?,?,?,?,?,?)',[$name,$date,$days,$unit,$interval,$note,bin2hex(random_bytes(12)),$time]);$id=(int)$this->db->lastInsertId();}return ['id'=>$id];
    }
    private function reorderReminder(int $id,int $anchor,string $date,string $position):array{
        $rows=$this->all('SELECT id,sort_order FROM reminders WHERE done=0 AND due_date=? ORDER BY sort_order IS NULL,sort_order,reminder_time,id',[$date]);
        $ids=array_map('intval',array_column($rows,'id'));
        if($id===$anchor||!in_array($id,$ids,true)||!in_array($anchor,$ids,true))throw new InvalidArgumentException('待办安排已变化，请刷新后重新移动');
        $ordered=array_values(array_diff($ids,[$id]));
        array_splice($ordered,array_search($anchor,$ordered,true)+($position==='after'?1:0),0,[$id]);
        if($ordered!==$ids){
            $old=array_column($rows,'sort_order','id');
            foreach($ordered as $index=>$rowId)if($old[$rowId]!==$index)$this->run('UPDATE reminders SET sort_order=? WHERE id=?',[$index,$rowId]);
        }
        return ['id'=>$id];
    }
    public function completeReminder(int $id,array $d=[]):array{
        return $this->transaction(function()use($id,$d){$r=$this->one('SELECT * FROM reminders WHERE id=? AND done=0',[$id]);if(!$r)throw new InvalidArgumentException('事项不存在或已完成');$next=null;
            if(isset($d['renew_date'])){$next=$this->date($d['renew_date']);if(!$next||$next<=$r['due_date'])throw new InvalidArgumentException('续期日期应晚于原日期');$this->run('UPDATE reminders SET done=1 WHERE id=?',[$id]);$this->run('INSERT INTO reminders(name,due_date,reminder_days,period_unit,period_interval,note,series_id,reminder_time) VALUES(?,?,?,?,?,?,?,?)',[$r['name'],$next,$r['reminder_days'],$r['period_unit'],$r['period_interval'],$r['note'],$r['series_id'],$r['reminder_time']]);}
            elseif($r['period_unit']==='none')$this->run('UPDATE reminders SET done=1 WHERE id=?',[$id]);
            else{$next=self::nextDate(max($r['due_date'],date('Y-m-d')),$r['period_unit'],(int)$r['period_interval']);$this->run('UPDATE reminders SET due_date=?,sort_order=NULL WHERE id=?',[$next,$id]);}
            $this->run('INSERT INTO reminder_logs(reminder_id,scheduled_date,next_date,member_id) VALUES(?,?,?,?)',[$id,$r['due_date'],$next,$this->memberId]);return ['next_date'=>$next];
        });
    }
    public static function nextDate(string $date,string $unit,int $interval):string{
        $d=new DateTimeImmutable($date);
        if($unit==='day'||$unit==='week')$next=$d->modify('+'.($interval*($unit==='week'?7:1)).' days');
        else{$first=$d->modify('first day of this month')->modify('+'.($interval*($unit==='year'?12:1)).' months');$next=$first->setDate((int)$first->format('Y'),(int)$first->format('n'),min((int)$d->format('j'),(int)$first->format('t')));}
        $result=$next->format('Y-m-d');
        if(!preg_match('/^\d{4}-\d{2}-\d{2}$/',$result))throw new InvalidArgumentException('下次提醒超出日期范围，请缩短重复间隔');
        return $result;
    }
    public function deleteReminder(int $id):array{$this->run('DELETE FROM reminders WHERE id=?',[$id]);return ['deleted'=>true];}
    public function reminderCompletions():array{
        return $this->all('SELECT l.id,l.reminder_id,l.scheduled_date,l.completed_at,r.name,r.note FROM reminder_logs l JOIN reminders r ON r.id=l.reminder_id ORDER BY l.completed_at DESC,l.id DESC');
    }
    public function changeReminderCompletion(int $id,array $data,bool $delete):array{
        return $this->householdAudit('reminder_logs',$delete?'delete':'save',$id,function()use($id,$data,$delete){
            $this->aiExpected($data['generation']??null);
            $record=$this->one('SELECT l.reminder_id,l.scheduled_date,r.name,r.note,r.done,r.due_date,(SELECT COUNT(*) FROM reminder_logs WHERE reminder_id=r.id) AS log_count FROM reminder_logs l JOIN reminders r ON r.id=l.reminder_id WHERE l.id=?',[$id]);
            if(!$record)throw new InvalidArgumentException('完成记录不存在');
            if(($data['expected_name']??null)!==$record['name']||($data['expected_note']??null)!==$record['note'])throw new InvalidArgumentException('完成记录已变化，请重新打开核对');
            $source=(int)$record['reminder_id'];$standalone=(int)$record['done']===1&&(int)$record['log_count']===1;
            $useRemainingDate=function()use($record,$source){
                if((int)$record['done']!==1||$record['due_date']!==$record['scheduled_date'])return;
                $remaining=$this->one('SELECT scheduled_date FROM reminder_logs WHERE reminder_id=? ORDER BY id DESC LIMIT 1',[$source]);
                if(!$remaining)return;
                $date=$remaining['scheduled_date'];
                $this->run("UPDATE reminders SET due_date=?, reminder_time=CASE WHEN ?='' THEN '' ELSE reminder_time END WHERE id=?",[$date,$date,$source]);
            };
            if($delete){
                if($standalone)$this->deleteReminder($source);
                else{$this->run('DELETE FROM reminder_logs WHERE id=?',[$id]);$useRemainingDate();}
                return ['deleted'=>true];
            }
            $name=$this->text($data,'name','待办名称');$note=$this->optionalText($data['note']??'','备注',null,false);
            if($name===$record['name']&&$note===$record['note'])return ['id'=>$id];
            if($standalone)$this->run('UPDATE reminders SET name=?,note=? WHERE id=?',[$name,$note,$source]);
            else{
                $this->run('INSERT INTO reminders(name,due_date,note,series_id,done,reminder_time) VALUES(?,?,?,?,1,?)',[$name,$record['scheduled_date'],$note,bin2hex(random_bytes(12)),'']);
                $this->run('UPDATE reminder_logs SET reminder_id=? WHERE id=?',[(int)$this->db->lastInsertId(),$id]);
                $useRemainingDate();
            }
            return ['id'=>$id];
        });
    }
    public function deleteList(int $id):array{$this->run('DELETE FROM lists WHERE id=?',[$id]);return ['deleted'=>true];}
    public function deleteEntry(int $id):array{$this->run('DELETE FROM list_entries WHERE id=?',[$id]);return ['deleted'=>true];}
    public function invite(array $d):array{return $this->transaction(function()use($d){$name=$this->text($d,'name','成员昵称');$token=bin2hex(random_bytes(24));$this->run('INSERT INTO members(name,invite_token) VALUES(?,?)',[$name,$token]);$id=(int)$this->db->lastInsertId();$this->rememberMemberAccess($id);return ['token'=>$token,'name'=>$name,'member_id'=>$id];});}
    public function invitation(string $token):array{$m=$this->one('SELECT id,name FROM members WHERE invite_token=? AND id<>1',[$token]);$hash=hash('sha256',$token);if(!$m||$this->localValue('revoked:'.$m['id'])||$this->localValue('revoked-token:'.$hash)||$this->localValue('consumed-token:'.$hash))throw new InvalidArgumentException('邀请不存在、已使用或已撤销');return ['name'=>$m['name'],'family_name'=>$this->setting('family_name'),'member_id'=>$m['id']];}
    public function join(string $token):array{return $this->transaction(function()use($token){$this->putLocal('membership-write-lock','1');$m=$this->invitation($token);$this->run('UPDATE members SET joined_at=COALESCE(joined_at,CURRENT_TIMESTAMP),invite_token=NULL WHERE id=?',[$m['member_id']]);$this->putLocal('consumed-token:'.hash('sha256',$token),'1');$this->rememberMemberAccess((int)$m['member_id']);return ['member_id'=>$m['member_id']];});}
    public function switchMember(array $d):array{$id=(int)($d['member_id']??0);if(!$this->memberActive($id))throw new InvalidArgumentException('成员尚未加入或已移除');return ['member_id'=>$id];}
    public function renameSelf(int $principal, array $body): array
    {
        if (array_keys($body) !== ['name'] || !is_string($body['name'])) {
            throw new InvalidArgumentException('请填写昵称');
        }
        $name = $this->text($body, 'name', '昵称');
        return $this->transaction(function () use ($principal, $name) {
            $this->putLocal('membership-write-lock', '1');
            if (!$this->memberActive($principal)) {
                throw new InvalidArgumentException('成员身份已失效');
            }
            $this->run('UPDATE members SET name=? WHERE id=?', [$name, $principal]);
            $this->rememberMemberAccess($principal);
            return ['id' => $principal, 'name' => $name];
        });
    }
    public function memberActive(int $id):bool{return !$this->localValue('revoked:'.$id)&&!!$this->one('SELECT id FROM members WHERE id=? AND joined_at IS NOT NULL',[$id]);}
    public function localValue(string $key):?string{return $this->one('SELECT value FROM local_state WHERE key=?',[$key])['value']??null;}
    public function putLocal(string $key,string $value):void{$this->run('INSERT INTO local_state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',[$key,$value]);}
    public function removeMember(int $id):array{
        if($id===1)throw new InvalidArgumentException('不能移除家庭创建者');
        return $this->transaction(function()use($id){
            $member=$this->one('SELECT * FROM members WHERE id=?',[$id]);if(!$member)throw new InvalidArgumentException('成员不存在');
            if($member['invite_token'])$this->putLocal('revoked-token:'.hash('sha256',$member['invite_token']),'1');
            $this->putLocal('revoked:'.$id,json_encode(['name'=>$member['name'],'at'=>date(DATE_ATOM)],JSON_UNESCAPED_UNICODE));
            $this->run('UPDATE members SET invite_token=NULL,joined_at=NULL WHERE id=?',[$id]);
            $this->rememberMemberAccess($id);
            foreach($this->all("SELECT key,value FROM local_state WHERE key LIKE 'device:%'") as $row){$device=json_decode($row['value'],true);if(($device['member_id']??null)===$id){$device['revoked']=true;$this->putLocal($row['key'],json_encode($device));}}
            return ['removed'=>true,'member_id'=>$id];
        });
    }
    private function enforceRevocations():void{
        // Device and invitation authorization belongs to this computer. A
        // redacted phone snapshot cannot cancel a pending local invitation or
        // turn a pending nickname into an authenticated member.
        foreach($this->all("SELECT value FROM local_state WHERE key LIKE 'member-access:%'") as $local){
            $member=json_decode($local['value'],true,512,JSON_THROW_ON_ERROR);$id=(int)$member['id'];
            if($id===1||$this->localValue('revoked:'.$id))continue;
            if($member['invite_token']!==null){$hash=hash('sha256',$member['invite_token']);if($this->localValue('consumed-token:'.$hash)||$this->localValue('revoked-token:'.$hash))continue;}
            $existing=$this->one('SELECT id FROM members WHERE id=?',[$id]);
            if(!$existing)$this->run('INSERT INTO members(id,name,invite_token,joined_at,created_at) VALUES(?,?,?,?,?)',[$id,$member['name'],$member['invite_token'],$member['joined_at'],$member['created_at']]);
            elseif($member['joined_at']===null)$this->run('UPDATE members SET joined_at=NULL,invite_token=? WHERE id=?',[$member['invite_token'],$id]);
            else $this->run('UPDATE members SET joined_at=COALESCE(joined_at,?),invite_token=NULL WHERE id=?',[$member['joined_at'],$id]);
        }
        foreach($this->all("SELECT key FROM local_state WHERE key LIKE 'revoked:%'") as $row)$this->run('UPDATE members SET invite_token=NULL,joined_at=NULL WHERE id=?',[(int)substr($row['key'],8)]);
        foreach($this->all('SELECT id,invite_token FROM members WHERE invite_token IS NOT NULL') as $row){
            $hash=hash('sha256',$row['invite_token']);if($this->localValue('revoked-token:'.$hash)||$this->localValue('consumed-token:'.$hash))$this->run('UPDATE members SET invite_token=NULL WHERE id=?',[$row['id']]);
        }
    }
    private function rememberMemberAccess(int $id):void{
        if($id===1)return;
        $member=$this->one('SELECT * FROM members WHERE id=?',[$id]);
        if($member)$this->putLocal('member-access:'.$id,json_encode($member,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
    }
    private function rememberRestoredMemberAccess():void{
        foreach($this->all('SELECT id FROM members WHERE id<>1 AND (joined_at IS NOT NULL OR invite_token IS NOT NULL)') as $row){
            if(!$this->localValue('member-access:'.$row['id'])&&!$this->localValue('revoked:'.$row['id']))$this->rememberMemberAccess((int)$row['id']);
        }
    }
    public function sharedBackup():array{
        $backup=$this->backup();foreach($backup['data']['members'] as &$member)$member['invite_token']=null;unset($member);return $backup;
    }
    public function backup():array{return $this->backupCurrent();}
    public function restore(array $body):array{return $this->restoreCurrent($body);}
    public function previewImport(array $d):array{
        require_once __DIR__.'/OrderImport.php';
        if (($d['assistant_inspect']??false)!==true) return (new OrderImport($this))->preview($d);
        return $this->transaction(fn()=>[...(new OrderImport($this))->preview($d),'revision'=>$this->revision()]);
    }
    public function commitImport(array $d):array{
        if (isset($d['request_id'])) return $this->withImportReceipt('table',$d,fn($input)=>$this->commitImport($input));
        $records=$d['records']??[];
        if(!is_array($records)||!$records||count($records)>20000||!hash_equals(hash('sha256',json_encode($records)),(string)($d['hash']??'')))throw new InvalidArgumentException('预览已变化，请重新预览');
        return $this->transaction(fn()=>$this->withItemContext(function()use($records){
            $count=0;$skipped=0;$categories=[];
            $sources=array_fill_keys(array_column($this->all('SELECT source_key FROM import_sources'),'source_key'),true);
            foreach($records as $record){
                if(!is_array($record))throw new InvalidArgumentException('物品记录格式不正确');
                $key=$record['_source_key']??null;
                if($key!==null&&(!is_string($key)||!preg_match('/^[a-f0-9]{64}$/',$key)))throw new InvalidArgumentException('订单来源标识不正确，请重新预览');
                if($key!==null&&isset($sources[$key])){$skipped++;continue;}
                $category=$this->optionalText($record['category']??'未分类','分类');
                if(!isset($categories[$category])){$this->ensureImportCategory($category);$categories[$category]=true;}
                $result=$this->saveItem($record);$count++;
                if($key!==null){$this->run('INSERT INTO import_sources(source_key,item_id,source_file,source_row) VALUES(?,?,?,?)',[$key,$result['id'],(string)($record['_source_file']??''),(int)($record['_row']??0)]);$sources[$key]=true;}
            }
            return ['count'=>$count,'skipped'=>$skipped,'total'=>count($records)];
        }));
    }
    public function withImportReceipt(string $kind,array $input,callable $commit):array{
        $id=$this->aiId($input['request_id']??null);
        $expected=$input['revision']??null;
        return $this->transaction(function()use($kind,$input,$commit,$id,$expected){
            $this->aiLock();$this->aiMember();
            $generation=$this->aiExpected($input['generation']??null);
            $fingerprint=hash('sha256',json_encode([$kind,$input['hash']??null,$expected],JSON_THROW_ON_ERROR));
            $key='ai:import:'.$generation.':'.$id;
            if($previous=$this->localValue($key)){
                $saved=json_decode($previous,true,512,JSON_THROW_ON_ERROR);
                if(!empty($saved['cancelled'])) throw new AiActionException('AI_REQUEST_CANCELLED','原导入请求已关闭',409);
                if($saved['fingerprint']!==$fingerprint) throw new AiActionException('AI_REQUEST_CONFLICT','导入请求编号已用于其他内容',409);
                return $saved['receipt'];
            }
            if(!is_string($expected)||!hash_equals($this->revision(),$expected)) throw new AiActionException('AI_PREVIEW_CHANGED','家庭数据已变化，请重新预览',409);
            unset($input['request_id'],$input['generation'],$input['revision']);
            $receipt=[...$commit($input),'request_id'=>$id,'generation'=>$generation];
            $this->putLocal($key,json_encode(['fingerprint'=>$fingerprint,'receipt'=>$receipt],JSON_THROW_ON_ERROR));
            return $receipt;
        });
    }
    public function importReceipt(string $id,mixed $generation):array{
        $this->aiMember();$generation=$this->aiExpected($generation);
        $saved=$this->localValue('ai:import:'.$generation.':'.$this->aiId($id));
        if($saved===null) throw new AiActionException('AI_RECEIPT_NOT_FOUND','未找到本次导入回执',404);
        $entry=json_decode($saved,true,512,JSON_THROW_ON_ERROR);
        if(!empty($entry['cancelled'])) throw new AiActionException('AI_REQUEST_CANCELLED','原导入请求已关闭',409);
        return $entry['receipt'];
    }
    public function cancelImport(string $id,mixed $generation):array{
        return $this->transaction(function()use($id,$generation){
            $this->aiLock();$this->aiMember();$generation=$this->aiExpected($generation);$id=$this->aiId($id);
            $key='ai:import:'.$generation.':'.$id;
            if($saved=$this->localValue($key)) return json_decode($saved,true,512,JSON_THROW_ON_ERROR)['receipt']??['cancelled'=>true];
            $this->putLocal($key,'{"cancelled":true}');
            return ['cancelled'=>true];
        });
    }
    private function ensureImportCategory(string $category):void{
        $defaults=match($category){
            '衣物'=>['purchase','price','season','daily_cost','brand','tags','state','note'],
            '食品','药品','日用品'=>['expiry','purchase','shelf_life','price','brand','tags','state','note'],
            default=>['purchase','price','brand','tags','state','note']
        };
        $this->run("INSERT OR IGNORE INTO metadata(kind,value,fields_json) VALUES('category',?,?)",[$category,json_encode($defaults)]);
        if($this->itemContext!==null)$this->itemContext['known']['category'][$category]=true;
        // Original built-in consumable categories did not display the existing shelf-life field.
        if(in_array($category,['食品','药品','日用品'],true)){
            $row=$this->one("SELECT id,fields_json FROM metadata WHERE kind='category' AND value=?",[$category]);
            $fields=json_decode($row['fields_json'],true);
            if(in_array('expiry',$fields,true)&&!in_array('shelf_life',$fields,true)){$fields[]='shelf_life';$this->run('UPDATE metadata SET fields_json=? WHERE id=?',[json_encode($fields),$row['id']]);}
        }
    }
    public function text(array $d,string $key,string $label):string{$v=$d[$key]??'';if(!is_scalar($v)||trim((string)$v)==='')throw new InvalidArgumentException($label.'不能为空');if(strlen((string)$v)>500)throw new InvalidArgumentException($label.'太长');return trim((string)$v);}
    private function optionalText(mixed $value,string $label,?int $max=null,bool $trim=true):string{
        if(!is_scalar($value)&&$value!==null)throw new InvalidArgumentException($label.'应为文字');
        $text=(string)$value;
        if($max!==null&&strlen($text)>$max)throw new InvalidArgumentException($label.'太长');
        return $trim?trim($text):$text;
    }
    private function jsonArray(mixed $json,string $label,bool $object=false):array{
        try{$data=is_string($json)?json_decode($json,true,512,JSON_THROW_ON_ERROR):null;}
        catch(\JsonException){throw new InvalidArgumentException($label.'格式不正确');}
        if(!is_array($data)||($object?(substr(ltrim($json),0,1)!=='{'&&$data!==[]):(!array_is_list($data)||substr(ltrim($json),0,1)!=='[')))throw new InvalidArgumentException($label.'格式不正确');
        return $data;
    }
    private function metadataValues(array $d):array{
        $kind=$d['kind']??'';
        if(!in_array($kind,['location','category','state','tag','brand'],true))throw new InvalidArgumentException('基础资料类型不正确');
        $value=$this->text($d,'value','名称');
        $fields=$d['fields']??[];
        if(!is_array($fields))throw new InvalidArgumentException('分类字段不正确');
        foreach($fields as $field)if(!is_string($field)||!in_array($field,self::FIELDS,true))throw new InvalidArgumentException('分类字段不正确');
        $fields=array_values(array_unique($fields));
        $custom=$d['custom_fields']??[];
        if(!is_array($custom)||!array_is_list($custom)||count($custom)>20)throw new InvalidArgumentException('自定义字段最多20个');
        $seen=[];
        foreach($custom as &$field){
            if(!is_array($field))throw new InvalidArgumentException('自定义字段格式不正确');
            $key=$this->text(['key'=>$field['key']??bin2hex(random_bytes(6))],'key','字段标识');
            if(isset($seen[$key]))throw new InvalidArgumentException('自定义字段标识不能重复');
            $seen[$key]=true;
            $field=['key'=>$key,'label'=>$this->text($field,'label','字段名称'),'type'=>$field['type']??'text'];
            if(!in_array($field['type'],['text','number','date'],true))throw new InvalidArgumentException('字段类型不正确');
        }unset($field);
        return [$kind,$value,$fields,$custom];
    }
    private function validateBackup(array $data):void{
        foreach($data as $rows){
            if(!is_array($rows)||!array_is_list($rows))throw new InvalidArgumentException('备份数据表应为记录数组');
            foreach($rows as $row){
                if(!is_array($row)||!$row)throw new InvalidArgumentException('备份记录格式不正确');
                foreach($row as $value)if(!is_scalar($value)&&$value!==null)throw new InvalidArgumentException('备份字段格式不正确');
            }
        }
        // Backups preserve historical values. Input limits and a category's current
        // field types must not retroactively invalidate an application's own export.
        $settings=array_column($data['settings'],'value','key');
        $this->backupInteger($settings['reminder_days']??7,0,'备份提醒天数');
        foreach($data['members'] as $row)$this->backupText($row,'name','备份成员昵称');
        foreach($data['metadata'] as $row){
            if(!in_array($row['kind']??'',['location','category','state','tag','brand'],true))throw new InvalidArgumentException('备份基础资料类型不正确');
            $this->backupText($row,'value','备份基础资料名称');
            foreach($this->jsonArray($row['fields_json']??'[]','备份分类字段') as $field)if(!is_string($field))throw new InvalidArgumentException('备份分类字段应为文字');
            $rawCustom=$this->jsonArray($row['custom_fields_json']??'[]','备份自定义字段');
            foreach($rawCustom as $field){
                if(!is_array($field)||!isset($field['key'],$field['type']))throw new InvalidArgumentException('备份自定义字段缺少标识或类型');
                if(!is_scalar($field['key']))throw new InvalidArgumentException('备份自定义字段标识格式不正确');
                $this->backupText($field,'label','备份自定义字段名称');
                if(!in_array($field['type'],['text','number','date'],true))throw new InvalidArgumentException('备份自定义字段类型不正确');
            }
        }
        foreach($data['items'] as $row){
            $this->backupText($row,'name','备份物品名称');
            $this->number($row['quantity']??1,0,'备份物品数量');
            $this->optionalNumber($row['min_quantity']??null,'备份库存下限');
            $this->optionalNumber($row['price']??null,'备份购买总价');
            $this->backupInteger($row['reminder_days']??7,0,'备份提前天数');$this->reminderTime($row['reminder_time']??null);
            if(isset($row['shelf_life_days'])&&$row['shelf_life_days']!=='')$this->backupInteger($row['shelf_life_days'],0,'备份保质期');
            $this->date($row['due_date']??null);$this->date($row['purchased_date']??null);
            foreach($this->jsonArray($row['tags_json']??'[]','备份物品标签') as $tag)if(!is_string($tag))throw new InvalidArgumentException('备份物品标签应为文字');
            foreach($this->jsonArray($row['custom_json']??'{}','备份物品自定义字段',true) as $value)if(!is_scalar($value)&&$value!==null)throw new InvalidArgumentException('备份物品自定义字段应为文字、数字或日期');
        }
        foreach($data['reminders'] as $row){
            $this->backupText($row,'name','备份提醒名称');
            $this->validateReminderSchedule($row);
            if(isset($row['sort_order']))$this->backupInteger($row['sort_order'],0,'备份待办顺序');
            $this->backupInteger($row['reminder_days']??7,0,'备份提前天数');
            $this->backupInteger($row['period_interval']??1,1,'备份重复间隔');
            if(!in_array($row['period_unit']??'none',['none','day','week','month','year'],true))throw new InvalidArgumentException('备份重复周期不正确');
            if(!in_array($row['done']??0,[0,1,'0','1',false,true],true))throw new InvalidArgumentException('备份提醒完成状态不正确');
        }
        foreach($data['reminder_logs'] as $row){$this->date($row['scheduled_date']??null);$this->date($row['next_date']??null);}
        $listKinds=[];
        foreach($data['lists'] as $row){
            $this->backupText($row,'name','备份清单名称');
            $kind=$this->listKind($row['kind']??null);$scene=$row['scene']??null;
            if($kind==='outfit'&&$scene!==null)throw new InvalidArgumentException('备份穿搭不使用出门场景');
            if($kind==='outing'&&(!is_string($scene)||!in_array($scene,self::LIST_SCENES,true)))throw new InvalidArgumentException('备份出门场景不正确');
            $listKinds[(string)($row['id']??'')]=$kind;
        }
        foreach($data['list_entries'] as $row){
            if(trim($this->optionalText($row['title']??'','备份清单项目'))==='')throw new InvalidArgumentException('备份清单项目不能为空');
            $this->number($row['quantity']??1,0.000001,'备份清单数量');
            if(!in_array($row['checked']??0,[0,1,'0','1',false,true],true))throw new InvalidArgumentException('备份勾选状态不正确');
            $kind=$listKinds[(string)($row['list_id']??'')]??null;
            if($kind===null)throw new InvalidArgumentException('备份清单关联不存在');
            $this->listSlot($kind,$row['slot']??null);
            if($kind==='outfit'&&(bool)($row['checked']??0))throw new InvalidArgumentException('备份穿搭不能带待办勾选');
        }
        if(isset($settings['units']))$this->normalizeUnits($this->jsonArray($settings['units'],'备份单位'));
        foreach($data['item_photos']??[] as $row){$this->backupInteger($row['item_id']??0,1,'备份图片物品编号');$photo=$this->decodePhoto($row);if(!is_string($row['hash']??null)||!hash_equals($photo['hash'],$row['hash']))throw new InvalidArgumentException('备份图片校验失败');}
        foreach($data['import_batches']??[] as $row)if(!is_string($row['hash']??null)||!preg_match('/^[a-f0-9]{64}$/D',$row['hash']))throw new InvalidArgumentException('备份导入批次标识不正确');
        foreach($data['import_sources'] as $row)if(!is_string($row['source_key']??null)||!preg_match('/^[a-f0-9]{64}$/',$row['source_key']))throw new InvalidArgumentException('备份订单来源标识不正确');
    }
    private function backupText(array $row,string $key,string $label):void{
        if(trim($this->optionalText($row[$key]??'',$label))==='')throw new InvalidArgumentException($label.'不能为空');
    }
    private function backupInteger(mixed $value,int $min,string $label):void{
        if(filter_var($value,FILTER_VALIDATE_INT)===false||(int)$value<$min)throw new InvalidArgumentException($label.'需要填写有效整数');
    }
    public function number(mixed $v,float $min,string $label):float{if(!is_numeric($v)||!is_finite((float)$v)||(float)$v<$min)throw new InvalidArgumentException($label.'不是有效数量');return(float)$v;}
    private function optionalNumber(mixed $v,string $label):?float{return $v===null||$v===''?null:$this->number($v,0,$label);}
    private function integer(mixed $v,int $min,string $label):int{if(filter_var($v,FILTER_VALIDATE_INT)===false||(int)$v<$min||(int)$v>100000)throw new InvalidArgumentException($label.'需要填写有效整数');return(int)$v;}
    public function date(mixed $v):?string{if($v===null||$v==='')return null;if(!is_string($v)||!preg_match('/^\d{4}-\d{2}-\d{2}\z/',$v)||!($d=DateTimeImmutable::createFromFormat('!Y-m-d',$v))||$d->format('Y-m-d')!==$v)throw new InvalidArgumentException('日期应为有效的 YYYY-MM-DD');return$v;}
}
