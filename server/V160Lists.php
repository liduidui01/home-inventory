<?php
namespace Household;

use InvalidArgumentException;

/** Typed combinations reuse inventory references; only outgoing lists are checkable. */
trait V160Lists
{
    public const LIST_KINDS=['outing','outfit'];
    public const LIST_SCENES=['travel','work','sport','custom'];
    public const OUTFIT_SLOTS=['upper','lower','shoes','accessory'];
    private function listKind(mixed $kind):string{
        if(!is_string($kind)||!in_array($kind,self::LIST_KINDS,true))throw new InvalidArgumentException('清单类型不正确');return $kind;
    }
    private function listScene(string $kind,mixed $scene):?string{
        if($kind==='outfit')return null;
        if($scene===null||$scene==='')return 'custom';
        if(!is_string($scene)||!in_array($scene,self::LIST_SCENES,true))throw new InvalidArgumentException('出门场景不正确');return $scene;
    }
    private function listSlot(string $kind,mixed $slot):?string{
        if($kind==='outing'){if($slot!==null&&$slot!=='')throw new InvalidArgumentException('出门清单不使用穿搭部位');return null;}
        if(!is_string($slot)||!in_array($slot,self::OUTFIT_SLOTS,true))throw new InvalidArgumentException('请选择有效的穿搭部位');return $slot;
    }
    private function listEntryValues(array $d,string $kind):array{
        $itemId=$d['item_id']??null;
        if(!empty($itemId)&&((!is_int($itemId)&&!is_string($itemId))||filter_var($itemId,FILTER_VALIDATE_INT)===false||(int)$itemId<1))throw new InvalidArgumentException('关联物品标识不正确');
        $item=!empty($itemId)?$this->one('SELECT id,name FROM items WHERE id=?',[(int)$itemId]):null;
        if(!empty($itemId)&&!$item)throw new InvalidArgumentException('关联物品不存在');
        $title=$this->optionalText($d['title']??'','清单项目');if($title==='')$title=$item['name']??'';
        if($title==='')throw new InvalidArgumentException('请选择物品或填写清单项目');
        $quantity=$this->number($d['quantity']??1,0.000001,'数量');$slot=$this->listSlot($kind,$d['slot']??null);
        $checked=$d['checked']??false;if(!in_array($checked,[false,true,0,1],true))throw new InvalidArgumentException('勾选状态不正确');
        if($kind==='outfit'&&(bool)$checked)throw new InvalidArgumentException('衣物穿搭不使用待办勾选');
        return [$item['id']??null,$title,$quantity,(int)(bool)$checked,$slot];
    }
    public function saveList(array $d,?int $id=null):array{
        return $this->transaction(function()use($d,$id){
            $this->putLocal('list-write-lock','1');
            $existing=$id?$this->one('SELECT * FROM lists WHERE id=?',[$id]):null;if($id&&!$existing)throw new InvalidArgumentException('清单不存在');
            $name=$this->text($d,'name','清单名称');$note=$this->optionalText($d['note']??'','备注',null,false);
            $kind=$this->listKind($d['kind']??$existing['kind']??'outing');
            $scene=$this->listScene($kind,array_key_exists('scene',$d)?$d['scene']:($existing['scene']??null));
            $entries=null;
            if(array_key_exists('entries',$d)){
                if(!is_array($d['entries'])||!array_is_list($d['entries'])||count($d['entries'])>20000)throw new InvalidArgumentException('清单项目应为最多20,000条的数组');
                $entries=[];foreach($d['entries'] as $entry){if(!is_array($entry)||array_is_list($entry))throw new InvalidArgumentException('清单项目应为对象');$entries[]=$this->listEntryValues($entry,$kind);}
            }elseif($existing&&$existing['kind']!==$kind){
                foreach($this->all('SELECT * FROM list_entries WHERE list_id=?',[$id]) as $entry)$this->listEntryValues($entry,$kind);
            }
            if($id)$this->run('UPDATE lists SET name=?,note=?,kind=?,scene=? WHERE id=?',[$name,$note,$kind,$scene,$id]);
            else{$this->run('INSERT INTO lists(name,note,kind,scene) VALUES(?,?,?,?)',[$name,$note,$kind,$scene]);$id=(int)$this->db->lastInsertId();}
            if($entries!==null){$this->run('DELETE FROM list_entries WHERE list_id=?',[$id]);foreach($entries as $values)$this->run('INSERT INTO list_entries(list_id,item_id,title,quantity,checked,slot) VALUES(?,?,?,?,?,?)',[$id,...$values]);}
            return ['id'=>$id];
        });
    }
    public function saveListEntry(int $list,array $d):array{
        return $this->transaction(function()use($list,$d){
            $this->putLocal('list-write-lock','1');$record=$this->one('SELECT kind FROM lists WHERE id=?',[$list]);if(!$record)throw new InvalidArgumentException('清单不存在');
            $values=$this->listEntryValues($d,$record['kind']);$this->run('INSERT INTO list_entries(list_id,item_id,title,quantity,checked,slot) VALUES(?,?,?,?,?,?)',[$list,...$values]);return ['id'=>(int)$this->db->lastInsertId()];
        });
    }
    public function toggleEntry(int $id,array $d):array{
        return $this->transaction(function()use($id,$d){
            $this->putLocal('list-write-lock','1');$row=$this->one('SELECT l.kind FROM list_entries e JOIN lists l ON l.id=e.list_id WHERE e.id=?',[$id]);if(!$row)throw new InvalidArgumentException('清单项目不存在');
            if($row['kind']==='outfit')throw new InvalidArgumentException('衣物穿搭不使用待办勾选');if(!is_bool($d['checked']??null))throw new InvalidArgumentException('勾选状态不正确');
            $this->run('UPDATE list_entries SET checked=? WHERE id=?',[$d['checked']?1:0,$id]);return ['saved'=>true];
        });
    }
    public function resetList(int $id):array{
        return $this->transaction(function()use($id){
            $this->putLocal('list-write-lock','1');$row=$this->one('SELECT kind FROM lists WHERE id=?',[$id]);if(!$row)throw new InvalidArgumentException('清单不存在');
            if($row['kind']==='outfit')throw new InvalidArgumentException('衣物穿搭不能重置勾选');$this->run('UPDATE list_entries SET checked=0 WHERE list_id=?',[$id]);return ['saved'=>true];
        });
    }
}
