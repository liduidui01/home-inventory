<?php
$path=parse_url($_SERVER['REQUEST_URI'],PHP_URL_PATH)?:'/';
if(str_starts_with($path,'/api/')){require dirname(__DIR__).'/server/api.php';exit;}
if($path==='/home/'){header('Location: /home',true,302);exit;}
if(preg_match('#^/join/[a-f0-9]{48}$#',$path)){http_response_code(410);header('Content-Type: text/plain; charset=UTF-8');echo '家庭邀请已停用。请在应用「设置 → 设备与通知」中扫码连接。';exit;}
if(!in_array($path,['/','/home','/apps','/mine','/items','/reminders','/lists','/settings','/import','/assistant','/ai','/ai/setup'],true)&&!preg_match('#^/items/[1-9][0-9]*$#',$path)){http_response_code(404);header('Content-Type: text/plain; charset=UTF-8');echo '页面不存在';exit;}
header('Content-Type: text/html; charset=UTF-8');header('Cache-Control: no-store');
$file=__DIR__.'/app/index.html';if(!is_file($file)){http_response_code(503);echo '请先构建前端';exit;}readfile($file);
