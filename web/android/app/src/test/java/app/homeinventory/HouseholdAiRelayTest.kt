package app.homeinventory

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/** Shared synthetic contract fixtures; no model service, user files or device keys. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
class HouseholdAiRelayTest {
    private fun obj(vararg values:Pair<String,Any?>)=AiData.json(*values)
    private fun fixture()=javaClass.getResourceAsStream("/v181-relay.json")!!.bufferedReader().use{AiData.decode(it.readText())}
    private fun endpoint(auth:String="bearer",mode:String="standard")=AiEndpoint("relay","https://example.invalid/api/v1","claude-exact","anthropic_messages","synthetic-relay-key",false,authType=auth,modelCatalogMode=mode)
    private fun request(endpoint:AiEndpoint=endpoint(),stream:Boolean=false)=obj("path" to "/messages","body" to obj("model" to endpoint.model,"system" to "只返回所需文本。",
        "messages" to JSONArray().put(obj("role" to "user","content" to "合成问题")).put(obj("role" to "assistant","content" to "请补充位置。")),"max_tokens" to 4096,"stream" to stream))
    private fun client(wire:String,type:String="application/json",status:Int=200,inspect:(Request)->Unit={}):AiHttp=AiHttp(OkHttpClient.Builder().addInterceptor{
        val sent=it.request();inspect(sent)
        Response.Builder().request(sent).protocol(Protocol.HTTP_1_1).code(status).message("synthetic").header("Content-Type",type).body(wire.toResponseBody(type.toMediaType())).build()
    }.build())
    private fun fault(code:String,work:()->Any?){try{work();fail("Expected $code")}catch(error:AiFault){assertEquals(code,error.code);assertEquals(code,error.message);assertNull(error.cause)}}
    private fun parse(sent:Request)=Buffer().also{sent.body!!.writeTo(it)}.readUtf8().let{AiData.decode(it)}
    private val directories=mutableListOf<File>()
    private fun store():Pair<AiStore,File>{
        val context=ApplicationProvider.getApplicationContext<Context>()
        val directory=File(context.noBackupFilesDir,"relay-test-${UUID.randomUUID()}");directories.add(directory)
        return AiStore(directory,TestCipher()) to File(directory,"ai-config.json")
    }
    @After fun clean(){directories.forEach{it.deleteRecursively()}}
    private fun profile(auth:String="bearer",mode:String="standard",protocol:String="anthropic_messages",action:String="replace")=obj("id" to "relay","name" to "合成中转",
        "provider" to "custom","protocol" to protocol,"base_url" to "https://example.invalid/api/v1","model" to "claude-exact","compatibility_mode" to false,
        "auth_type" to auth,"model_catalog_mode" to mode,"key_action" to action).apply{if(action=="replace")put("api_key","synthetic-relay-key")}
    private fun config(profile:JSONObject,version:Int=3)=obj("version" to version,"active_profile_id" to "relay","profiles" to JSONArray().put(profile))

    @Test fun sharedCatalogsNormalizeBeforeReturningAndCaching(){
        val cases=fixture().getJSONArray("catalogs")
        for(index in 0 until cases.length()){
            val case=cases.getJSONObject(index);val mode=case.getString("name");val endpoint=endpoint(mode=mode)
            val (store,_)=store();store.saveConfig(config(profile(mode=mode)));val resolved=store.resolve("relay")
            client(case.getJSONObject("wire").toString()){sent->
                assertEquals("GET",sent.method);assertNull(sent.body);assertEquals("/api/v1/models",sent.url.encodedPath)
                assertEquals(if(mode=="codex")"client_version=0.158.0"else null,sent.url.encodedQuery)
                assertEquals("Bearer synthetic-relay-key",sent.header("Authorization"));assertNull(sent.header("x-api-key"));assertEquals("2023-06-01",sent.header("anthropic-version"))
            }.use{http->
                val actual=http.models(endpoint,AiCancellation()).getJSONObject("response")
                assertEquals(case.getJSONArray("expected").toString(),actual.getJSONArray("data").toString());assertEquals(1,actual.length())
                val cached=store.cacheModels(resolved,actual).getJSONArray("profiles").getJSONObject(0)
                assertEquals(case.getJSONArray("expected").toString(),cached.getJSONArray("model_catalog").toString());assertFalse(cached.isNull("models_fetched_at"))
            }
        }
    }
    @Test fun catalogCapsRejectInvalidIdsAndDeduplicatesExactCaseOnly(){
        val cases=listOf(obj(),obj("models" to "bad"),obj("data" to JSONArray().put(obj("id" to " bad"))),
            obj("models" to JSONArray().put(obj("slug" to "bad\nmodel"))),obj("data" to JSONArray(List(10001){obj("id" to "same")})))
        cases.forEach{wire->fault("invalid_response"){AiData.modelResponse(wire)}}
        val wire=obj("data" to JSONArray().put(obj("id" to "Exact","name" to "first","private" to "never-return"))
            .put(obj("id" to "exact","display_name" to "lower")).put(obj("id" to "Exact","name" to "second")))
        val actual=AiData.modelResponse(wire);assertEquals(2,actual.getJSONArray("data").length());assertEquals("first",actual.getJSONArray("data").getJSONObject(0).getString("name"));assertFalse(actual.toString().contains("private"))
        assertEquals(1,AiData.modelResponse(obj("data" to JSONArray(List(10000){obj("id" to "same")}))).getJSONArray("data").length())
    }
    @Test fun sharedMessagesUseExclusiveSavedAuthAndSanitizeIntentAndAnswer(){
        val wire=fixture().getJSONObject("messages").getJSONObject("complete")
        val expected=wire.getJSONArray("content").getJSONObject(1).getString("text")
        for(auth in listOf("bearer","x_api_key"))for(purpose in listOf("intent","answer")){
            val endpoint=endpoint(auth);val input=request(endpoint);val before=input.toString();val parts=mutableListOf<String>()
            client(wire.toString()){sent->
                assertEquals("https://example.invalid/api/v1/messages",sent.url.toString());assertEquals("POST",sent.method)
                assertEquals(if(auth=="bearer")"Bearer synthetic-relay-key"else null,sent.header("Authorization"))
                assertEquals(if(auth=="x_api_key")"synthetic-relay-key"else null,sent.header("x-api-key"));assertEquals("2023-06-01",sent.header("anthropic-version"))
                val body=parse(sent);assertEquals(5,body.length());assertEquals(4096,body.getInt("max_tokens"));assertEquals("合成问题",body.getJSONArray("messages").getJSONObject(0).getString("content"));assertFalse(body.getBoolean("stream"))
            }.use{http->
                val actual=http.generate(endpoint,"messages_$purpose",input,AiCancellation(),purpose){parts.add(it)}
                assertEquals(expected,AiAnswers.text("anthropic_messages",actual.getJSONObject("response")));assertFalse(actual.toString().contains("private-thinking"))
                assertEquals(if(purpose=="answer")listOf(expected)else emptyList<String>(),parts)
                assertEquals(purpose=="answer",actual.has("text"));assertEquals(before,input.toString())
            }
        }
    }
    @Test fun truncatedToolsRefusalsAndUnknownMessagesNeverComplete(){
        val messages=fixture().getJSONObject("messages");val good=messages.getJSONObject("complete")
        val bad=listOf(messages.getJSONObject("truncated"),messages.getJSONObject("tool"),JSONObject(good.toString()).put("role","user"),JSONObject(good.toString()).put("type","other"),
            JSONObject(good.toString()).put("stop_reason","refusal"),JSONObject(good.toString()).put("refusal","denied"),JSONObject(good.toString()).put("content",JSONArray().put(obj("type" to "refusal","text" to "denied"))),
            JSONObject(good.toString()).put("content",JSONArray().put(obj("type" to "text","text" to "invalid-surrogate-marker"))))
        for(wire in bad)for(purpose in listOf("intent","answer"))client(wire.toString().replace("invalid-surrogate-marker","\\ud83d")).use{http->fault("invalid_response"){http.generate(endpoint(),"invalid_message",request(),AiCancellation(),purpose)}}
    }
    @Test fun messagesRejectExtraParametersRolesWrongTokensAndStreamingIntentBeforeSending(){
        val sends=AtomicInteger();val bad=mutableListOf<JSONObject>()
        for((key,value) in listOf("max_tokens" to 4095,"max_tokens" to "4096","system" to JSONArray(),"tools" to JSONArray(),"response_format" to obj("type" to "json_object"),"reasoning" to obj("effort" to "high"),"thinking" to obj("type" to "disabled"),"enable_thinking" to false)){
            bad.add(request().apply{getJSONObject("body").put(key,value)})
        }
        for(role in listOf("system","tool"))bad.add(request().apply{getJSONObject("body").getJSONArray("messages").getJSONObject(0).put("role",role)})
        bad.add(request().apply{getJSONObject("body").getJSONArray("messages").getJSONObject(0).put("content",JSONArray())})
        bad.add(request().apply{getJSONObject("body").put("messages",JSONArray())})
        bad.add(request().put("path","/v1/messages"));bad.add(request(stream=true))
        client("{}"){sends.incrementAndGet()}.use{http->
            bad.forEach{fault("invalid_configuration"){http.generate(endpoint(),"bad_request",it,AiCancellation())}}
            fault("invalid_configuration"){http.models(endpoint().copy(protocol="responses",authType="x_api_key"),AiCancellation())}
            fault("invalid_configuration"){http.models(endpoint().copy(baseUrl="https://example.invalid/v1/messages"),AiCancellation())}
            fault("invalid_configuration"){http.models(endpoint().copy(modelCatalogMode="unknown"),AiCancellation())}
        };assertEquals(0,sends.get())
    }

    private fun event(type:String,vararg values:Pair<String,Any?>)="event: $type\ndata: ${obj("type" to type,*values)}\n\n"
    private fun stream():String=event("message_start","message" to obj("type" to "message","role" to "assistant","content" to JSONArray(),"stop_reason" to null))+
        event("content_block_start","index" to 0,"content_block" to obj("type" to "thinking","thinking" to ""))+
        event("content_block_delta","index" to 0,"delta" to obj("type" to "thinking_delta","thinking" to "private-thinking"))+
        event("content_block_delta","index" to 0,"delta" to obj("type" to "signature_delta","signature" to "private-signature"))+
        event("content_block_stop","index" to 0)+event("content_block_start","index" to 1,"content_block" to obj("type" to "redacted_thinking","data" to "private-redacted"))+
        event("content_block_stop","index" to 1)+event("content_block_start","index" to 2,"content_block" to obj("type" to "text","text" to ""))+
        event("content_block_delta","index" to 2,"delta" to obj("type" to "text_delta","text" to "合成🍊"))+
        event("ping")+event("content_block_stop","index" to 2)+event("message_delta","delta" to obj("stop_reason" to "end_turn","stop_sequence" to null))+event("message_stop")
    @Test fun messagesStreamRequiresOrderedLifecycleAndNeverForwardsThinking(){
        val parts=mutableListOf<String>();val wire=stream()
        client(wire,"text/event-stream").use{http->val actual=http.generate(endpoint("x_api_key"),"streaming",request(stream=true),AiCancellation(),"answer"){parts.add(it)}
            assertEquals("合成🍊",actual.getString("text"));assertEquals(listOf("合成🍊"),parts);assertFalse(actual.toString().contains("private"))}
        val bad=listOf(wire.removeSuffix(event("message_stop")),wire.replace("\"end_turn\"","\"max_tokens\""),wire.replace("\"end_turn\"","\"tool_use\""),
            wire.replace("\"type\":\"text\"","\"type\":\"tool_use\""),wire.replace("\"type\":\"text_delta\"","\"type\":\"input_json_delta\""),
            wire.replace("event: message_start","event: message_delta"),wire.substringAfter("\n\n"),wire.replace(event("content_block_stop","index" to 2),""),
            wire.replace("\"text\":\"合成🍊\"","\"text\":\"\\ud83d\""),wire.replace("\"stop_reason\":\"end_turn\"","\"stop_reason\":\"refusal\""))
        for(value in bad)client(value,"text/event-stream").use{http->fault("invalid_response"){http.generate(endpoint(),"bad_stream",request(stream=true),AiCancellation(),"answer")}}
    }
    @Test fun messagesStreamCancellationInterruptsTheSameBoundedTransport(){
        val entered=CountDownLatch(1);val release=CountDownLatch(1)
        HouseholdAiHttpTest.TlsServer{socket,_->
            val partial=stream().substringBefore(event("content_block_stop","index" to 2))
            socket.outputStream.apply{write("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n".toByteArray());write(partial.toByteArray());flush()}
            entered.countDown();release.await(4,TimeUnit.SECONDS)
        }.use{server->
            val worker=Executors.newSingleThreadExecutor();val cancel=AiCancellation()
            try{AiHttp(server.trustedClient(),generationTimeoutMs=5000).use{http->
                val endpoint=endpoint().copy(baseUrl=server.base)
                val pending=worker.submit<String>{try{http.generate(endpoint,"cancel_messages",request(endpoint,true),cancel,"answer");"success"}catch(error:AiFault){error.code}}
                assertTrue(entered.await(2,TimeUnit.SECONDS));cancel.cancel();assertEquals("cancelled",pending.get(2,TimeUnit.SECONDS))
            }}finally{release.countDown();worker.shutdownNow()}
        }
    }
    @Test fun contradictoryCompletionMetadataCannotOverrideMessagesStopReason(){
        val complete=fixture().getJSONObject("messages").getJSONObject("complete")
        for(status in listOf("incomplete","failed","in_progress"))fault("invalid_response"){AiAnswers.text("anthropic_messages",JSONObject(complete.toString()).put("status",status))}
        fault("invalid_response"){AiAnswers.text("anthropic_messages",JSONObject(complete.toString()).put("incomplete_details",obj("reason" to "max_tokens")))}
        assertEquals(AiAnswers.text("anthropic_messages",complete),AiAnswers.text("anthropic_messages",JSONObject(complete.toString()).put("status","completed")))
        val wire=stream();val final=event("message_delta","delta" to obj("stop_reason" to "end_turn","stop_sequence" to null))
        val bad=listOf(wire.replace("\"stop_reason\":null","\"stop_reason\":null,\"status\":\"failed\""),
            wire.replace(final,event("message_delta","delta" to obj("stop_reason" to "end_turn","status" to "incomplete"))),
            wire.replace(final,event("message_delta","delta" to obj("stop_reason" to "end_turn","incomplete_details" to obj("reason" to "max_tokens")))),
            wire.replace(final,event("message_delta","delta" to obj("stop_reason" to "end_turn"),"incomplete_details" to obj("reason" to "max_tokens"))))
        for(value in bad)client(value,"text/event-stream").use{http->fault("invalid_response"){http.generate(endpoint(),"contradictory",request(stream=true),AiCancellation(),"answer")}}
        client(wire.replace("\"stop_reason\":null","\"stop_reason\":null,\"status\":\"in_progress\""),"text/event-stream").use{http->
            assertEquals("合成🍊",http.generate(endpoint(),"valid_progress",request(stream=true),AiCancellation(),"answer").getString("text"))
        }
    }
    @Test fun v3PersistsRelayFieldsSecretsAndSelectionWhileOlderSchemasKeepTheirShape(){
        val (store,file)=store()
        val old=profile(protocol="responses");old.remove("auth_type");old.remove("model_catalog_mode")
        val legacy=store.saveConfig(config(old,1));assertEquals(2,legacy.getInt("version"));assertFalse(legacy.getJSONArray("profiles").getJSONObject(0).has("auth_type"))
        assertEquals("bearer",store.resolve("relay").authType);assertEquals("standard",store.resolve("relay").modelCatalogMode)
        fault("invalid_configuration"){store.saveConfig(config(profile("x_api_key","codex",action="keep")))}
        val actual=store.saveConfig(config(profile("x_api_key","codex")))
        assertEquals(3,actual.getInt("version"));assertFalse(actual.toString().contains("synthetic-relay-key"));assertFalse(actual.toString().contains("secret_ref"));assertFalse(file.readText().contains("synthetic-relay-key"))
        val saved=store.resolve("relay");assertEquals("x_api_key",saved.authType);assertEquals("codex",saved.modelCatalogMode);assertEquals("synthetic-relay-key",saved.key)
        val before=file.readBytes();val stale=profile(protocol="responses",action="keep");stale.remove("auth_type");stale.remove("model_catalog_mode")
        for(version in listOf(1,2))fault("invalid_configuration"){store.saveConfig(config(stale,version))};assertArrayEquals(before,file.readBytes())
        val selected=store.selectConfig(obj("profile_id" to "relay","model" to "manual-exact","reasoning" to obj("mode" to "default")))
        assertEquals(3,selected.getInt("version"));assertEquals("x_api_key",store.resolve("relay").authType);assertEquals("codex",store.resolve("relay").modelCatalogMode)
        fault("cancelled"){store.cacheModels(saved,obj("data" to JSONArray()))}
    }
    @Test fun relayChangesInvalidateCatalogAndStaleSnapshotsCannotCommit(){
        val (store,_)=store();store.saveConfig(config(profile()))
        val first=store.resolve("relay");store.cacheModels(first,obj("data" to JSONArray().put(obj("id" to "Exact"))))
        val snapshot=store.resolve("relay");val input=profile("x_api_key","codex",action="keep").put("model_catalog",JSONArray().put(obj("id" to "Exact","name" to "Exact"))).put("models_fetched_at","2026-11-05T00:00:00Z")
        fault("invalid_configuration"){store.saveConfig(config(input))}
        input.put("key_action","replace").put("api_key","synthetic-relay-replacement")
        val changed=store.saveConfig(config(input)).getJSONArray("profiles").getJSONObject(0)
        assertEquals(0,changed.getJSONArray("model_catalog").length());assertTrue(changed.isNull("models_fetched_at"));fault("cancelled"){store.cacheModels(snapshot,obj("data" to JSONArray()))}
        val invalid=listOf(profile("x_api_key",protocol="responses",action="keep"),profile(mode="unknown",action="keep"),profile(action="keep").apply{remove("auth_type")})
        invalid.forEach{fault("invalid_configuration"){store.saveConfig(config(it))}}
        assertEquals("x_api_key",store.resolve("relay").authType)
    }
    @Test fun safe404CodeIsPreservedByEngineAndNeverContainsServerDetails(){
        for(models in listOf(true,false))client("synthetic-private-body","application/json",404).use{http->
            fault("endpoint_or_model_not_found"){if(models)http.models(endpoint(),AiCancellation())else http.generate(endpoint(),"missing",request(),AiCancellation())}
        }
        assertEquals("endpoint_or_model_not_found",AiEngine.safeCode("endpoint_or_model_not_found"))
    }
    private class TestCipher:AiCipher {
        private val key=SecretKeySpec(ByteArray(32){(it+1).toByte()},"AES")
        override fun protect(plain:ByteArray,purpose:String):ByteArray {
            val cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.ENCRYPT_MODE,key);cipher.updateAAD(purpose.toByteArray());return cipher.iv+cipher.doFinal(plain)
        }
        override fun unprotect(encrypted:ByteArray,purpose:String):ByteArray {
            val cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.DECRYPT_MODE,key,GCMParameterSpec(128,encrypted.copyOfRange(0,12)));cipher.updateAAD(purpose.toByteArray());return cipher.doFinal(encrypted.copyOfRange(12,encrypted.size))
        }
    }
}
