package app.homeinventory

import android.Manifest
import android.os.Build
import android.net.Uri
import android.provider.Settings
import android.app.Activity
import android.content.Intent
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
    private val dictation by lazy { HouseholdDictation(context.applicationContext) }
    private var speechPermission:PluginCall?=null
    private var permissionGranted=false
    private var paused=false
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
        if(paused||speechPermission!=null){call.reject("当前无法开始听写","busy");return@authorized}
        if(getPermissionState("microphone")==com.getcapacitor.PermissionState.GRANTED)startDictation(call)
        else {
            speechPermission=call
            requestPermissionForAlias("microphone",call,"microphoneResult")
        }
    }
    @PermissionCallback private fun microphoneResult(call:PluginCall){
        if(speechPermission!==call)return
        if(getPermissionState("microphone")!=com.getcapacitor.PermissionState.GRANTED){
            speechPermission=null
            call.reject("需要麦克风权限才能听写，可继续使用键盘","permission")
        }else{
            permissionGranted=true
            resumeDictation()
        }
    }
    private fun resumeDictation(){
        if(paused||!permissionGranted)return
        val call=speechPermission?:return
        permissionGranted=false
        speechPermission=null
        if(localOrigin())startDictation(call) else call.reject("当前页面无法听写","unavailable")
    }
    private fun startDictation(call:PluginCall){
        dictation.start { text,code ->
            if(code==null)call.resolve(JSObject().put("text",text))else call.reject("听写未完成",code)
        }
    }
    @PluginMethod fun stopSpeech(call:PluginCall) = authorized(call) {endPendingDictation();dictation.stop();call.resolve()}
    @PluginMethod fun cancelSpeech(call:PluginCall) = authorized(call) {endPendingDictation();dictation.cancel();call.resolve()}
    private fun endPendingDictation(){
        speechPermission?.resolve(JSObject().put("text",""))
        speechPermission=null
        permissionGranted=false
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
    override fun handleOnPause(){paused=true;dictation.cancel();if(::syncClient.isInitialized)syncClient.foreground(false);super.handleOnPause()}
    override fun handleOnResume(){paused=false;resumeDictation();if(::syncClient.isInitialized)syncClient.foreground(true);super.handleOnResume();HouseholdNotifications.executor.execute{HouseholdNotifications.rebuild(context,false)}}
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
    override fun handleOnDestroy(){endPendingDictation();dictation.close();if(::syncClient.isInitialized)syncClient.close();networkExecutor.shutdownNow();if(::store.isInitialized)databaseExecutor.execute{store.close()};databaseExecutor.shutdown();super.handleOnDestroy()}
}
