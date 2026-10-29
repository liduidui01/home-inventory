package app.homeinventory

import android.app.Activity
import android.content.Intent
import androidx.activity.result.ActivityResult
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.ActivityCallback
import com.getcapacitor.annotation.CapacitorPlugin
import org.json.JSONObject
import java.util.concurrent.Executors

@CapacitorPlugin(name="Household")
class HouseholdPlugin:Plugin() {
    private val databaseExecutor=Executors.newSingleThreadExecutor()
    private val networkExecutor=Executors.newSingleThreadExecutor()
    private lateinit var store:HouseholdStore
    private lateinit var syncClient:HouseholdSync
    private var filePickerOpen=false
    override fun load(){store=HouseholdStore(context);syncClient=HouseholdSync(context,store);ExportCache(context).cleanExpired()}
    private fun localOrigin():Boolean {
        val url=bridge.webView.url?:return false
        return try{val uri=android.net.Uri.parse(url);uri.scheme=="https"&&uri.host=="localhost"}catch(e:Exception){false}
    }
    private fun authorized(call:PluginCall,action:()->Unit) {
        activity.runOnUiThread{try{if(!localOrigin())call.reject("不允许非本地页面访问家庭数据") else action()}catch(e:Exception){call.reject(e.message?:"本地组件暂时不可用",e)}}
    }
    @PluginMethod fun request(call:PluginCall) = authorized(call) {
        val path=call.getString("path")?:"";val method=call.getString("method","GET")?:"GET";val body=call.getObject("body")?:JSObject()
        databaseExecutor.execute{try{val response=store.request(path,method,JSONObject(body.toString()));call.resolve(JSObject(response.toString()))}catch(e:Exception){call.reject("本地数据操作失败，请重试",e)}}
    }
    @PluginMethod fun sync(call:PluginCall) = authorized(call) {
        val action=call.getString("action")?:"";val body=call.getObject("body")?:JSObject()
        val executor=if(action in setOf("status","undo","applyDownload"))databaseExecutor else networkExecutor
        executor.execute{try{val result=syncClient.execute(action,JSONObject(body.toString()));call.resolve(JSObject().put("content",result.toString()))}catch(e:Exception){call.reject(e.message?:"设备联动失败，原数据保留",e)}}
    }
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
    override fun handleOnDestroy(){if(::syncClient.isInitialized)syncClient.close();networkExecutor.shutdownNow();if(::store.isInitialized)databaseExecutor.execute{store.close()};databaseExecutor.shutdown();super.handleOnDestroy()}
}
