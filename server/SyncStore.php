<?php
namespace Household;

use InvalidArgumentException;

/** Local-only authorization, atomic snapshot replacement, and one recovery point. */
trait SyncStore
{
    public function revision():string{return hash('sha256',json_encode($this->backup()['data'],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));}
    public function devices():array{
        $result=[];
        foreach($this->all("SELECT value FROM local_state WHERE key LIKE 'device:%' ORDER BY key") as $row){
            $device=json_decode($row['value'],true,512,JSON_THROW_ON_ERROR);unset($device['secret_hash']);
            if(!($device['revoked']??false))$result[]=$device;
        }
        return $result;
    }
    public function bindDevice(array $d):array{
        $id=$d['id']??'';$secret=$d['secret']??'';$member=(int)($d['member_id']??0);
        if(!is_string($id)||!preg_match('/^[a-f0-9]{32}$/D',$id)||!is_string($secret)||!preg_match('/^[a-f0-9]{64}$/D',$secret)||!$this->memberActive($member)||$member===1)throw new InvalidArgumentException('设备或成员信息不正确');
        $device=['id'=>$id,'name'=>$this->text($d,'name','设备名称'),'member_id'=>$member,'secret_hash'=>hash('sha256',$secret),'revoked'=>false,'bound_at'=>date(DATE_ATOM)];
        $this->putLocal('device:'.$id,json_encode($device,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
        unset($device['secret_hash']);return $device;
    }
    public function approveDevice(array $d):array{
        return $this->transaction(function()use($d){
            $this->putLocal('sync-write-lock','1');
            $id=$d['id']??'';$secret=$d['secret']??'';
            if(!is_string($id)||!preg_match('/^[a-f0-9]{32}$/D',$id)||!is_string($secret)||!preg_match('/^[a-f0-9]{64}$/D',$secret))throw new InvalidArgumentException('设备信息不正确');
            $name=$this->text($d,'name','设备名称');
            $member=$d['member_id']??0;
            if((!is_int($member)&&!is_string($member))||filter_var($member,FILTER_VALIDATE_INT)===false||(int)$member<0)throw new InvalidArgumentException('成员标识不正确');
            $member=(int)$member;
            if(array_key_exists('invitation_token',$d)){
                if(!is_string($d['invitation_token']))throw new InvalidArgumentException('邀请信息不正确');
                $invitation=$this->invitation($d['invitation_token']);
                if($member!==(int)$invitation['member_id'])throw new InvalidArgumentException('邀请与所选成员不一致');
            }
            if($member===1)throw new InvalidArgumentException('手机不能绑定为家庭创建者');
            if($member===0){$invitation=$this->invite(['name'=>$name]);$member=$invitation['member_id'];$this->join($invitation['token']);}
            else{
                $row=$this->one('SELECT * FROM members WHERE id=?',[$member]);
                if(!$row||$this->localValue('revoked:'.$member))throw new InvalidArgumentException('成员不存在或已被移除，请重新邀请');
                if($row['joined_at']===null){
                    if(!$row['invite_token'])throw new InvalidArgumentException('邀请已撤销');
                    $this->join($row['invite_token']);
                }
            }
            $existing=json_decode($this->localValue('device:'.$id)??'null',true);
            if($existing&&!($existing['revoked']??true)&&(int)$existing['member_id']!==$member)throw new InvalidArgumentException('设备已关联其他成员，请先解除原绑定');
            $result=$this->bindDevice(['id'=>$id,'secret'=>$secret,'name'=>$name,'member_id'=>$member]);
            return ['device_id'=>$id,'member_id'=>$member,'member_name'=>$this->one('SELECT name FROM members WHERE id=?',[$member])['name'],'device'=>$result];
        });
    }
    public function authenticateDevice(array $d):array{
        $id=$d['id']??'';$secret=$d['secret']??'';
        if(!is_string($id)||!preg_match('/^[a-f0-9]{32}$/D',$id)||!is_string($secret))throw new InvalidArgumentException('设备未绑定');
        $device=json_decode($this->localValue('device:'.$id)??'null',true);
        if(!$device||($device['revoked']??true)||!$this->memberActive((int)$device['member_id'])||!hash_equals($device['secret_hash'],hash('sha256',$secret)))throw new InvalidArgumentException('设备已解绑或成员已被移除，请重新邀请绑定');
        unset($device['secret_hash']);return $device;
    }
    public function unbindDevice(string $id,?array $deviceAuth=null):array{
        if(!preg_match('/^[a-f0-9]{32}$/D',$id))throw new InvalidArgumentException('设备标识不正确');
        return $this->transaction(function()use($id,$deviceAuth){
            $this->putLocal('sync-write-lock','1');
            if($deviceAuth!==null){$authenticated=$this->authenticateDevice($deviceAuth);if($authenticated['id']!==$id)throw new InvalidArgumentException('设备不能解除其他设备的绑定');}
            $device=json_decode($this->localValue('device:'.$id)??'null',true);if(!$device)throw new InvalidArgumentException('设备不存在');
            $device['revoked']=true;$this->putLocal('device:'.$id,json_encode($device));return ['unbound'=>true];
        });
    }
    public function snapshotForDevice(?array $deviceAuth=null):array{
        return $this->transaction(function()use($deviceAuth){
            // Permission and all exported tables share one SQLite read snapshot.
            // A revoked grant cannot be checked in an earlier CLI process and
            // then used to read a later household state.
            if($deviceAuth!==null)$this->authenticateDevice($deviceAuth);
            return $this->sharedBackup();
        });
    }
    public function recoveryInfo():?array{
        $raw=$this->localValue('recovery');if(!$raw)return null;
        $point=json_decode($raw,true,512,JSON_THROW_ON_ERROR);unset($point['snapshot']);return $point;
    }
    public function validateSnapshot(array $snapshot):array{
        if(strlen(json_encode($snapshot,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR))>40*1024*1024)throw new InvalidArgumentException('整份同步数据含图片超过40 MiB，请减少图片后重试');
        $directory=sys_get_temp_dir().'/household-sync-check-'.bin2hex(random_bytes(12));
        try{
            $temporary=new self($directory);$temporary->restore($snapshot);
            return ['family_name'=>$temporary->setting('family_name'),'items'=>(int)$temporary->one('SELECT COUNT(*) AS n FROM items')['n']];
        }finally{
            unset($temporary);
            foreach(glob($directory.'/*')?:[] as $file)unlink($file);
            if(is_dir($directory))rmdir($directory);
        }
    }
    public function applySnapshot(array $d):array{
        $id=$d['transfer_id']??'';$revision=$d['expected_revision']??'';$snapshot=$d['snapshot']??null;
        if(!is_string($id)||!preg_match('/^[a-f0-9]{32}$/D',$id)||!is_string($revision)||!preg_match('/^[a-f0-9]{64}$/D',$revision)||!is_array($snapshot))throw new InvalidArgumentException('同步请求不完整');
        $hash=hash('sha256',json_encode($snapshot,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
        // A remote device can provide historical identities, never new reusable
        // computer invitation credentials. Existing local grants are reapplied.
        if(is_array($snapshot['data']['members']??null))foreach($snapshot['data']['members'] as &$member)if(is_array($member))$member['invite_token']=null;
        unset($member);
        $this->validateSnapshot($snapshot);
        return $this->transaction(function()use($id,$revision,$snapshot,$hash,$d){
            $this->putLocal('sync-write-lock','1');
            if(isset($d['device_auth'])){
                if(!is_array($d['device_auth']))throw new InvalidArgumentException('设备认证信息不正确');
                $this->authenticateDevice($d['device_auth']);
            }
            if($old=$this->localValue('receipt:'.$id)){
                $result=json_decode($old,true,512,JSON_THROW_ON_ERROR);
                if(!hash_equals($result['hash'],$hash))throw new InvalidArgumentException('传输编号已使用，请重新发起同步');
                return $result;
            }
            if(!hash_equals($this->revision(),$revision))throw new InvalidArgumentException('本地数据已经变化，请重新确认覆盖');
            $before=$this->backup();
            $this->restore($snapshot);
            $this->putLocal('recovery',json_encode(['at'=>date(DATE_ATOM),'source'=>$this->optionalText($d['source']??'另一台设备','来源'),'items'=>count($before['data']['items']),'snapshot'=>$before],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
            $result=['applied'=>true,'transfer_id'=>$id,'hash'=>$hash,'revision'=>$this->revision()];
            $this->putLocal('receipt:'.$id,json_encode($result));
            // Only receipts are retained here, never extra snapshots.
            $this->run("DELETE FROM local_state WHERE key IN (SELECT key FROM local_state WHERE key LIKE 'receipt:%' ORDER BY rowid DESC LIMIT -1 OFFSET 64)");
            return $result;
        });
    }
    public function undoSnapshot(string $revision):array{
        return $this->transaction(function()use($revision){
            $this->putLocal('sync-write-lock','1');
            if(!hash_equals($this->revision(),$revision))throw new InvalidArgumentException('本地数据已经变化，请重新确认恢复');
            $raw=$this->localValue('recovery');if(!$raw)throw new InvalidArgumentException('没有可恢复的覆盖前备份');
            $point=json_decode($raw,true,512,JSON_THROW_ON_ERROR);$this->restore($point['snapshot']);
            $this->run("DELETE FROM local_state WHERE key='recovery'");return ['restored'=>true];
        });
    }
}
