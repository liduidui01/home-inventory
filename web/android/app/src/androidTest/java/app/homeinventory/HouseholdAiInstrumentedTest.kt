package app.homeinventory

import android.annotation.SuppressLint
import android.content.Context
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayInputStream
import java.io.File
import java.security.KeyStore
import java.util.Collections
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/** Synthetic names only. Never opens MainActivity, the household DB, or the production AI alias. */
@RunWith(AndroidJUnit4::class)
class HouseholdAiInstrumentedTest {
    private val context:Context get()=ApplicationProvider.getApplicationContext()
    private fun identifier()=UUID.randomUUID().toString().replace("-","")
    private fun config()=AiData.json("version" to 1,"active_profile_id" to "synthetic",
        "profiles" to JSONArray().put(AiData.json("id" to "synthetic","name" to "合成连接","provider" to "custom",
            "protocol" to "responses","base_url" to "https://example.invalid/v1","model" to "gpt-5.5",
            "compatibility_mode" to false,"key_action" to "replace","api_key" to SECRET)))
    private fun history()=AiData.json("version" to 1,"conversations" to JSONArray().put(
        AiData.json("id" to "synthetic_chat","mode" to "daily","messages" to JSONArray().put(
            AiData.json("id" to "user_1","role" to "user","content" to CHAT)))))
    private fun storageFailure(action:()->Unit){
        try{action();fail("corrupt local state must be rejected")}
        catch(error:AiFault){assertEquals("storage_error",error.code)}
    }
    private fun cipherFailure(action:()->Unit){
        var rejected=false
        try{action()}catch(_:Exception){rejected=true}
        assertTrue("AES-GCM must authenticate the ciphertext and purpose",rejected)
    }
    private fun removeOwned(directory:File,alias:String){
        directory.deleteRecursively()
        KeyStore.getInstance("AndroidKeyStore").apply{load(null);if(containsAlias(alias))deleteEntry(alias)}
    }

    @Test fun actualKeystoreProtectsConfigAndHistoryAcrossStoreRecreation(){
        val alias="app.homeinventory.ai-instrumented."+identifier()
        val directory=File(context.cacheDir,"ai-instrumented-"+identifier())
        try{
            val first=AiStore(directory,AiKeystoreCipher(alias))
            assertFalse(directory.exists())
            val saved=first.saveConfig(config())
            assertTrue(saved.getJSONArray("profiles").getJSONObject(0).getBoolean("has_key"))
            assertFalse(saved.toString().contains(SECRET))
            assertFalse(saved.toString().contains("secret_ref"))
            val document=history();first.saveHistory(AiData.json("document" to document))
            val configuration=File(directory,"ai-config.json").readText()
            assertFalse(configuration.contains(SECRET))
            val keyFiles=directory.listFiles()!!.filter{it.name.startsWith("key-")&&it.name.endsWith(".bin")}
            assertEquals(1,keyFiles.size)
            assertFalse(String(keyFiles.single().readBytes(),Charsets.UTF_8).contains(SECRET))
            assertFalse(String(File(directory,"history.bin").readBytes(),Charsets.UTF_8).contains(CHAT))
            val actualKey=KeyStore.getInstance("AndroidKeyStore").apply{load(null)}.getKey(alias,null)
            assertNotNull(actualKey)
            assertNull("AndroidKeyStore key bytes must not be exportable",actualKey.encoded)
            val reopened=AiStore(directory,AiKeystoreCipher(alias))
            assertEquals(SECRET,reopened.resolve("synthetic").key)
            assertEquals(JSONObject(document.toString()).put("version",2).toString(),reopened.loadHistory().toString())
            assertEquals(0,reopened.clearHistory().getJSONArray("conversations").length())
            assertFalse(File(directory,"history.bin").exists())
            assertEquals(SECRET,reopened.resolve("synthetic").key)
        }finally{removeOwned(directory,alias)}
    }

    @Test fun actualKeystoreAuthenticatesPurposeAndCorruptionDoesNotResetFiles(){
        val alias="app.homeinventory.ai-instrumented."+identifier()
        val directory=File(context.cacheDir,"ai-instrumented-"+identifier())
        try{
            val cipher=AiKeystoreCipher(alias)
            val bytes=SECRET.toByteArray(Charsets.UTF_8)
            val encrypted=cipher.protect(bytes,"key:synthetic")
            assertArrayEquals(bytes,cipher.unprotect(encrypted,"key:synthetic"))
            cipherFailure{cipher.unprotect(encrypted,"history")}
            val tampered=encrypted.copyOf().also{it[it.lastIndex]=(it.last().toInt() xor 1).toByte()}
            cipherFailure{cipher.unprotect(tampered,"key:synthetic")}
            val store=AiStore(directory,cipher)
            store.saveConfig(config());store.saveHistory(AiData.json("document" to history()))
            val configuration=File(directory,"ai-config.json").readBytes()
            val keyFile=directory.listFiles()!!.single{it.name.startsWith("key-")&&it.name.endsWith(".bin")}
            val keyBytes=keyFile.readBytes().also{it[it.lastIndex]=(it.last().toInt() xor 1).toByte()}
            keyFile.writeBytes(keyBytes)
            storageFailure{AiStore(directory,AiKeystoreCipher(alias)).resolve("synthetic")}
            assertArrayEquals(keyBytes,keyFile.readBytes())
            assertArrayEquals(configuration,File(directory,"ai-config.json").readBytes())
            assertTrue(store.readConfig().getJSONArray("profiles").getJSONObject(0).getBoolean("has_key"))
            val historyFile=File(directory,"history.bin")
            val historyBytes=historyFile.readBytes().also{it[it.lastIndex]=(it.last().toInt() xor 1).toByte()}
            historyFile.writeBytes(historyBytes)
            storageFailure{store.loadHistory()}
            assertArrayEquals(historyBytes,historyFile.readBytes())
            assertArrayEquals(configuration,File(directory,"ai-config.json").readBytes())
        }finally{removeOwned(directory,alias)}
    }

    private data class Observation(val label:String,val origin:String,val main:Boolean,val accepted:Boolean)

    @SuppressLint("SetJavaScriptEnabled")
    @Test fun realWebMessageMetadataRejectsSameAndCrossOriginSubframes(){
        assumeTrue("This WebView lacks the source-aware listener; AI must remain unavailable on it",
            WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER))
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val arrived=CountDownLatch(3);val mainReply=CountDownLatch(1)
        val problem=AtomicReference<Throwable?>()
        val observations=Collections.synchronizedList(mutableListOf<Observation>())
        val engine=AiEngine({throw AssertionError("capabilities must not create or read AI storage")},
            {throw AssertionError("capabilities must not initialize the network")})
        var web:WebView?=null
        try{
            instrumentation.runOnMainSync{
                web=WebView(context).apply{
                    settings.javaScriptEnabled=true
                    webViewClient=object:WebViewClient(){
                        override fun shouldInterceptRequest(view:WebView,request:WebResourceRequest):WebResourceResponse {
                            val label=if(request.url.host=="localhost")"same" else "cross"
                            val html="""<!doctype html><meta charset="utf-8"><script>
                                aiTestBridge.postMessage(JSON.stringify({who:'$label'}));
                                </script>"""
                            return WebResourceResponse("text/html","utf-8",ByteArrayInputStream(html.toByteArray(Charsets.UTF_8)))
                        }
                    }
                }
                // Production admits only localhost. The test also injects the
                // isolated cross origin so AiOrigin, independently of injection
                // filtering, must reject the actual calling frame metadata.
                WebViewCompat.addWebMessageListener(web!!,"aiTestBridge",setOf("https://localhost","https://cross.invalid")){view,message,origin,isMainFrame,reply->
                    try{
                        val incoming=JSONObject(message.data?:"");val label=incoming.getString("who")
                        if(label=="ack"){
                            assertTrue(isMainFrame);assertEquals(10,incoming.getInt("actions"));mainReply.countDown()
                        }else{
                            val accepted=AiOrigin.allowed(origin.toString(),isMainFrame,view.url)
                            observations.add(Observation(label,origin.toString(),isMainFrame,accepted));arrived.countDown()
                            if(accepted)engine.invoke("capabilities",JSONObject(),{true}){response->
                                assertTrue(response.getBoolean("ok"));reply.postMessage(response.toString())
                            }
                        }
                    }catch(error:Throwable){
                        problem.compareAndSet(null,error)
                        while(arrived.count>0)arrived.countDown()
                        mainReply.countDown()
                    }
                }
                val html="""<!doctype html><meta charset="utf-8"><script>
                    aiTestBridge.onmessage=function(event){var reply=JSON.parse(event.data);
                      aiTestBridge.postMessage(JSON.stringify({who:'ack',actions:reply.data.actions.length}));};
                    aiTestBridge.postMessage(JSON.stringify({who:'main'}));
                    </script><iframe src="https://localhost/same.html"></iframe>
                    <iframe src="https://cross.invalid/cross.html"></iframe>"""
                web!!.loadDataWithBaseURL("https://localhost/index.html",html,"text/html","utf-8",null)
            }
            assertTrue("main/same-origin/cross-origin WebView messages did not arrive",arrived.await(60,TimeUnit.SECONDS))
            assertTrue("main frame did not receive the native capabilities response",mainReply.await(30,TimeUnit.SECONDS))
            problem.get()?.let{throw it}
            val result=synchronized(observations){observations.toList()}
            assertEquals(3,result.size)
            assertEquals(setOf("main","same","cross"),result.map{it.label}.toSet())
            val main=result.single{it.label=="main"}
            assertTrue(main.main);assertTrue(main.accepted);assertEquals("https://localhost",main.origin.trimEnd('/'))
            result.filter{it.label!="main"}.forEach{assertFalse(it.main);assertFalse(it.accepted)}
            assertEquals("https://localhost",result.single{it.label=="same"}.origin.trimEnd('/'))
            assertEquals("https://cross.invalid",result.single{it.label=="cross"}.origin.trimEnd('/'))
        }finally{
            engine.close()
            instrumentation.runOnMainSync{web?.let{WebViewCompat.removeWebMessageListener(it,"aiTestBridge");it.stopLoading();it.destroy()}}
        }
    }

    companion object {
        private const val SECRET="synthetic-instrumented-ai-key-only"
        private const val CHAT="合成仪器聊天\n只测试本机加密。"
    }
}
