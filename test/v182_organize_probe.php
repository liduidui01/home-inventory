<?php
// CLI-only adapter for owned synthetic temporary households.
if(PHP_SAPI!=='cli'){http_response_code(404);exit;}
require dirname(__DIR__).'/server/Store.php';
date_default_timezone_set('Asia/Shanghai');
try{
    $d=json_decode(stream_get_contents(STDIN),true,512,JSON_THROW_ON_ERROR);
    $directory=getenv('HOME_INVENTORY_AI_TEST_DATA');
    if(!$directory||!is_file($directory.'/.ai-test-owned'))throw new RuntimeException('Owned temporary test directory required');
    $store=new Household\Store($directory,(int)($d['member_id']??1));$body=$d['body']??[];
    $start=$d['start_at']??0;
    if(is_numeric($start)&&$start>microtime(true)&&$start<microtime(true)+2)while(microtime(true)<$start)usleep(1000);
    $result=match($d['operation']??''){
        'context'=>$store->aiContext(),'preview'=>$store->previewAiAction($body),'commit'=>$store->commitAiAction($body),
        'cancel'=>$store->cancelAiMutation($d['id'],$body),'action'=>$store->aiAction($d['id'],$d['generation']??null),
        'undo'=>$store->undoAiAction($d['id'],$body),'backup'=>$store->backup(),'restore'=>$store->restore($body),
        'saveItem'=>$store->saveItem($body,$d['id']??null),'consume'=>$store->consume($d['id'],$body),'archive'=>$store->archive($d['id'],true),
        'saveMetadata'=>$store->saveMetadata($body,$d['id']??null),'saveReminder'=>$store->saveReminder($body,$d['id']??null),
        'completeReminder'=>$store->completeReminder($d['id'],$body),'deleteReminder'=>$store->deleteReminder($d['id']),
        'saveList'=>$store->saveList($body,$d['id']??null),'saveEntry'=>$store->saveListEntry($d['id'],$body),
        'toggleEntry'=>$store->toggleEntry($d['id'],$body),'deleteEntry'=>$store->deleteEntry($d['id']),'deleteList'=>$store->deleteList($d['id']),
        'filePreview'=>$store->previewHouseholdImport($body),'fileCommit'=>$store->commitHouseholdImport($body),
        default=>throw new InvalidArgumentException('Unknown test operation')
    };
    echo json_encode(['ok'=>true,'data'=>$result],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}catch(Throwable $error){
    echo json_encode(['ok'=>false,'error'=>$error->getMessage(),'class'=>get_class($error),'code'=>property_exists($error,'codeName')?$error->codeName:null],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}
