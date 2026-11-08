<?php
// CLI-only test clock and actor adapter. Never copied into the application payload.
if(PHP_SAPI!=='cli'){http_response_code(404);exit;}
require dirname(__DIR__).'/server/Store.php';
date_default_timezone_set('Asia/Shanghai');
try{
    $raw=stream_get_contents(STDIN);$d=json_decode($raw,true,512,JSON_THROW_ON_ERROR);$typed=json_decode($raw);
    if(!isset($typed->body->query)||!is_object($typed->body->query))throw new InvalidArgumentException('AI 查询条件应为对象');
    foreach(['ids','categories'] as $key)if(property_exists($typed->body->query,$key)&&!is_array($typed->body->query->$key))throw new InvalidArgumentException('AI 查询列表应为数组');
    $directory=getenv('HOME_INVENTORY_AI_TEST_DATA');
    if(!$directory||!is_file($directory.'/.ai-test-owned'))throw new RuntimeException('Owned synthetic directory required');
    $store=new Household\Store($directory,$d['member_id']??1);
    if(array_key_exists('member_id',$d))$store->memberId=$d['member_id'];
    $value=$store->queryAiInventory($d['body'],$d['today']??null);
    echo json_encode(['ok'=>true,'data'=>$value],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}catch(Throwable $error){echo json_encode(['ok'=>false,'error'=>$error->getMessage(),'class'=>get_class($error),'code'=>property_exists($error,'codeName')?$error->codeName:null,'status'=>property_exists($error,'status')?$error->status:null],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);}
