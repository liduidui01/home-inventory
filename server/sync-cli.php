<?php
// Private process interface. Never reachable through the public HTTP router.
if(PHP_SAPI!=='cli'){http_response_code(404);exit;}
date_default_timezone_set(getenv('HOME_INVENTORY_TIMEZONE')?:'Asia/Shanghai');
require __DIR__.'/Store.php';
try{
    $raw=stream_get_contents(STDIN,40*1024*1024+1);if(strlen($raw)>40*1024*1024)throw new InvalidArgumentException('同步数据超过40MB');
    $d=json_decode($raw,true,512,JSON_THROW_ON_ERROR);$store=new Household\Store(getenv('HOME_INVENTORY_DATA')?:dirname(__DIR__).'/data');
    $operation=$d['operation']??'';
    $result=match($operation){
        'capabilities'=>['schema'=>5,'backup_versions'=>[1,2,3,4,5],'max_bytes'=>40*1024*1024],
        'status'=>['schema'=>5,'backup_versions'=>[1,2,3,4,5],'revision'=>$store->revision(),'recovery'=>$store->recoveryInfo(),'devices'=>$store->devices()],
        'authenticate'=>$store->authenticateDevice($d),
        'bind'=>$store->bindDevice($d),
        'approveDevice'=>$store->approveDevice($d),
        'unbind'=>$store->unbindDevice((string)($d['id']??''),$d['device_auth']??null),
        'invite'=>$store->invite($d),
        'invitation'=>$store->invitation((string)($d['token']??'')),
        'join'=>$store->join((string)($d['token']??'')),
        'snapshot'=>$store->snapshotForDevice($d['device_auth']??null),
        'validate'=>$store->validateSnapshot($d['snapshot']??[]),
        'apply'=>$store->applySnapshot($d),
        'result'=>json_decode($store->localValue('receipt:'.($d['transfer_id']??''))??'null',true),
        'undo'=>$store->undoSnapshot((string)($d['expected_revision']??'')),
        default=>throw new InvalidArgumentException('不支持的同步操作')
    };
    echo json_encode(['ok'=>true,'data'=>$result],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}catch(Throwable $e){fwrite(STDERR,$e->getMessage());echo json_encode(['ok'=>false,'error'=>$e instanceof InvalidArgumentException?$e->getMessage():'同步失败，原数据保留'],JSON_UNESCAPED_UNICODE);exit(1);}
