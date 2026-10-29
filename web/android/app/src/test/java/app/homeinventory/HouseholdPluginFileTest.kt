package app.homeinventory

import android.app.Activity
import android.content.ContentProvider
import android.content.ContentValues
import android.content.Intent
import android.content.pm.ProviderInfo
import android.database.Cursor
import android.net.Uri
import android.os.Looper
import android.os.ParcelFileDescriptor
import androidx.activity.result.ActivityResult
import androidx.appcompat.app.AppCompatActivity
import com.getcapacitor.Bridge
import com.getcapacitor.JSObject
import com.getcapacitor.PluginCall
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode
import org.robolectric.shadows.ShadowContentResolver
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdPluginFileTest {
    private lateinit var controller:ActivityController<AppCompatActivity>
    private lateinit var activity:AppCompatActivity
    private lateinit var plugin:HouseholdPlugin
    private val files=ArrayList<File>()
    private class RecordingCall(options:JSObject):PluginCall(null,"Household","synthetic-file-callback","saveFile",options) {
        val completed=CountDownLatch(1)
        var error:String?=null
        var result:JSObject?=null
        override fun reject(message:String?,code:String?,exception:Exception?,data:JSObject?){error=message;completed.countDown()}
        override fun resolve(data:JSObject?){result=data;completed.countDown()}
    }
    private class DocumentsProvider(private val target:File):ContentProvider() {
        override fun onCreate()=true
        override fun openFile(uri:Uri,mode:String):ParcelFileDescriptor=ParcelFileDescriptor.open(target,ParcelFileDescriptor.MODE_CREATE or ParcelFileDescriptor.MODE_TRUNCATE or ParcelFileDescriptor.MODE_WRITE_ONLY)
        override fun getType(uri:Uri)="application/json"
        override fun query(uri:Uri,projection:Array<out String>?,selection:String?,selectionArgs:Array<out String>?,sortOrder:String?):Cursor?=null
        override fun insert(uri:Uri,values:ContentValues?):Uri?=null
        override fun update(uri:Uri,values:ContentValues?,selection:String?,selectionArgs:Array<out String>?)=0
        override fun delete(uri:Uri,selection:String?,selectionArgs:Array<out String>?)=0
    }
    @Before fun create(){
        controller=Robolectric.buildActivity(AppCompatActivity::class.java).setup()
        activity=controller.get()
        // The callback only needs Context. A real Bridge requires a WebView update
        // service, which Robolectric does not provide; keep this fixture narrow.
        val unsafeClass=Class.forName("sun.misc.Unsafe")
        val unsafe=unsafeClass.getDeclaredField("theUnsafe").apply{isAccessible=true}.get(null)
        val bridge=unsafeClass.getMethod("allocateInstance",Class::class.java).invoke(unsafe,Bridge::class.java) as Bridge
        Bridge::class.java.getDeclaredField("context").apply{isAccessible=true}.set(bridge,activity)
        plugin=HouseholdPlugin().apply{setBridge(bridge)}
    }
    @After fun close(){
        if(::plugin.isInitialized)HouseholdPlugin::class.java.getDeclaredMethod("handleOnDestroy").apply{isAccessible=true}.invoke(plugin)
        if(::controller.isInitialized)controller.pause().stop().destroy()
        shadowOf(Looper.getMainLooper()).idle()
        files.forEach{it.delete()}
    }
    private fun staged():Pair<RecordingCall,File> {
        val options=JSObject().put("content","合成备份内容，仅用于测试").put("name","合成备份.json").put("type","application/json")
        val file=ExportCache(activity).prepare(options);files.add(file)
        return RecordingCall(options) to file
    }
    private fun finish(call:RecordingCall,result:ActivityResult){
        val callback=HouseholdPlugin::class.java.getDeclaredMethod("fileSaved",PluginCall::class.java,ActivityResult::class.java).apply{isAccessible=true}
        callback.invoke(plugin,call,result)
        assertTrue("SAF callback did not complete",call.completed.await(10,TimeUnit.SECONDS))
    }
    @Test fun externalContentDestinationReceivesCompleteExport(){
        val target=File(activity.cacheDir,"synthetic-saf-${HouseholdStore.randomId()}.json");files.add(target)
        val authority="synthetic.documents"
        val provider=DocumentsProvider(target);provider.attachInfo(activity,ProviderInfo().apply{this.authority=authority})
        ShadowContentResolver.registerProviderInternal(authority,provider)
        val (call,temporary)=staged()
        finish(call,ActivityResult(Activity.RESULT_OK,Intent().setData(Uri.parse("content://$authority/document/backup"))))
        assertNull(call.error);assertTrue(call.result!!.getBoolean("saved"));assertEquals("合成备份内容，仅用于测试",target.readText());assertFalse(temporary.exists())
    }
    @Test fun cancelledPickerRemovesPrivateStagingWithoutExport(){
        val (call,temporary)=staged();finish(call,ActivityResult(Activity.RESULT_CANCELED,null))
        assertNull(call.error);assertFalse(call.result!!.getBoolean("saved"));assertFalse(temporary.exists())
    }
    @Test fun fileUriCannotOverwriteAppPrivateFiles(){
        val target=File(activity.filesDir,"synthetic-protected-${HouseholdStore.randomId()}.txt").apply{writeText("original synthetic content")};files.add(target)
        val (call,temporary)=staged();finish(call,ActivityResult(Activity.RESULT_OK,Intent().setData(Uri.fromFile(target))))
        assertTrue(call.error?.contains("保存位置")==true);assertNull(call.result);assertEquals("original synthetic content",target.readText());assertFalse(temporary.exists())
    }
    @Test fun ownFileProviderCannotBeUsedAsExportDestination(){
        val (call,temporary)=staged();finish(call,ActivityResult(Activity.RESULT_OK,Intent().setData(Uri.parse("content://${activity.packageName}.fileprovider/my_cache_images/owned"))))
        assertTrue(call.error?.contains("保存位置")==true);assertNull(call.result);assertFalse(temporary.exists())
    }
}
