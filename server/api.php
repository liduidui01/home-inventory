<?php
use Household\Store;

date_default_timezone_set(getenv('HOME_INVENTORY_TIMEZONE') ?: 'Asia/Shanghai');
require __DIR__.'/Store.php';
$path=parse_url($_SERVER['REQUEST_URI'],PHP_URL_PATH)?:'/';
$method=$_SERVER['REQUEST_METHOD'];
header('Cache-Control: no-store');
header('Content-Type: application/json; charset=UTF-8');
header('X-Content-Type-Options: nosniff');
function respond(mixed $value,int $status=200):never{http_response_code($status);echo json_encode($value,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);exit;}
function validateAiMutationTypes(mixed $typed):void{
    if(($typed->operation??null)==='update_items'){
        if(!isset($typed->updates)||!is_array($typed->updates))throw new InvalidArgumentException('AI 修改目标应为数组');
        foreach($typed->updates as $entry){
            if(!is_object($entry)||!isset($entry->changes)||!is_object($entry->changes))throw new InvalidArgumentException('AI 修改字段应为对象');
            if(property_exists($entry->changes,'tags')&&!is_array($entry->changes->tags))throw new InvalidArgumentException('AI 标签应为数组');
            if(property_exists($entry->changes,'custom_values')&&!is_object($entry->changes->custom_values))throw new InvalidArgumentException('AI 自定义字段应为对象');
        }
    }elseif(($typed->operation??null)==='archive_items'&&(!isset($typed->ids)||!is_array($typed->ids)))throw new InvalidArgumentException('AI 归档目标应为数组');
}
function validateAiDocumentTypes(mixed $typed):void{
    if(!isset($typed->document)||!is_object($typed->document))throw new InvalidArgumentException('AI 整理文档应为对象');
    foreach(['metadata','items','reminders','lists'] as $section)if(property_exists($typed->document,$section)&&!is_array($typed->document->$section))throw new InvalidArgumentException($section.' 应为数组');
    foreach($typed->document->items??[] as $item)if(is_object($item)&&property_exists($item,'custom_values')&&$item->custom_values!==null&&!is_object($item->custom_values))throw new InvalidArgumentException('AI 自定义字段应为对象');
    if(($typed->version??null)===3){
        foreach($typed->document->metadata??[] as $row)if(is_object($row))foreach(['fields','custom_fields'] as $field)if(property_exists($row,$field)&&$row->$field!==null&&!is_array($row->$field))throw new InvalidArgumentException('AI 分类字段应为数组');
        foreach($typed->document->items??[] as $row)if(is_object($row)&&property_exists($row,'tags')&&$row->tags!==null&&!is_array($row->tags))throw new InvalidArgumentException('AI 标签应为数组');
        foreach($typed->document->lists??[] as $row)if(is_object($row)&&property_exists($row,'entries')&&!is_array($row->entries))throw new InvalidArgumentException('AI 清单项目应为数组');
    }
}
try{
    if(!str_starts_with($path,'/api/v1/'))respond(['error'=>'接口不存在'],404);
    if($path==='/api/v1/family/invite'||str_starts_with($path,'/api/v1/invitations/'))
        respond(['error'=>'家庭邀请已停用。请在设备与通知中扫码连接。','code'=>'INVITATION_RETIRED'],410);
    if(!in_array($method,['GET','HEAD'],true)){
        $origin=$_SERVER['HTTP_ORIGIN']??'';$expected=(!empty($_SERVER['HTTPS'])&&$_SERVER['HTTPS']!=='off'?'https://':'http://').($_SERVER['HTTP_HOST']??'');
        if($origin!==''&&$origin!==$expected)respond(['error'=>'不允许来自其他网站的修改请求'],403);
        $raw=file_get_contents('php://input',false,null,0,40*1024*1024+1);
        if(strlen($raw)>40*1024*1024)respond(['error'=>'请求超过40MB，请减少本次选择的文件'],413);
        if($raw!==''&&!str_starts_with(strtolower($_SERVER['CONTENT_TYPE']??''),'application/json'))respond(['error'=>'请使用JSON请求'],415);
        $body=$raw===''?[]:json_decode($raw,true,512,JSON_THROW_ON_ERROR);
        if($raw!==''&&(($raw[strspn($raw," \t\r\n")]??'')!=='{'||!is_array($body)))throw new InvalidArgumentException('请求应为JSON对象');
    }else$body=[];
    $data=getenv('HOME_INVENTORY_DATA')?:dirname(__DIR__).'/data';
    if(!is_dir($data))mkdir($data,0700,true);
    session_save_path($data);session_name('HOUSEHOLDSID');session_set_cookie_params(['httponly'=>true,'samesite'=>'Lax','secure'=>!empty($_SERVER['HTTPS'])&&$_SERVER['HTTPS']!=='off','path'=>'/']);session_start();
    if($method==='GET'&&$path==='/api/v1/health')respond(['status'=>'ok','application'=>'home-inventory','schema'=>5,'backup_versions'=>[1,2,3,4,5]]);
    if($method==='POST'&&$path==='/api/v1/auth/owner'){
        $expected=getenv('HOME_INVENTORY_OWNER_TOKEN')?:'';
        if(strlen($expected)<48||!is_string($body['token']??null)||!hash_equals($expected,$body['token']))respond(['error'=>'管理端验证失败'],403);
        new Store($data);
        session_regenerate_id(true);$_SESSION=['owner'=>true,'owner_issuer'=>hash('sha256',$expected),'member_id'=>1,'principal_id'=>1];session_write_close();respond(['authenticated'=>true]);
    }
    $store=new Store($data,(int)($_SESSION['member_id']??1));
    $runtimeToken=getenv('HOME_INVENTORY_OWNER_TOKEN')?:'';
    $owner=($_SESSION['owner']??false)===true&&strlen($runtimeToken)>=48&&is_string($_SESSION['owner_issuer']??null)&&hash_equals(hash('sha256',$runtimeToken),$_SESSION['owner_issuer']);
    if(($_SESSION['owner']??false)===true&&!$owner)$_SESSION=[];
    if(!$owner){
        if(!isset($_SESSION['principal_id']))respond(['error'=>'请从电脑应用打开','code'=>'AUTH_REQUIRED'],401);
        if(!$store->memberActive((int)$_SESSION['principal_id'])){$_SESSION=[];session_destroy();respond(['error'=>'你已被移出家庭，无法继续访问电脑数据','code'=>'MEMBER_REMOVED'],403);}
        $store->memberId=(int)$_SESSION['principal_id'];
    }
    if($owner&&$store->memberId!==1&&!$store->memberActive($store->memberId)){
        // Removing the currently selected attribution nickname must not leave
        // subsequent manager writes attributed to a removed household member.
        $store->memberId=1;$_SESSION['member_id']=1;
    }
    $requireOwner=function()use($owner):void{if(!$owner)respond(['error'=>'此操作仅限电脑管理端'],403);};
    if($path==='/api/v1/sync/status'&&$method==='GET'){$requireOwner();respond(['revision'=>$store->revision(),'recovery'=>$store->recoveryInfo(),'devices'=>$store->devices()]);}
    if($path==='/api/v1/sync/undo'&&$method==='POST'){$requireOwner();respond($store->undoSnapshot((string)($body['expected_revision']??'')));}
    if(preg_match('#^/api/v1/sync/devices/([a-f0-9]{32})$#',$path,$m)&&$method==='DELETE'){$requireOwner();respond($store->unbindDevice($m[1]));}
    $member=$store->memberId;
    $principal=$owner?1:(int)($_SESSION['principal_id']??0);
    // Release the file lock before database work; family members can browse concurrently.
    session_write_close();
    $setMember=function(int $id):void{session_start();session_regenerate_id(true);$_SESSION['member_id']=$id;session_write_close();};
    if($path==='/api/v1/ui/context'&&$method==='GET')respond($store->uiContext());
    if($path==='/api/v1/ui/actions'&&$method==='POST')respond($store->uiCommit($body));
    if(preg_match('#^/api/v1/ui/actions/([a-zA-Z0-9_-]{1,80})(/undo|/cancel)?$#',$path,$m)){
        if($method==='GET'&&empty($m[2]))respond($store->uiReceipt($m[1],(string)($_GET['generation']??'')));
        if($method==='POST'&&($m[2]??'')==='/undo')respond($store->uiUndo($m[1],$body));
        if($method==='POST'&&($m[2]??'')==='/cancel')respond($store->uiCancel($m[1],$body));
    }
    if($method==='POST'&&$path==='/api/v1/ai/household/query')respond($store->householdQuery($body));
    if($method==='POST'&&$path==='/api/v1/ai/household/preview')respond($store->householdPreview($body));
    if($method==='POST'&&$path==='/api/v1/ai/household/commit')respond($store->householdCommit($body));
    if(preg_match('#^/api/v1/ai/household/([a-zA-Z0-9_-]{1,80})(/undo|/cancel)?$#',$path,$m)){
        if($method==='GET'&&empty($m[2]))respond($store->householdReceipt($m[1],(string)($_GET['generation']??'')));
        if($method==='POST'&&($m[2]??'')==='/undo')respond($store->householdUndo($m[1],$body));
        if($method==='POST'&&($m[2]??'')==='/cancel')respond($store->householdCancel($m[1],$body));
    }
    if($method==='GET'&&$path==='/api/v1/ai/context')respond($store->aiContext());
    if($method==='POST'&&$path==='/api/v1/ai/query'){
        try{
            $typed=json_decode($raw);if(!isset($typed->query)||!is_object($typed->query))throw new InvalidArgumentException('AI 查询条件应为对象');
            foreach(['ids','categories'] as $field)if(property_exists($typed->query,$field)&&!is_array($typed->query->$field))throw new InvalidArgumentException('AI 查询列表应为数组');
            respond($store->queryAiInventory($body));
        }catch(Household\AiActionException $e){throw $e;}
        catch(InvalidArgumentException $e){respond(['error'=>$e->getMessage()],400);}
    }
    if($method==='POST'&&in_array($path,['/api/v1/ai/actions/preview','/api/v1/ai/actions/commit'],true)){
        $typed=json_decode($raw);
        if(($typed->version??null)===2){
            validateAiMutationTypes($typed);
            respond($path==='/api/v1/ai/actions/preview'?$store->previewAiAction($body):$store->commitAiAction($body));
        }
        validateAiDocumentTypes($typed);
        respond($path==='/api/v1/ai/actions/preview'?$store->previewAiAction($body):$store->commitAiAction($body));
    }
    if(preg_match('#^/api/v1/ai/actions/([a-zA-Z0-9_-]{1,80})(/undo|/cancel)?$#',$path,$m)){
        if($method==='GET'&&empty($m[2])){
            if(isset($_GET['generation'])&&!is_string($_GET['generation']))throw new InvalidArgumentException('AI 数据代次不正确');
            respond($store->aiAction($m[1],$_GET['generation']??null));
        }
        if($method==='POST'&&($m[2]??null)==='/cancel'){$typed=json_decode($raw);if(($typed->version??null)===3)validateAiDocumentTypes($typed);else validateAiMutationTypes($typed);respond($store->cancelAiMutation($m[1],$body));}
        if($method==='POST'&&($m[2]??null)==='/undo')respond($store->undoAiAction($m[1],$body));
    }
    if($method==='GET'&&$path==='/api/v1/state'){
        $state=$store->state();$state['can_manage_members']=$owner;$state['self_member_id']=$principal;$json=json_encode($state,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
        $etag='"'.hash('sha256',$json).'"';
        header('ETag: '.$etag);
        // Conditional requests are kept in application memory, never in an HTTP cache.
        foreach(explode(',',$_SERVER['HTTP_IF_NONE_MATCH']??'') as $candidate){
            $candidate=trim($candidate);
            if($candidate==='*'||$candidate===$etag||$candidate==='W/'.$etag){http_response_code(304);exit;}
        }
        echo $json;
        exit;
    }
    if($method==='GET'&&$path==='/api/v1/health')respond(['status'=>'ok','application'=>'home-inventory','schema'=>5,'backup_versions'=>[1,2,3,4,5]]);
    if($method==='POST'&&$path==='/api/v1/items/batch')respond($store->batchItems($body));
    if($method==='POST'&&$path==='/api/v1/items/clear-archive')respond($store->clearArchive($body));
    if(preg_match('#^/api/v1/items/([1-9][0-9]*)/photo$#',$path,$m)){
        $id=(int)$m[1];if($method==='GET'){$photo=$store->photo($id);respond($photo??['error'=>'此物品没有主图'],$photo?200:404);}if($method==='PUT')respond($store->savePhoto($id,$body));if($method==='DELETE')respond($store->savePhoto($id,null));
    }
    if($method==='POST'&&$path==='/api/v1/items')respond($store->householdAudit('items','save',null,fn()=>$store->saveItem($body)),201);
    if(preg_match('#^/api/v1/items/([1-9][0-9]*)(?:/(consume|archive|restore|history))?$#',$path,$m)){
        $id=(int)$m[1];$action=$m[2]??'';
        if($method==='PUT'&&$action==='')respond($store->householdAudit('items','save',$id,fn()=>$store->saveItem($body,$id)));
        if($method==='DELETE'&&$action==='')respond($store->householdAudit('items','delete',$id,fn()=>$store->deleteItem($id)));
        if($method==='GET'&&$action==='history')respond($store->itemHistory($id));
        if($method==='POST'&&$action==='consume')respond($store->householdAudit('items','consume',$id,fn()=>$store->consume($id,$body)));
        if($method==='POST'&&in_array($action,['archive','restore'],true))respond($store->householdAudit('items','archive_or_restore',$id,fn()=>$store->archive($id,$action==='archive')));
    }
    if($method==='POST'&&$path==='/api/v1/metadata')respond($store->householdAudit('metadata','save',null,fn()=>$store->saveMetadata($body)),201);
    if(preg_match('#^/api/v1/metadata/([1-9][0-9]*)$#',$path,$m)){if($method==='PUT')respond($store->householdAudit('metadata','save',(int)$m[1],fn()=>$store->saveMetadata($body,(int)$m[1])));if($method==='DELETE')respond($store->householdAudit('metadata','delete',(int)$m[1],fn()=>$store->deleteMetadata((int)$m[1])));}
    if($method==='PUT'&&$path==='/api/v1/settings')respond($store->saveSettings($body));
    if($method==='POST'&&$path==='/api/v1/reminders')respond($store->householdAudit('reminders','save',null,fn()=>$store->saveReminder($body)),201);
    if($method==='GET'&&$path==='/api/v1/reminder-completions')respond($store->reminderCompletions());
    if(in_array($method,['PUT','DELETE'],true)&&preg_match('#^/api/v1/reminder-completions/([1-9][0-9]*)$#',$path,$m))respond($store->changeReminderCompletion((int)$m[1],$body,$method==='DELETE'));
    if(preg_match('#^/api/v1/reminders/([1-9][0-9]*)(?:/(complete))?$#',$path,$m)){if($method==='PUT'&&empty($m[2]))respond($store->householdAudit('reminders','save',(int)$m[1],fn()=>$store->saveReminder($body,(int)$m[1])));if($method==='DELETE'&&empty($m[2]))respond($store->householdAudit('reminders','delete',(int)$m[1],fn()=>$store->deleteReminder((int)$m[1])));if($method==='POST'&&isset($m[2]))respond($store->householdAudit('reminders','complete_or_renew',(int)$m[1],fn()=>$store->completeReminder((int)$m[1],$body)));}
    if(in_array($method,['POST','PUT'],true)&&preg_match('#^/api/v1/lists(?:/[1-9][0-9]*)?$#',$path)&&array_key_exists('entries',$body)){
        $typed=json_decode($raw);if(!is_array($typed->entries))throw new InvalidArgumentException('清单项目应为数组');
    }
    if($method==='POST'&&$path==='/api/v1/lists')respond($store->householdAudit('lists','save',null,fn()=>$store->saveList($body)),201);
    if(preg_match('#^/api/v1/lists/([1-9][0-9]*)(?:/(entries|reset))?$#',$path,$m)){if($method==='PUT'&&empty($m[2]))respond($store->householdAudit('lists','save',(int)$m[1],fn()=>$store->saveList($body,(int)$m[1])));if($method==='DELETE'&&empty($m[2]))respond($store->householdAudit('lists','delete',(int)$m[1],fn()=>$store->deleteList((int)$m[1])));if($method==='POST'&&($m[2]??'')==='entries')respond($store->householdAudit('list_entries','create',null,fn()=>$store->saveListEntry((int)$m[1],$body)),201);if($method==='POST'&&($m[2]??'')==='reset')respond($store->householdAudit('lists','reset',(int)$m[1],fn()=>$store->resetList((int)$m[1])));}
    if(preg_match('#^/api/v1/list-entries/([1-9][0-9]*)$#',$path,$m)){if($method==='PUT')respond($store->householdAudit('list_entries','check',(int)$m[1],fn()=>$store->toggleEntry((int)$m[1],$body)));if($method==='DELETE')respond($store->householdAudit('list_entries','delete',(int)$m[1],fn()=>$store->deleteEntry((int)$m[1])));}
    if($method==='PUT'&&$path==='/api/v1/family/me')respond($store->renameSelf($principal,$body));
    if($method==='DELETE'&&preg_match('#^/api/v1/family/members/([1-9][0-9]*)$#',$path,$m)){$requireOwner();respond($store->removeMember((int)$m[1]));}
    if($method==='POST'&&$path==='/api/v1/family/switch'){$requireOwner();$r=$store->switchMember($body);$setMember($r['member_id']);respond($r);}
    if($method==='GET'&&$path==='/api/v1/backup')respond($owner?$store->backup():$store->sharedBackup());
    if($method==='POST'&&$path==='/api/v1/backup/validate'){$requireOwner();respond($store->validateSnapshot($body)+['revision'=>$store->revision()]);}
    if($method==='POST'&&$path==='/api/v1/backup/restore'){
        $requireOwner();
        respond($store->transaction(function()use($store,$body){
            if(isset($body['expected_revision'])&&(!is_string($body['expected_revision'])||!hash_equals($store->revision(),$body['expected_revision'])))throw new InvalidArgumentException('家庭数据已变化，请重新选择备份并核对');
            return $store->restore($body);
        }));
    }
    if($method==='POST'&&in_array($path,['/api/v1/household-import/preview','/api/v1/household-import/commit'],true)){
        $typed=json_decode($raw);if(!isset($typed->document)||!is_object($typed->document))throw new InvalidArgumentException('家庭整理文件应为对象');foreach(['metadata','items','reminders','lists'] as $section)if(property_exists($typed->document,$section)&&!is_array($typed->document->$section))throw new InvalidArgumentException($section.' 应为数组');
    }
    if($method==='POST'&&$path==='/api/v1/household-import/preview')respond(($body['assistant_inspect']??false)===true?$store->transaction(fn()=>[...$store->previewHouseholdImport($body),'revision'=>$store->revision()]):$store->previewHouseholdImport($body));
    if($method==='POST'&&$path==='/api/v1/household-import/commit')respond(isset($body['request_id'])?$store->withImportReceipt('household',$body,fn($input)=>$store->commitHouseholdImport($input)):$store->commitHouseholdImport($body));
    if($method==='POST'&&$path==='/api/v1/imports/preview')respond($store->previewImport($body));
    if($method==='POST'&&$path==='/api/v1/imports/commit')respond($store->commitImport($body));
    if($method==='GET'&&preg_match('#^/api/v1/imports/receipts/([a-zA-Z0-9_-]{1,80})$#',$path,$m))respond($store->importReceipt($m[1],$_GET['generation']??null));
    if($method==='POST'&&preg_match('#^/api/v1/imports/receipts/([a-zA-Z0-9_-]{1,80})/cancel$#',$path,$m))respond($store->cancelImport($m[1],$body['generation']??null));
    respond(['error'=>'接口不存在'],404);
}catch(Household\AiActionException $e){respond(['error'=>$e->getMessage(),'code'=>$e->codeName],$e->status);}
catch(InvalidArgumentException|JsonException $e){respond(['error'=>$e->getMessage()],422);}
catch(PDOException $e){error_log((string)$e);respond(['error'=>str_contains($e->getMessage(),'UNIQUE')?'已有同名资料，请修改名称':'数据写入失败，本次操作已取消'],422);}
catch(Throwable $e){error_log((string)$e);respond(['error'=>'服务暂时不可用，请查看本机终端日志'],500);}
