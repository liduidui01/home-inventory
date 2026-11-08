<?php
// CLI-only synthetic test adapter. Never part of the public router or package.
if(PHP_SAPI!=='cli'){http_response_code(404);exit;}
require dirname(__DIR__).'/server/Store.php';
date_default_timezone_set('Asia/Shanghai');
try{
    $d=json_decode(stream_get_contents(STDIN),true,512,JSON_THROW_ON_ERROR);
    $directory=getenv('HOME_INVENTORY_AI_TEST_DATA');
    if(!$directory||!is_file($directory.'/.ai-test-owned'))throw new RuntimeException('Owned temporary test directory required');
    $store=new Household\Store($directory,(int)($d['member_id']??1));
    $body=$d['body']??[];
    $start=$d['start_at']??0;
    if(is_numeric($start)&&$start>microtime(true)&&$start<microtime(true)+2)while(microtime(true)<$start)usleep(1000);
    $result=match($d['operation']??''){
        'context'=>$store->aiContext(),
        'preview'=>$store->previewAiAction($body),
        'commit'=>$store->commitAiAction($body),
        'cancel'=>$store->cancelAiMutation($d['id'],$body),
        'action'=>$store->aiAction($d['id'], $d['generation']??null),
        'undo'=>$store->undoAiAction($d['id'],$body),
        'backup'=>$store->backup(),
        'restore'=>$store->restore($body),
        'revision'=>['revision'=>$store->revision()],
        'recovery'=>$store->recoveryInfo(),
        'apply'=>$store->applySnapshot($body),
        'undoSnapshot'=>$store->undoSnapshot($body['expected_revision']),
        'saveItem'=>$store->saveItem($body,$d['id']??null),
        'consume'=>$store->consume($d['id'],$body),
        'archive'=>$store->archive($d['id'],true),
        'deleteItem'=>$store->deleteItem($d['id']),
        'saveMetadata'=>$store->saveMetadata($body,$d['id']??null),
        'saveList'=>$store->saveList($body),
        'invite'=>$store->invite($body),
        'join'=>$store->join($body['token']),
        'removeMember'=>$store->removeMember($d['id']),
        'memberActive'=>['active'=>$store->memberActive($d['id'])],
        default=>throw new InvalidArgumentException('Unknown test operation')
    };
    echo json_encode(['ok'=>true,'data'=>$result],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}catch(Throwable $error){
    echo json_encode(['ok'=>false,'error'=>$error->getMessage(),'class'=>get_class($error),
        'code'=>property_exists($error,'codeName')?$error->codeName:null,
        'status'=>property_exists($error,'status')?$error->status:null],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}
