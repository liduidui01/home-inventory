package app.homeinventory

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import com.getcapacitor.JSObject
import com.getcapacitor.PluginCall
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.util.UUID
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.spec.GCMParameterSpec

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
class HouseholdAiEngineTest {
    private lateinit var directory:File
    private lateinit var store:AiStore
    private lateinit var cipher:AiCipher
    private lateinit var http:FakeHttp
    private lateinit var engine:AiEngine
    private fun obj(vararg p:Pair<String,Any?>)=AiData.json(*p)
    private fun config(action:String="replace")=obj("version" to 1,"active_profile_id" to "main","profiles" to JSONArray().put(obj("id" to "main","name" to "合成连接","provider" to "custom","protocol" to "responses","base_url" to "https://example.invalid/v1","model" to "gpt-5.5","compatibility_mode" to false,"key_action" to action).apply{if(action=="replace")put("api_key","synthetic-engine-key")}))
    private fun generate(id:String)=obj("profile_id" to "main","request_id" to id,"request" to obj())
    private fun async(action:String,body:JSONObject=obj(),allowed:()->Boolean={true}):CompletableFuture<JSONObject> {
        val future=CompletableFuture<JSONObject>();engine.invoke(action,body,allowed){future.complete(it)};return future
    }
    private fun call(action:String,body:JSONObject=obj())=async(action,body).get(3,TimeUnit.SECONDS)
    private fun error(code:String,result:JSONObject){assertFalse(result.getBoolean("ok"));assertEquals(code,result.getJSONObject("error").getString("code"));assertFalse(result.toString().contains("synthetic-engine-key"))}
    @Before fun create(){
        directory=File(ApplicationProvider.getApplicationContext<Context>().noBackupFilesDir,"ai-engine-test-${UUID.randomUUID()}")
        val key=KeyGenerator.getInstance("AES").apply{init(256)}.generateKey()
        cipher=object:AiCipher {
            override fun protect(plain:ByteArray,purpose:String):ByteArray=Cipher.getInstance("AES/GCM/NoPadding").run{init(Cipher.ENCRYPT_MODE,key);updateAAD(purpose.toByteArray());iv+doFinal(plain)}
            override fun unprotect(encrypted:ByteArray,purpose:String):ByteArray=Cipher.getInstance("AES/GCM/NoPadding").run{init(Cipher.DECRYPT_MODE,key,GCMParameterSpec(128,encrypted.copyOfRange(0,12)));updateAAD(purpose.toByteArray());doFinal(encrypted.copyOfRange(12,encrypted.size))}
        }
        store=AiStore(directory,cipher);http=FakeHttp();engine=AiEngine({store},{http})
    }
    @After fun close(){engine.close();directory.deleteRecursively()}
    @Test fun capabilitiesAndRejectedSourcesDoNotInitializeStorageOrHttp(){
        val created=AtomicInteger();engine.close();engine=AiEngine({created.incrementAndGet();store},{created.incrementAndGet();http})
        assertEquals(9,call("capabilities").getJSONObject("data").getJSONArray("actions").length())
        error("unauthorized",async("config.save",config()){false}.get())
        error("unauthorized",async("config.get"){throw IllegalStateException("synthetic-engine-key")}.get())
        assertEquals(0,created.get());assertFalse(directory.exists())
    }
    @Test fun configurationAndHistoryHaveTheSharedContract(){
        assertTrue(call("config.save",config()).getBoolean("ok"))
        val saved=call("config.get");assertTrue(saved.getJSONObject("data").getJSONArray("profiles").getJSONObject(0).getBoolean("has_key"));assertFalse(saved.toString().contains("synthetic-engine-key"))
        val document=obj("version" to 1,"conversations" to JSONArray())
        assertEquals(document.toString(),call("history.save",obj("document" to document)).getJSONObject("data").toString())
        assertEquals(document.toString(),call("history.load").getJSONObject("data").toString())
        assertTrue(call("history.clear").getBoolean("ok"));assertEquals(0,http.count.get())
    }
    @Test fun modelsAndGenerationReturnRequestIdsAndRawJson(){
        call("config.save",config());assertTrue(call("models.list",obj("profile_id" to "main")).getBoolean("ok"))
        assertEquals("one",call("chat.generate",generate("one")).getJSONObject("data").getString("request_id"))
        assertEquals(2,http.count.get())
    }
    @Test fun localOperationsAndCancellationDoNotWaitForLongNetwork(){
        call("config.save",config());val gate=http.block();val pending=async("chat.generate",generate("slow"));assertTrue(gate.entered.await(2,TimeUnit.SECONDS))
        assertTrue(call("config.get").getBoolean("ok"));assertTrue(call("history.load").getBoolean("ok"))
        error("busy",call("models.list",obj("profile_id" to "main")));error("busy",call("chat.generate",generate("other")))
        assertFalse(call("chat.cancel",obj("request_id" to "missing")).getJSONObject("data").getBoolean("cancelled"))
        assertTrue(call("chat.cancel",obj("request_id" to "slow")).getJSONObject("data").getBoolean("cancelled"))
        error("cancelled",pending.get(3,TimeUnit.SECONDS));assertEquals(1,http.count.get())
    }
    @Test fun configurationSaveCancelsThePriorRequest(){
        call("config.save",config());val gate=http.block();val pending=async("chat.generate",generate("old"));assertTrue(gate.entered.await(2,TimeUnit.SECONDS))
        assertTrue(call("config.save",config("keep")).getBoolean("ok"));error("cancelled",pending.get(3,TimeUnit.SECONDS))
        assertTrue(call("models.list",obj("profile_id" to "main")).getBoolean("ok"))
    }
    @Test fun revokedSourceNeverReceivesModelContent(){
        call("config.save",config());val allowed=AtomicBoolean(true);val gate=http.block()
        val pending=async("chat.generate",generate("revoked")){allowed.get()};assertTrue(gate.entered.await(2,TimeUnit.SECONDS))
        allowed.set(false);gate.release.countDown();val result=pending.get(3,TimeUnit.SECONDS)
        error("unauthorized",result);assertFalse(result.toString().contains("model-content"))
    }
    @Test fun rejectedQueuedWorkDoesNotKeepTheNetworkSlot(){
        call("config.save",config());val checks=AtomicInteger()
        val result=async("models.list",obj("profile_id" to "main")){checks.incrementAndGet()<=2}.get(3,TimeUnit.SECONDS)
        error("unauthorized",result);assertTrue(call("models.list",obj("profile_id" to "main")).getBoolean("ok"))
    }
    @Test fun cancelAllStopsBackgroundWorkAndAllowsAResumedRequest(){
        call("config.save",config());val gate=http.block();val pending=async("chat.generate",generate("paused"));assertTrue(gate.entered.await(2,TimeUnit.SECONDS))
        engine.cancelAll();error("cancelled",pending.get(3,TimeUnit.SECONDS))
        assertTrue(call("models.list",obj("profile_id" to "main")).getBoolean("ok"))
    }
    @Test fun closeCancelsAndRejectsLaterCalls(){
        call("config.save",config());val gate=http.block();val pending=async("chat.generate",generate("destroyed"));assertTrue(gate.entered.await(2,TimeUnit.SECONDS))
        engine.close();assertFalse(pending.get(3,TimeUnit.SECONDS).getBoolean("ok"));assertTrue(http.closed)
        error("unavailable",call("capabilities"));error("unavailable",call("config.get"))
    }
    @Test fun slowConfigurationDiskWriteCannotBlockCancellationOrLifecycle(){
        val entered=CountDownLatch(1);val release=CountDownLatch(1);val real=AiAtomicFiles()
        val files=object:AiFiles by real {
            override fun write(path:File,bytes:ByteArray){
                if(path.name=="ai-config.json"){entered.countDown();check(release.await(5,TimeUnit.SECONDS))}
                real.write(path,bytes)
            }
        }
        store=AiStore(directory,cipher,files)
        val pending=async("config.save",config())
        try{
            assertTrue(entered.await(2,TimeUnit.SECONDS))
            val start=System.nanoTime();engine.cancelAll()
            assertFalse(call("chat.cancel",obj("request_id" to "none")).getJSONObject("data").getBoolean("cancelled"))
            error("busy",call("models.list",obj("profile_id" to "main")))
            assertTrue(call("capabilities").getBoolean("ok"));engine.close()
            assertTrue("UI cancellation waited on disk I/O",TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-start)<1000)
        }finally{release.countDown()}
        error("unavailable",pending.get(3,TimeUnit.SECONDS))
    }
    @Test fun cancellationAndCompletionHaveOneConsistentWinner(){
        call("config.save",config())
        repeat(12){index->
            val gate=http.block();val id="race_$index";val pending=async("chat.generate",generate(id));assertTrue(gate.entered.await(2,TimeUnit.SECONDS))
            val cancellation=if(index%2==0){val value=call("chat.cancel",obj("request_id" to id));gate.release.countDown();value}else{gate.release.countDown();call("chat.cancel",obj("request_id" to id))}
            val result=pending.get(3,TimeUnit.SECONDS)
            if(cancellation.getJSONObject("data").getBoolean("cancelled"))error("cancelled",result)else assertTrue(result.getBoolean("ok"))
        }
    }
    @Test fun failureDetailsAndLegacyCapacitorRouteCannotLeakSecrets(){
        error("unsupported",call("unknown"));error("invalid_configuration",call("models.list",obj("profile_id" to "bad id")))
        var returned:JSObject?=null
        val call=object:PluginCall(null,"HouseholdAi","test","invoke",JSObject().put("action","config.save").put("api_key","synthetic-engine-key")){
            override fun resolve(data:JSObject?){returned=data}
        }
        HouseholdAiPlugin().invoke(call);error("unavailable",JSONObject(returned!!.getString("content")!!))
    }
    @Test fun onlyTheExactLocalMainFrameIsAuthorized(){
        assertTrue(AiOrigin.allowed("https://localhost",true,"https://localhost/settings"))
        assertTrue(AiOrigin.allowed("https://localhost:443",true,"https://localhost/items"))
        for(url in listOf(null,"http://localhost","https://localhost:444","https://localhost.evil","https://user@localhost","https://example.invalid")){
            assertFalse(AiOrigin.allowed(url,true,"https://localhost"));assertFalse(AiOrigin.allowed("https://localhost",true,url))
        }
        assertFalse(AiOrigin.allowed("https://localhost",false,"https://localhost"))
    }
    private class Gate(val entered:CountDownLatch=CountDownLatch(1),val release:CountDownLatch=CountDownLatch(1))
    private class FakeHttp:AiHttp(){
        val count=AtomicInteger();@Volatile var closed=false;@Volatile private var next:Gate?=null
        fun block()=Gate().also{next=it}
        private fun response(cancel:AiCancellation):JSONObject {
            count.incrementAndGet();val gate=next;next=null
            if(gate!=null){gate.entered.countDown();while(!gate.release.await(5,TimeUnit.MILLISECONDS))cancel.check()};cancel.check()
            return AiData.json("response" to AiData.json("data" to "model-content"))
        }
        override fun models(endpoint:AiEndpoint,cancel:AiCancellation)=response(cancel)
        override fun generate(endpoint:AiEndpoint,requestId:String,request:JSONObject,cancel:AiCancellation)=response(cancel).put("request_id",requestId)
        override fun close(){closed=true}
    }
}
