package app.homeinventory

import android.Manifest
import android.os.Build
import android.net.Uri
import android.provider.Settings
import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import androidx.activity.result.ActivityResult
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.ActivityCallback
import com.getcapacitor.annotation.CapacitorPlugin
import com.getcapacitor.annotation.Permission
import com.getcapacitor.annotation.PermissionCallback
import org.json.JSONObject
import java.util.concurrent.Executors

@CapacitorPlugin(name="Household",permissions=[Permission(alias="notifications",strings=[Manifest.permission.POST_NOTIFICATIONS]),Permission(alias="microphone",strings=[Manifest.permission.RECORD_AUDIO])])
class HouseholdPlugin:Plugin() {
    private val databaseExecutor=Executors.newSingleThreadExecutor()
    private val networkExecutor=Executors.newSingleThreadExecutor()
    private lateinit var store:HouseholdStore
    private lateinit var syncClient:HouseholdSync
    private var filePickerOpen=false
    private var recognizer:SpeechRecognizer?=null
    private var speechCall:PluginCall?=null
    private var systemSpeechOpen=false
    override fun load(){store=HouseholdStore(context);syncClient=HouseholdSync(context,store);ExportCache(context).cleanExpired();HouseholdNotifications.executor.execute{HouseholdNotifications.rebuild(context,false)}}
    private fun localOrigin():Boolean {
        val url=bridge.webView.url?:return false
        return try{val uri=android.net.Uri.parse(url);uri.scheme=="https"&&uri.host=="localhost"}catch(e:Exception){false}
    }
    private fun authorized(call:PluginCall,action:()->Unit) {
        activity.runOnUiThread{try{if(!localOrigin())call.reject("不允许非本地页面访问家庭数据") else action()}catch(e:Exception){call.reject(e.message?:"本地组件暂时不可用",e)}}
    }
    @PluginMethod fun request(call:PluginCall) = authorized(call) {
        val path=call.getString("path")?:"";val method=call.getString("method","GET")?:"GET";val body=call.getObject("body")?:JSObject()
        databaseExecutor.execute{try{val response=store.request(path,method,JSONObject(body.toString()));if(HouseholdMutationEffects.shouldRebuild(path,method,response))HouseholdNotifications.rebuild(context);call.resolve(JSObject(response.toString()))}catch(e:Exception){call.reject("本地数据操作失败，请重试",e)}}
    }
    @PluginMethod fun sync(call:PluginCall) = authorized(call) {
        val action=call.getString("action")?:"";val body=call.getObject("body")?:JSObject()
        val executor=if(action in setOf("status","undo","applyDownload","approve","reject","unbindIncoming"))databaseExecutor else networkExecutor
        executor.execute{try{val result=syncClient.execute(action,JSONObject(body.toString()));if(action in setOf("undo","applyDownload") || (action=="approve" && result.optBoolean("applied")))HouseholdNotifications.rebuild(context);call.resolve(JSObject().put("content",result.toString()))}catch(e:Exception){call.reject(e.message?:"设备联动失败，原数据保留",e)}}
    }
    @PluginMethod fun pdfAttachment(call:PluginCall) = authorized(call) {
        val content=call.getString("content").orEmpty()
        networkExecutor.execute {
            try{call.resolve(JSObject(HouseholdPdf.read(context,content).toString()))}
            catch(e:Exception){call.reject(e.message?:"无法读取 PDF")}
        }
    }
    @PluginMethod fun speech(call:PluginCall) = authorized(call) {
        if(speechCall!=null||systemSpeechOpen){call.reject("正在识别语音","busy");return@authorized}
        val intent=speechIntent()
        if(call.getBoolean("system",false)==true){
            if(intent.resolveActivity(context.packageManager)==null){call.reject("设备没有可用的系统听写","unavailable");return@authorized}
            systemSpeechOpen=true
            try{startActivityForResult(call,intent,"speechResult")}catch(e:Exception){systemSpeechOpen=false;call.reject("无法打开系统听写","unavailable")}
        }else if(Build.VERSION.SDK_INT<31||!SpeechRecognizer.isOnDeviceRecognitionAvailable(context)){
            call.reject("设备暂无法在本机识别中文","system_required")
        }else if(getPermissionState("microphone")!=com.getcapacitor.PermissionState.GRANTED)requestPermissionForAlias("microphone",call,"microphoneResult")
        else startLocalSpeech(call)
    }
    @PermissionCallback private fun microphoneResult(call:PluginCall){
        if(getPermissionState("microphone")==com.getcapacitor.PermissionState.GRANTED)startLocalSpeech(call)
        else call.reject("需要麦克风权限才能听写，可继续使用键盘","permission")
    }
    private fun speechIntent()=Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
        .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        .putExtra(RecognizerIntent.EXTRA_LANGUAGE,"zh-CN").putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE,true)
        .putExtra(RecognizerIntent.EXTRA_MAX_RESULTS,1)
    @ActivityCallback private fun speechResult(call:PluginCall?,result:ActivityResult){
        systemSpeechOpen=false
        val text=result.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull().orEmpty()
        call?.resolve(JSObject().put("text",if(result.resultCode==Activity.RESULT_OK)text else ""))
    }
    private fun startLocalSpeech(call:PluginCall){
        if(Build.VERSION.SDK_INT<31||!SpeechRecognizer.isOnDeviceRecognitionAvailable(context)){
            call.reject("设备暂无法在本机识别中文","system_required");return
        }
        if(speechCall!=null){call.reject("正在识别语音","busy");return}
        speechCall=call
        try{
            val engine=SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
            recognizer=engine
            engine.setRecognitionListener(object:RecognitionListener{
                override fun onResults(results:Bundle?){finishSpeech(results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty())}
                override fun onError(error:Int){when(error){
                    SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED,SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE,SpeechRecognizer.ERROR_CLIENT->finishSpeech("", "system_required")
                    SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS->finishSpeech("", "permission")
                    else->finishSpeech("", "no_speech")
                }}
                override fun onReadyForSpeech(params:Bundle?)=Unit
                override fun onBeginningOfSpeech()=Unit
                override fun onRmsChanged(rmsdB:Float)=Unit
                override fun onBufferReceived(buffer:ByteArray?)=Unit
                override fun onEndOfSpeech()=Unit
                override fun onPartialResults(partialResults:Bundle?)=Unit
                override fun onEvent(eventType:Int,params:Bundle?)=Unit
            })
            engine.startListening(speechIntent())
        }catch(_:Exception){finishSpeech("", "system_required")}
    }
    @PluginMethod fun stopSpeech(call:PluginCall) = authorized(call) {recognizer?.stopListening();call.resolve()}
    @PluginMethod fun cancelSpeech(call:PluginCall) = authorized(call) {finishSpeech("");call.resolve()}
    private fun finishSpeech(text:String,code:String?=null){
        val call=speechCall
        speechCall=null
        val engine=recognizer
        recognizer=null
        engine?.destroy()
        if(code==null)call?.resolve(JSObject().put("text",text))else call?.reject("语音识别未完成",code)
    }
    @PluginMethod fun notifications(call:PluginCall) = authorized(call) {
        when(call.getString("action","status")) {
            "enable"->{
                if(Build.VERSION.SDK_INT>=33&&androidx.core.content.ContextCompat.checkSelfPermission(context,Manifest.permission.POST_NOTIFICATIONS)!=android.content.pm.PackageManager.PERMISSION_GRANTED){
                    context.getSharedPreferences("household-local-notifications",android.content.Context.MODE_PRIVATE).edit().putBoolean("enabled",true).apply()
                    HouseholdNotifications.requested(context);requestPermissionForAlias("notifications",call,"notificationPermissionResult")
                }else{HouseholdNotifications.executor.execute{HouseholdNotifications.setEnabled(context,true);call.resolve(JSObject(HouseholdNotifications.status(context).toString()))}}
            }
            "disable"->HouseholdNotifications.executor.execute{HouseholdNotifications.setEnabled(context,false);call.resolve(JSObject(HouseholdNotifications.status(context).toString()))}
            "requestSettings"->{
                activity.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE,context.packageName))
                call.resolve(JSObject(HouseholdNotifications.status(context).toString()))
            }
            "requestExact"->{
                if(Build.VERSION.SDK_INT>=31&&!context.getSystemService(android.app.AlarmManager::class.java).canScheduleExactAlarms())activity.startActivity(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM,Uri.parse("package:"+context.packageName)))
                call.resolve(JSObject(HouseholdNotifications.status(context).toString()))
            }
            "status"->call.resolve(JSObject(HouseholdNotifications.status(context).toString()))
            else->call.reject("不支持的通知设置")
        }
    }
    @PermissionCallback private fun notificationPermissionResult(call:PluginCall){HouseholdNotifications.executor.execute{HouseholdNotifications.rebuild(context);call.resolve(JSObject(HouseholdNotifications.status(context).toString()))}}
    @PluginMethod fun getLaunchRoute(call:PluginCall) = authorized(call) {
        val preferences=context.getSharedPreferences("household-local-notifications",android.content.Context.MODE_PRIVATE)
        val route=preferences.getString("pending_route",null);preferences.edit().remove("pending_route").apply()
        call.resolve(JSObject().apply{if(route!=null)put("route",route)})
    }
    override fun handleOnPause(){finishSpeech("");if(::syncClient.isInitialized)syncClient.foreground(false);super.handleOnPause()}
    override fun handleOnResume(){if(::syncClient.isInitialized)syncClient.foreground(true);super.handleOnResume();HouseholdNotifications.executor.execute{HouseholdNotifications.rebuild(context,false)}}
    @PluginMethod fun saveFile(call:PluginCall) = authorized(call) {
        if(filePickerOpen){call.reject("请先完成当前文件保存");return@authorized}
        val name=(call.getString("name")?:"家庭完整备份.json").map{if(it=='/'||it=='\\'||it.code<32)'_' else it}.joinToString("").take(150)
        val type=(call.getString("type")?:"application/json").substringBefore(';')
        filePickerOpen=true
        databaseExecutor.execute{
            var file:java.io.File?=null
            try{
                file=ExportCache(context).prepare(call.data)
                activity.runOnUiThread{try{
                    check(localOrigin()){"当前页面不允许导出家庭数据"}
                    val intent=Intent(Intent.ACTION_CREATE_DOCUMENT).apply{addCategory(Intent.CATEGORY_OPENABLE);setType(type);putExtra(Intent.EXTRA_TITLE,name)}
                    startActivityForResult(call,intent,"fileSaved")
                }catch(e:Exception){filePickerOpen=false;file?.delete();call.reject("无法打开文件保存位置，请稍后重试",e)}}
            }catch(e:Exception){activity.runOnUiThread{filePickerOpen=false};file?.delete();call.reject(e.message?:"无法准备导出文件，请检查剩余空间",e)}
        }
    }
    @ActivityCallback private fun fileSaved(call:PluginCall?,result:ActivityResult) {
        filePickerOpen=false;if(call==null)return
        val file=try{ExportCache(context).locate(call.data)}catch(e:Exception){call.reject(e.message,e);return}
        val uri=result.data?.data
        if(result.resultCode!=Activity.RESULT_OK||uri==null){file.delete();call.resolve(JSObject().put("saved",false));return}
        if(uri.scheme!="content"||uri.authority==context.packageName+".fileprovider"){
            file.delete();call.reject("所选保存位置不受支持，请选择系统文件管理器中的文件夹");return
        }
        databaseExecutor.execute{
            try {
                check(file.isFile){"临时备份已失效，请重新导出"}
                context.contentResolver.openOutputStream(uri,"wt")?.use{output->file.inputStream().use{it.copyTo(output)};output.flush()}?:throw IllegalStateException("无法写入选择的文件")
                call.resolve(JSObject().put("saved",true))
            }catch(e:Exception){call.reject("文件保存失败，请检查剩余空间与所选位置",e)}
            finally{file.delete()}
        }
    }
    override fun handleOnDestroy(){finishSpeech("");if(::syncClient.isInitialized)syncClient.close();networkExecutor.shutdownNow();if(::store.isInitialized)databaseExecutor.execute{store.close()};databaseExecutor.shutdown();super.handleOnDestroy()}
}
