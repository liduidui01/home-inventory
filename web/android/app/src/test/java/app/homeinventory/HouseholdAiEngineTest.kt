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
import java.util.Collections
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
        val capabilities=call("capabilities").getJSONObject("data")
        assertEquals(10,capabilities.getJSONArray("actions").length());assertTrue(capabilities.getJSONArray("actions").toString().contains("config.select"));assertTrue(capabilities.getJSONArray("features").toString().contains("history_v2"));assertTrue(capabilities.getJSONArray("features").toString().contains("chat_selection"))
        assertEquals(2,capabilities.getInt("version"))
        for(feature in listOf("relay_v3","anthropic_messages","auth_modes","codex_models","history_v3","organizer_full"))assertTrue(capabilities.getJSONArray("features").toString().contains("\"$feature\""))
        error("unauthorized",async("config.save",config()){false}.get())
        error("unauthorized",async("config.select",obj("profile_id" to "main","model" to "gpt-5.5","reasoning" to obj("mode" to "default"))){false}.get())
        error("unauthorized",async("config.get"){throw IllegalStateException("synthetic-engine-key")}.get())
        assertEquals(0,created.get());assertFalse(directory.exists())
    }
    @Test fun configurationAndHistoryHaveTheSharedContract(){
        assertTrue(call("config.save",config()).getBoolean("ok"))
        val saved=call("config.get");assertTrue(saved.getJSONObject("data").getJSONArray("profiles").getJSONObject(0).getBoolean("has_key"));assertFalse(saved.toString().contains("synthetic-engine-key"))
        val document=obj("version" to 2,"conversations" to JSONArray())
        assertEquals(document.toString(),call("history.save",obj("document" to document)).getJSONObject("data").toString())
        assertEquals(document.toString(),call("history.load").getJSONObject("data").toString())
        assertTrue(call("history.clear").getBoolean("ok"));assertEquals(0,http.count.get())
    }
    @Test fun modelsAndGenerationReturnRequestIdsAndRawJson(){
        call("config.save",config());assertTrue(call("models.list",obj("profile_id" to "main")).getBoolean("ok"))
        val cached=call("config.get").getJSONObject("data").getJSONArray("profiles").getJSONObject(0)
        assertEquals("model-content",cached.getJSONArray("model_catalog").getJSONObject(0).getString("id"));assertFalse(cached.isNull("models_fetched_at"))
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
    @Test fun chatSelectionCancelsThePriorRequestWithoutResendingIt(){
        call("config.save",config());val gate=http.block();val pending=async("chat.generate",generate("old_selection"));assertTrue(gate.entered.await(2,TimeUnit.SECONDS))
        val result=call("config.select",obj("profile_id" to "main","model" to "selected-model","reasoning" to obj("mode" to "default")))
        assertTrue(result.getBoolean("ok"));assertEquals("selected-model",result.getJSONObject("data").getJSONArray("profiles").getJSONObject(0).getString("model"))
        error("cancelled",pending.get(3,TimeUnit.SECONDS));assertEquals(1,http.count.get());assertEquals("synthetic-engine-key",store.resolve("main").key)
    }
    @Test fun invalidChatSelectionKeepsConfigButCannotAllowTheOldRequestToSucceed(){
        call("config.save",config());val before=store.readConfig().toString();val gate=http.block();val pending=async("chat.generate",generate("invalid_selection"));assertTrue(gate.entered.await(2,TimeUnit.SECONDS))
        error("invalid_configuration",call("config.select",obj("profile_id" to "main","model" to "selected-model","reasoning" to obj("mode" to "default"),"api_key" to "must-not-save")))
        error("cancelled",pending.get(3,TimeUnit.SECONDS));assertEquals(before,store.readConfig().toString());assertEquals(1,http.count.get())
    }
    @Test fun failedConfigurationSaveCancelsPendingModelsWithoutCachingTheirReply(){
        call("config.save",config());val gate=http.block();val pending=async("models.list",obj("profile_id" to "main"));assertTrue(gate.entered.await(2,TimeUnit.SECONDS))
        error("invalid_configuration",call("config.save",config("keep").put("version",3)));error("cancelled",pending.get(3,TimeUnit.SECONDS))
        val profile=call("config.get").getJSONObject("data").getJSONArray("profiles").getJSONObject(0)
        assertEquals(0,profile.getJSONArray("model_catalog").length());assertTrue(profile.isNull("models_fetched_at"))
    }
    @Test fun cacheCommitAndCancelHaveOneConsistentWinner(){
        val entered=CountDownLatch(1);val release=CountDownLatch(1);val block=AtomicBoolean(false);val real=AiAtomicFiles()
        val files=object:AiFiles by real {
            override fun write(path:File,bytes:ByteArray){
                if(path.name=="ai-config.json"&&block.get()){entered.countDown();check(release.await(5,TimeUnit.SECONDS))}
                real.write(path,bytes)
            }
        }
        store=AiStore(directory,cipher,files);call("config.save",config());block.set(true)
        val models=async("models.list",obj("profile_id" to "main"));assertTrue(entered.await(2,TimeUnit.SECONDS))
        val started=CountDownLatch(1)
        val cancel=CompletableFuture.runAsync{started.countDown();engine.cancelAll()}
        try{assertTrue(started.await(2,TimeUnit.SECONDS));release.countDown();assertTrue(models.get(3,TimeUnit.SECONDS).getBoolean("ok"));cancel.get(3,TimeUnit.SECONDS)}
        finally{release.countDown()}
        assertEquals(1,call("config.get").getJSONObject("data").getJSONArray("profiles").getJSONObject(0).getJSONArray("model_catalog").length())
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
    private fun streamed(id:String,events:MutableList<JSONObject>,allowed:()->Boolean={true},purpose:String="answer",handler:((JSONObject)->Unit)?=null):CompletableFuture<JSONObject>{
        val future=CompletableFuture<JSONObject>();engine.invoke("chat.generate",generate(id).put("purpose",purpose),allowed,event={value->events.add(value);handler?.invoke(value)}){future.complete(it)};return future
    }
    private fun eventList()=Collections.synchronizedList(mutableListOf<JSONObject>())
    private fun eventOrder(events:List<JSONObject>,terminal:String){
        assertEquals("start",events.first().getString("type"));assertEquals(terminal,events.last().getString("type"))
        assertEquals((1..events.size).toList(),events.map{it.getInt("seq")});assertEquals(1,events.count{it.getString("type") in setOf("complete","error","cancelled")})
        assertFalse(events.toString().contains("synthetic-engine-key"))
    }
    @Test fun answerEventsAreOrderedAndFinishBeforeAFinalReceipt(){
        call("config.save",config());val events=eventList()
        http.script={_,text->text?.invoke("橘");text?.invoke("子🍊");obj("text" to "橘子🍊")}
        val result=streamed("ordered",events).get(3,TimeUnit.SECONDS);assertTrue(result.getBoolean("ok"));eventOrder(events,"complete")
        assertEquals("橘子🍊",events.filter{it.getString("type")=="delta"}.joinToString(""){it.getJSONObject("data").getString("text")})
        assertEquals("橘子🍊",events.last().getJSONObject("data").getString("text"));assertTrue(events.last().getJSONObject("data").has("timing"))
        assertFalse(call("chat.cancel",obj("request_id" to "ordered")).getJSONObject("data").getBoolean("cancelled"))
    }
    @Test fun shortPendingDeltaFlushesOnTheTimerWhileNetworkIsStillRunning(){
        call("config.save",config());val release=CountDownLatch(1);val seen=CountDownLatch(1);val events=eventList()
        http.script={_,text->text?.invoke("first");text?.invoke("second");check(release.await(3,TimeUnit.SECONDS));obj("text" to "firstsecond")}
        val pending=streamed("timer",events,handler={if(it.getString("type")=="delta"&&it.getJSONObject("data").getString("text")=="second")seen.countDown()})
        try{assertTrue(seen.await(2,TimeUnit.SECONDS));assertFalse(pending.isDone)}finally{release.countDown()}
        assertTrue(pending.get(3,TimeUnit.SECONDS).getBoolean("ok"));eventOrder(events,"complete")
    }
    @Test fun cancellationCannotBeFollowedByLateTextOrSuccess(){
        call("config.save",config());val entered=CountDownLatch(1);val release=CountDownLatch(1);val events=eventList()
        http.script={_,text->text?.invoke("before");entered.countDown();check(release.await(3,TimeUnit.SECONDS));text?.invoke("late-must-not-display");obj("text" to "success-must-not-display")}
        val pending=streamed("cancel_events",events);assertTrue(entered.await(2,TimeUnit.SECONDS))
        try{assertTrue(call("chat.cancel",obj("request_id" to "cancel_events")).getJSONObject("data").getBoolean("cancelled"))}finally{release.countDown()}
        error("cancelled",pending.get(3,TimeUnit.SECONDS));eventOrder(events,"cancelled");assertFalse(events.toString().contains("late-must"));assertFalse(events.toString().contains("success-must"))
        assertFalse(call("chat.cancel",obj("request_id" to "cancel_events")).getJSONObject("data").getBoolean("cancelled"))
    }
    @Test fun configurationChangeStopsOldStreamEvents(){
        call("config.save",config());val entered=CountDownLatch(1);val release=CountDownLatch(1);val events=eventList()
        http.script={_,text->text?.invoke("before");entered.countDown();check(release.await(3,TimeUnit.SECONDS));text?.invoke("late");obj("text" to "late")}
        val pending=streamed("config_changed",events);assertTrue(entered.await(2,TimeUnit.SECONDS))
        try{assertTrue(call("config.save",config("keep")).getBoolean("ok"))}finally{release.countDown()}
        error("cancelled",pending.get(3,TimeUnit.SECONDS));eventOrder(events,"cancelled");assertFalse(events.toString().contains("late"))
    }
    @Test fun navigationOrRevokedSourceCannotReceiveQueuedStreamContents(){
        call("config.save",config());val allowed=AtomicBoolean(true);val entered=CountDownLatch(1);val release=CountDownLatch(1);val events=eventList()
        http.script={_,text->text?.invoke("before");entered.countDown();check(release.await(3,TimeUnit.SECONDS));text?.invoke("private-late-content");obj("text" to "private-late-content")}
        val pending=streamed("source_revoked",events,{allowed.get()});assertTrue(entered.await(2,TimeUnit.SECONDS));val accepted=events.size
        allowed.set(false);release.countDown();assertFalse(pending.get(3,TimeUnit.SECONDS).getBoolean("ok"));assertEquals(accepted,events.size);assertFalse(events.toString().contains("private-late"))
    }
    @Test fun consumerExceptionsAndIntentJsonNeverBecomePartialWritesOrDeltas(){
        call("config.save",config());val events=eventList()
        http.script={_,text->text?.invoke("private-intent-json");obj("response" to obj("synthetic" to true))}
        assertTrue(streamed("intent_events",events,purpose="intent",handler={throw IllegalStateException("synthetic-engine-key")}).get(3,TimeUnit.SECONDS).getBoolean("ok"))
        eventOrder(events,"complete");assertEquals(0,events.count{it.getString("type")=="delta"});assertEquals("",events.last().getJSONObject("data").getString("text"))
    }
    @Test fun partialAnswerThenErrorHasOneSafeTerminalAndRetainsSeenText(){
        call("config.save",config());val events=eventList()
        http.script={_,text->text?.invoke("first");text?.invoke("second");throw AiFault("invalid_response")}
        error("invalid_response",streamed("failed_stream",events).get(3,TimeUnit.SECONDS));eventOrder(events,"error")
        assertEquals("firstsecond",events.filter{it.getString("type")=="delta"}.joinToString(""){it.getJSONObject("data").getString("text")})
    }
    private class Gate(val entered:CountDownLatch=CountDownLatch(1),val release:CountDownLatch=CountDownLatch(1))
    private class FakeHttp:AiHttp(){
        val count=AtomicInteger();@Volatile var closed=false;@Volatile private var next:Gate?=null
        @Volatile var script:((AiCancellation,((String)->Unit)?)->JSONObject)?=null
        fun block()=Gate().also{next=it}
        private fun response(cancel:AiCancellation):JSONObject {
            count.incrementAndGet();val gate=next;next=null
            if(gate!=null){gate.entered.countDown();while(!gate.release.await(5,TimeUnit.MILLISECONDS))cancel.check()};cancel.check()
            return AiData.json("response" to AiData.json("data" to "model-content"))
        }
        override fun models(endpoint:AiEndpoint,cancel:AiCancellation)=response(cancel).put("response",AiData.json("data" to JSONArray().put(AiData.json("id" to "model-content"))))
        override fun generate(endpoint:AiEndpoint,requestId:String,request:JSONObject,cancel:AiCancellation,purpose:String,onText:((String)->Unit)?):JSONObject {
            val result=script?.invoke(cancel,onText)?:response(cancel)
            return result.put("request_id",requestId).put("timing",AiData.json("total_ms" to 4,"headers_ms" to 1,"first_body_ms" to 2,"first_text_ms" to if(purpose=="answer")3 else null,"request_bytes" to 10,"response_bytes" to 20))
        }
        override fun close(){closed=true}
    }
}
