<?php
require_once dirname(__DIR__).'/server/Store.php';
date_default_timezone_set('Asia/Shanghai');
$directory=getenv('HOME_INVENTORY_AI_TEST_DATA');
if(!$directory||!is_file($directory.'/.ai-test-owned'))throw new RuntimeException('Owned test directory required');
$store=new Household\Store($directory);$d=json_decode(stream_get_contents(STDIN),true,512,JSON_THROW_ON_ERROR);$path=$d['path'];$body=$d['body']??[];
try{
 $result=match($path){
  '/state'=>$store->state(),'/items'=>$store->saveItem($body),'/ai/context'=>$store->aiContext(),'/ai/query'=>$store->queryAiInventory($body),'/ai/household/query'=>$store->householdQuery($body),'/ai/household/preview'=>$store->householdPreview($body),'/ai/household/commit'=>$store->householdCommit($body),
  '/ai/actions/preview'=>$store->previewAiAction($body),'/ai/actions/commit'=>$store->commitAiAction($body),'/reset-generation'=>$store->resetAiGeneration(),
  default=>null
 };
 if($result===null&&preg_match('#^/ai/household/([^/?]+)(/undo|/cancel)?(?:\?generation=([a-f0-9]+))?$#',$path,$m))$result=match($m[2]??''){'/undo'=>$store->householdUndo($m[1],$body),'/cancel'=>$store->householdCancel($m[1],$body),default=>$store->householdReceipt($m[1],$m[3]??'')};
 if($result===null&&preg_match('#^/ai/actions/([^/?]+)(?:\?generation=([a-f0-9]+))?$#',$path,$m))$result=$store->aiAction($m[1],$m[2]??null);
 echo json_encode(['ok'=>true,'data'=>$result],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}catch(Throwable $e){echo json_encode(['ok'=>false,'message'=>$e->getMessage(),'code'=>$e instanceof Household\AiActionException?$e->codeName:'','status'=>$e instanceof Household\AiActionException?$e->status:422],JSON_UNESCAPED_UNICODE);}
