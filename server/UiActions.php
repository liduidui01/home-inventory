<?php
namespace Household;
use InvalidArgumentException;

/** Direct user actions share domain transactions, never model configuration or AI receipts. */
trait UiActions {
    public function uiContext():array{return $this->transaction(function(){$this->aiMember();return ['generation'=>$this->aiGeneration(),'revision'=>$this->revision()];});}
    private function uiPlan(array $d):array{
        $this->aiKeys($d,['request_id','generation','revision','action','ids','values']);
        $action=$d['action']??'';$ids=$d['ids']??[];$values=$d['values']??[];
        if(!is_array($ids)||!array_is_list($ids)||!count($ids)||count($ids)>10000||count(array_unique($ids,SORT_REGULAR))!==count($ids))throw new InvalidArgumentException('请选择1至10000条不重复记录');
        foreach($ids as $id)if(!is_int($id)||$id<1)throw new InvalidArgumentException('记录编号不正确');
        if(!is_array($values)||($values&&!array_is_list($values)&&array_filter(array_keys($values),'is_int'))||($values&&array_is_list($values)))throw new InvalidArgumentException('操作字段应为对象');
        $resource='items';$op=$action;
        if(in_array($action,['consume','restock'],true)){$this->aiKeys($values,['quantity']);$this->number($values['quantity']??null,0.000001,'数量');}
        elseif(in_array($action,['move','categorize'],true)){$field=$action==='move'?'location':'category';$this->aiKeys($values,[$field]);if(!is_string($values[$field]??null))throw new InvalidArgumentException('请选择目标'.$field);$op='update';}
        elseif(in_array($action,['archive','restore'],true)){$this->aiKeys($values,[]);}
        elseif($action==='complete'){$resource='reminders';$this->aiKeys($values,[]);}
        elseif($action==='reorder_reminder'){
            $this->aiKeys($values,['anchor','date','position']);
            if(count($ids)!==1||!is_int($values['anchor']??null)||$values['anchor']<1||!is_string($values['date']??null)||!in_array($values['position']??'', ['before','after'],true))throw new InvalidArgumentException('请选择待办的新位置');
            $this->date($values['date']);$resource='reminders';$op='reorder';
        }
        else throw new InvalidArgumentException('不支持的直接操作');
        return array_map(fn($id)=>['resource'=>$resource,'action'=>$op,'id'=>$id,'values'=>$values],$ids);
    }
    private function uiSave(array $d):array{
        require_once __DIR__.'/HouseholdImport.php';$this->aiKeys($d,['request_id','generation','revision','action','ids','values']);
        $resource=['save_item'=>'items','save_reminder'=>'reminders','save_list'=>'lists'][$d['action']];$ids=$d['ids']??[];$values=$d['values']??[];
        if(!is_array($ids)||!array_is_list($ids)||count($ids)>1||isset($ids[0])&&(!is_int($ids[0])||$ids[0]<1)||!is_array($values)||array_is_list($values))throw new InvalidArgumentException('表单数据不正确');
        return $this->transaction(function()use($d,$resource,$ids,$values){$this->aiLock();$this->aiMember();$gen=$this->aiExpected($d['generation']??null);$id=$this->aiId($d['request_id']??null);$hash=hash('sha256',HouseholdImport::canonical([$d['action'],$ids,$values]));
            if($raw=$this->localValue('ui:form:'.$id)){$r=json_decode($raw,true);if($r['generation']!==$gen||$r['request_hash']!==$hash)throw new AiActionException('UI_REQUEST_CONFLICT','请求编号已用于其他内容');return $r;}
            if($this->localValue('ui:household:'.$id))throw new AiActionException('UI_REQUEST_CONFLICT','请求编号已用于其他操作');
            if($this->localValue('ui:household-cancel:'.$id))throw new AiActionException('AI_REQUEST_CANCELLED','这次操作已取消');
            if(!is_string($d['revision']??null)||!hash_equals($this->revision(),$d['revision']))throw new AiActionException('UI_TARGET_CHANGED','家庭数据有更新，请核对后重新保存');
            $target=$ids[0]??null;$result=$this->householdAudit($resource,'save',$target,fn()=>match($resource){'items'=>$this->saveItem($values,$target),'reminders'=>$this->saveReminder($values,$target),'lists'=>$this->saveList($values,$target)});
            $r=['version'=>1,'request_id'=>$id,'request_hash'=>$hash,'generation'=>$gen,'status'=>'committed','results'=>[$result],'can_undo'=>false];$this->putLocal('ui:form:'.$id,json_encode($r,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));$this->run("DELETE FROM local_state WHERE key IN (SELECT key FROM local_state WHERE key LIKE 'ui:form:%' ORDER BY rowid DESC LIMIT -1 OFFSET 64)");return $r;
        });
    }
    public function uiCommit(array $d):array{
        $action=$d['action']??'';
        $newReminder=$action==='save_reminder'&&($d['ids']??null)===[];
        if(in_array($action,['save_item','save_reminder','save_list'],true)&&!$newReminder)return $this->uiSave($d);
        require_once __DIR__.'/HouseholdImport.php';$id=$this->aiId($d['request_id']??null);
        if($newReminder){
            // Preserve recovery of a pre-upgrade form receipt.
            if($this->localValue('ui:form:'.$id))return $this->uiSave($d);
            $this->aiKeys($d,['request_id','generation','revision','action','ids','values']);
            if(!is_array($d['values']??null)||array_is_list($d['values']))throw new InvalidArgumentException('表单数据不正确');
            $ops=[['resource'=>'reminders','action'=>'create','values'=>$d['values']]];
        }else $ops=$this->uiPlan($d);
        return $this->transaction(function()use($d,$ops,$id){
            $this->aiLock();$this->aiMember();$gen=$this->aiExpected($d['generation']??null);
            $request=['version'=>4,'generation'=>$gen,'request_id'=>$id,'operations'=>$ops];
            if($this->localValue('ui:form:'.$id))throw new AiActionException('UI_REQUEST_CONFLICT','请求编号已用于其他操作');
            if($this->localValue('ui:household:'.$id)){$this->householdCommit($request,'ui');return $this->uiReceipt($id,$gen);}
            if(!is_string($d['revision']??null)||!hash_equals($this->revision(),$d['revision']))throw new AiActionException('UI_TARGET_CHANGED','家庭数据有更新，请刷新后重新操作');
            $prepared=$this->householdPrepare($ops,$gen);$request['preview_hash']=$prepared['hash'];
            $r=$this->householdCommit($request,'ui');$r['after_revision']=$this->revision();
            $this->putLocal('ui:household:'.$id,json_encode($r,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR));
            $this->run("DELETE FROM local_state WHERE key IN (SELECT key FROM local_state WHERE key LIKE 'ui:household:%' ORDER BY rowid DESC LIMIT -1 OFFSET 64)");
            return $r;
        });
    }
    public function uiReceipt(string $id,string $generation):array{
        return $this->transaction(function()use($id,$generation){$this->aiMember();$this->aiExpected($generation);if($raw=$this->localValue('ui:form:'.$this->aiId($id))){$r=json_decode($raw,true);if($r['generation']!==$generation)throw new AiActionException('UI_STALE_GENERATION','家庭数据已替换');return $r;}$r=$this->householdReceipt($id,$generation,'ui');$r['can_undo']=$r['can_undo']&&isset($r['after_revision'])&&hash_equals($this->revision(),$r['after_revision']);return $r;});
    }
    public function uiCancel(string $id,array $d):array{return $this->transaction(function()use($id,$d){$this->aiLock();$this->aiExpected($d['generation']??null);if($this->localValue('ui:form:'.$this->aiId($id)))return ['cancelled'=>false,'receipt'=>$this->uiReceipt($id,$d['generation'])];return $this->householdCancel($id,$d,'ui');});}
    public function uiUndo(string $id,array $d):array{
        return $this->transaction(function()use($id,$d){$this->aiLock();$r=$this->uiReceipt($id,$d['generation']??'');if($r['status']==='undone')return $r;if(!$r['can_undo'])throw new AiActionException('UI_UNDO_CONFLICT','数据已有后续修改，不能撤销；请查看当前记录');return $this->householdUndo($id,$d,'ui');});
    }
}
