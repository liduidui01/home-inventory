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
try{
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
    $store=new Store($data,(int)($_SESSION['member_id']??1));
    $member=$store->memberId;
    // Release the file lock before database work; family members can browse concurrently.
    session_write_close();
    $setMember=function(int $id):void{session_start();session_regenerate_id(true);$_SESSION['member_id']=$id;session_write_close();};
    if($method==='GET'&&$path==='/api/v1/state'){
        $json=json_encode($store->state(),JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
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
    if($method==='GET'&&$path==='/api/v1/health')respond(['status'=>'ok','application'=>'home-inventory','schema'=>2]);
    if($method==='POST'&&$path==='/api/v1/items')respond($store->saveItem($body),201);
    if(preg_match('#^/api/v1/items/([1-9][0-9]*)(?:/(consume|archive|restore|history))?$#',$path,$m)){
        $id=(int)$m[1];$action=$m[2]??'';
        if($method==='PUT'&&$action==='')respond($store->saveItem($body,$id));
        if($method==='DELETE'&&$action==='')respond($store->deleteItem($id));
        if($method==='GET'&&$action==='history')respond($store->itemHistory($id));
        if($method==='POST'&&$action==='consume')respond($store->consume($id,$body));
        if($method==='POST'&&in_array($action,['archive','restore'],true))respond($store->archive($id,$action==='archive'));
    }
    if($method==='POST'&&$path==='/api/v1/metadata')respond($store->saveMetadata($body),201);
    if(preg_match('#^/api/v1/metadata/([1-9][0-9]*)$#',$path,$m)){if($method==='PUT')respond($store->saveMetadata($body,(int)$m[1]));if($method==='DELETE')respond($store->deleteMetadata((int)$m[1]));}
    if($method==='PUT'&&$path==='/api/v1/settings')respond($store->saveSettings($body));
    if($method==='POST'&&$path==='/api/v1/reminders')respond($store->saveReminder($body),201);
    if(preg_match('#^/api/v1/reminders/([1-9][0-9]*)(?:/(complete))?$#',$path,$m)){if($method==='PUT'&&empty($m[2]))respond($store->saveReminder($body,(int)$m[1]));if($method==='DELETE'&&empty($m[2]))respond($store->deleteReminder((int)$m[1]));if($method==='POST'&&isset($m[2]))respond($store->completeReminder((int)$m[1],$body));}
    if($method==='POST'&&$path==='/api/v1/lists')respond($store->saveList($body),201);
    if(preg_match('#^/api/v1/lists/([1-9][0-9]*)(?:/(entries|reset))?$#',$path,$m)){if($method==='PUT'&&empty($m[2]))respond($store->saveList($body,(int)$m[1]));if($method==='DELETE'&&empty($m[2]))respond($store->deleteList((int)$m[1]));if($method==='POST'&&($m[2]??'')==='entries')respond($store->saveListEntry((int)$m[1],$body),201);if($method==='POST'&&($m[2]??'')==='reset')respond($store->resetList((int)$m[1]));}
    if(preg_match('#^/api/v1/list-entries/([1-9][0-9]*)$#',$path,$m)){if($method==='PUT')respond($store->toggleEntry((int)$m[1],$body));if($method==='DELETE')respond($store->deleteEntry((int)$m[1]));}
    if($method==='POST'&&$path==='/api/v1/family/invite')respond($store->invite($body),201);
    if($method==='POST'&&$path==='/api/v1/family/switch'){$r=$store->switchMember($body);$setMember($r['member_id']);respond($r);}
    if(preg_match('#^/api/v1/invitations/([a-f0-9]{48})$#',$path,$m)){if($method==='GET')respond($store->invitation($m[1]));if($method==='POST'){$r=$store->join($m[1]);$setMember($r['member_id']);respond($r);}}
    if($method==='GET'&&$path==='/api/v1/backup')respond($store->backup());
    if($method==='POST'&&$path==='/api/v1/backup/restore')respond($store->restore($body));
    if($method==='POST'&&$path==='/api/v1/imports/preview')respond($store->previewImport($body));
    if($method==='POST'&&$path==='/api/v1/imports/commit')respond($store->commitImport($body));
    respond(['error'=>'接口不存在'],404);
}catch(InvalidArgumentException|JsonException $e){respond(['error'=>$e->getMessage()],422);}
catch(PDOException $e){error_log((string)$e);respond(['error'=>str_contains($e->getMessage(),'UNIQUE')?'已有同名资料，请修改名称':'数据写入失败，本次操作已取消'],422);}
catch(Throwable $e){error_log((string)$e);respond(['error'=>'服务暂时不可用，请查看本机终端日志'],500);}
