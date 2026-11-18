package app.homeinventory

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody
import okio.Buffer
import okio.BufferedSource
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.BufferedReader
import java.io.File
import java.io.IOException
import java.io.InputStreamReader
import java.net.CookieHandler
import java.net.CookieManager
import java.net.InetAddress
import java.net.URI
import java.security.KeyStore
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLServerSocket
import javax.net.ssl.SSLSocket
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager

/** Only synthetic handlers and loopback TLS: never uses a real provider or credential. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
class HouseholdAiHttpTest {
    private val jsonType="application/json".toMediaType()
    private val model="gpt-5.5/Exact:2026"
    private fun obj(vararg values:Pair<String,Any?>)=AiData.json(*values)
    private fun endpoint(protocol:String="responses",compatible:Boolean=false,base:String="https://example.invalid/gateway/v1",key:String="synthetic-key-one",selectedModel:String=model)=AiEndpoint("one",base,selectedModel,protocol,key,compatible)
    private fun request(endpoint:AiEndpoint):JSONObject {
        val user=obj("role" to "user","content" to "合成物品\n两件")
        val assistant=obj("role" to "assistant","content" to "请补充位置。")
        val body=if(endpoint.protocol=="responses"){
            obj("model" to endpoint.model,"instructions" to "只返回 JSON。\n文本规则","input" to JSONArray(listOf(user,assistant)),"store" to false,"stream" to false).also{
                if(!endpoint.compatibilityMode)it.put("text",obj("format" to obj("type" to "json_object")))
            }
        }else{
            obj("model" to endpoint.model,"messages" to JSONArray(listOf(obj("role" to "system","content" to "只返回 JSON。"),user,assistant)),"stream" to false).also{
                if(!endpoint.compatibilityMode)it.put("response_format",obj("type" to "json_object"))
            }
        }
        return obj("path" to if(endpoint.protocol=="responses")"/responses" else "/chat/completions","body" to body)
    }
    private fun response(request:Request,status:Int=200,bytes:ByteArray="{\"data\":[{\"id\":\"model-one\"}]}".toByteArray(),advertised:Long=bytes.size.toLong()):Response {
        val body=object:ResponseBody(){
            private val buffer=Buffer().write(bytes)
            override fun contentType()=jsonType
            override fun contentLength()=advertised
            override fun source():BufferedSource=buffer
        }
        return Response.Builder().request(request).protocol(Protocol.HTTP_1_1).code(status).message("synthetic").body(body).build()
    }
    private fun http(answer:(Request)->Response)=AiHttp(OkHttpClient.Builder().addInterceptor{answer(it.request())}.build())
    private fun fault(code:String,work:()->Unit){
        try{work();fail("Expected $code")}catch(error:AiFault){assertEquals(code,error.code);assertEquals(code,error.message);assertNull(error.cause)}
    }
    private fun parseRequest(request:Request):JSONObject {val buffer=Buffer();request.body!!.writeTo(buffer);return JSONObject(buffer.readUtf8())}

    @Test fun twoProtocolsPreserveExactSavedModelAndPrefixAndOnlySendTheirOwnSecret(){
        for(protocol in listOf("responses","chat_completions"))for(compatible in listOf(false,true)){
            val endpoint=endpoint(protocol,compatible)
            http{sent->
                assertEquals("https://example.invalid/gateway/v1"+if(protocol=="responses")"/responses" else "/chat/completions",sent.url.toString())
                assertEquals("POST",sent.method);assertEquals("Bearer synthetic-key-one",sent.header("Authorization"));assertEquals("application/json",sent.header("Accept"))
                val sentBody=parseRequest(sent);assertEquals(model,sentBody.getString("model"));assertEquals(false,sentBody.getBoolean("stream"))
                if(protocol=="responses"){
                    assertFalse(sentBody.getBoolean("store"));assertEquals(!compatible,sentBody.has("text"));assertEquals("合成物品\n两件",sentBody.getJSONArray("input").getJSONObject(0).getString("content"))
                }else{assertEquals(!compatible,sentBody.has("response_format"));assertEquals("system",sentBody.getJSONArray("messages").getJSONObject(0).getString("role"))}
                response(sent,bytes="{\"output\":[]}".toByteArray())
            }.use{client->val result=client.generate(endpoint,"request_one",request(endpoint),AiCancellation());assertEquals("request_one",result.getString("request_id"));assertTrue(result.getJSONObject("response").has("output"))}
        }
    }
    @Test fun modelsAllowBlankModelAndReturnACanonicalCatalog(){
        val endpoint=endpoint(selectedModel="")
        http{sent->assertEquals("GET",sent.method);assertNull(sent.body);assertEquals("/gateway/v1/models",sent.url.encodedPath);response(sent)}.use{
            val response=it.models(endpoint,AiCancellation()).getJSONObject("response")
            assertEquals("model-one",response.getJSONArray("data").getJSONObject(0).getString("id"));assertEquals("model-one",response.getJSONArray("data").getJSONObject(0).getString("name"))
        }
    }
    @Test fun savedEndpointAndModelAreRequiredAndNeverSilentlyChanged(){
        val sends=AtomicInteger()
        http{sent->sends.incrementAndGet();response(sent)}.use{client->
            for(base in listOf("http://example.invalid/v1","https://user:pass@example.invalid","https://example.invalid/v1?key=x","https://example.invalid/#x","https://example.invalid/responses","https://example.invalid/chat/completions","https://example.invalid/models"))fault("invalid_configuration"){client.models(endpoint(base=base),AiCancellation())}
            for(selected in listOf(""," gpt-5.5","gpt-5.5 ","gpt\n5")){
                val endpoint=endpoint(selectedModel=selected);fault("invalid_configuration"){client.generate(endpoint,"request_one",request(endpoint),AiCancellation())}
            }
            for(key in listOf("", "Bearer synthetic-key", "synthetic\nkey"))fault("invalid_configuration"){client.models(endpoint(key=key),AiCancellation())}
            fault("invalid_configuration"){client.models(endpoint("other_protocol"),AiCancellation())}
        }
        assertEquals(0,sends.get())
    }
    @Test fun alteredPathModelStreamingOrRemoteStorageAreRejectedBeforeSending(){
        val sends=AtomicInteger();val endpoint=endpoint()
        http{sent->sends.incrementAndGet();response(sent)}.use{client->
            val cases=listOf(request(endpoint).put("path","https://attacker.invalid"),request(endpoint).put("headers",obj("Authorization" to "synthetic")),request(endpoint).put("url","https://attacker.invalid"))
            cases.forEach{bad->fault("invalid_configuration"){client.generate(endpoint,"request_one",bad,AiCancellation())}}
            for((key,value) in listOf("model" to "other","stream" to true,"stream" to "false","store" to true,"store" to "false","tools" to JSONArray(),"previous_response_id" to "response_1","metadata" to JSONObject())){
                val bad=request(endpoint);bad.getJSONObject("body").put(key,value)
                fault("invalid_configuration"){client.generate(endpoint,"request_one",bad,AiCancellation())}
            }
            fault("invalid_configuration"){client.generate(endpoint,"../bad",request(endpoint),AiCancellation())}
        };assertEquals(0,sends.get())
    }
    @Test fun formatsAndCompatibilityMustMatchSavedProfile(){
        for(protocol in listOf("responses","chat_completions"))for(compatible in listOf(false,true)){
            val endpoint=endpoint(protocol,compatible);val bad=request(endpoint);val body=bad.getJSONObject("body")
            if(protocol=="responses"){if(compatible)body.put("text",obj("format" to obj("type" to "json_object"))) else body.remove("text")}
            else{if(compatible)body.put("response_format",obj("type" to "json_object")) else body.remove("response_format")}
            http{error("invalid request must not send")}.use{fault("invalid_configuration"){it.generate(endpoint,"request_one",bad,AiCancellation())}}
        }
        val endpoint=endpoint();val bad=request(endpoint);bad.getJSONObject("body").getJSONObject("text").getJSONObject("format").put("schema",JSONObject())
        http{error("invalid request must not send")}.use{fault("invalid_configuration"){it.generate(endpoint,"request_one",bad,AiCancellation())}}
    }
    @Test fun messagesAreTextOnlyAndCannotInjectToolOrSystemRoles(){
        for(protocol in listOf("responses","chat_completions")){
            val endpoint=endpoint(protocol)
            for(extra in listOf(obj("role" to "tool","content" to "x"),obj("role" to "system","content" to "x"),obj("role" to "user","content" to JSONArray()),obj("role" to "user","content" to "x","tool_calls" to JSONArray()))){
                val bad=request(endpoint);bad.getJSONObject("body").getJSONArray(if(protocol=="responses")"input" else "messages").put(extra)
                http{error("invalid request must not send")}.use{fault("invalid_configuration"){it.generate(endpoint,"request_one",bad,AiCancellation())}}
            }
        }
    }
    @Test fun httpErrorsMapToSafeCodesWithoutReadingSensitiveServerBody(){
        for((status,code) in listOf(401 to "unauthorized",403 to "unauthorized",429 to "rate_limited",404 to "endpoint_or_model_not_found",301 to "request_failed",302 to "request_failed",307 to "request_failed",500 to "provider_unavailable",402 to "quota_exceeded",400 to "provider_rejected_request",204 to "invalid_response")){
            http{sent->response(sent,status,if(status==204)byteArrayOf() else "synthetic-private-server-detail".toByteArray())}.use{client->fault(code){client.models(endpoint(),AiCancellation())}}
        }
        val endpoint=endpoint("chat_completions")
        http{sent->response(sent,404)}.use{client->fault("endpoint_or_model_not_found"){client.generate(endpoint,"request_one",request(endpoint),AiCancellation())}}
    }
    @Test fun malformedUtf8OrJavascriptExtensionsNeverBecomeModelData(){
        val bad=listOf("", "[]", "null", "true", "{data:[]}", "{'data':[]}", "{\"data\":undefined}", "{\"data\":NaN}","{\"data\":Infinity}","{\"data\":1e400}","{\"x\":01}","{\"x\":1.}","{\"x\":+1}","{\"x\":true,}","{\"x\":[1,]}","{\"x\":1} trailing", "{\"x\":\"bad\\q\"}","{\"x\":\"bad\nline\"}","{\"x\":1,\"x\":2}")
        for(value in bad)http{sent->response(sent,bytes=value.toByteArray())}.use{client->
            try{fault("invalid_response"){client.models(endpoint(),AiCancellation())}}catch(error:AssertionError){throw AssertionError("Malformed JSON was accepted: "+value,error)}
        }
        http{sent->response(sent,bytes=byteArrayOf(123,34,120,34,58,34,0xc3.toByte(),0x28,34,125))}.use{client->fault("invalid_response"){client.models(endpoint(),AiCancellation())}}
    }
    @Test fun strictJsonPreservesStringsUnicodeScalarsArraysAndTinyNumbers(){
        val json="{\"s\":\"/Date(0)/\\n\\u4e2d\\/\\\\\\\"\",\"a\":[true,false,null,-4,1.25e-30],\"o\":{}}"
        http{sent->response(sent,bytes=json.toByteArray())}.use{client->
            val endpoint=endpoint();val result=client.generate(endpoint,"json_scalars",request(endpoint),AiCancellation()).getJSONObject("response")
            assertEquals("/Date(0)/\n中/\\\"",result.getString("s"));val array=result.getJSONArray("a")
            assertTrue(array.getBoolean(0));assertFalse(array.getBoolean(1));assertTrue(array.isNull(2));assertEquals(-4,array.getInt(3));assertEquals(1.25e-30,array.getDouble(4),1e-40)
        }
    }
    @Test fun advertisedOrActualOversizedResponsesAreRejected(){
        http{sent->response(sent,advertised=AiData.LIMIT.toLong()+1)}.use{client->fault("invalid_response"){client.models(endpoint(),AiCancellation())}}
        http{sent->response(sent,bytes=ByteArray(AiData.LIMIT+1){32},advertised=-1)}.use{client->fault("invalid_response"){client.models(endpoint(),AiCancellation())}}
    }
    @Test fun exactUtf8LimitIsAcceptedButOneAdditionalByteIsRejected(){
        val exact="{\"x\":\""+"x".repeat(AiData.LIMIT-8)+"\"}"
        assertEquals(AiData.LIMIT,exact.toByteArray().size)
        http{sent->response(sent,bytes=exact.toByteArray(),advertised=-1)}.use{client->val endpoint=endpoint();assertEquals(AiData.LIMIT-8,client.generate(endpoint,"exact_limit",request(endpoint),AiCancellation()).getJSONObject("response").getString("x").length)}
        http{sent->response(sent,bytes=(exact+" ").toByteArray(),advertised=-1)}.use{client->fault("invalid_response"){client.models(endpoint(),AiCancellation())}}
    }
    @Test fun oversizedRequestNeverSends(){
        val endpoint=endpoint();val bad=request(endpoint);bad.getJSONObject("body").put("instructions","中".repeat(AiData.LIMIT/3))
        http{error("oversized request must not send")}.use{client->fault("invalid_configuration"){client.generate(endpoint,"request_one",bad,AiCancellation())}}
    }
    @Test fun cancelledAndClosedClientsNeverSendNewWork(){
        val sends=AtomicInteger();val client=http{sent->sends.incrementAndGet();response(sent)};val token=AiCancellation();token.cancel();token.cancel()
        fault("cancelled"){client.models(endpoint(),token)};client.close();client.close();fault("unavailable"){client.models(endpoint(),AiCancellation())};assertEquals(0,sends.get())
    }
    @Test fun transportExceptionsDoNotExposeExceptionTextOrCredentials(){
        http{throw IOException("synthetic-key-one private error body")}.use{client->fault("network_error"){client.models(endpoint(),AiCancellation())}}
    }
    @Test fun productionClientHasIndependentCookiesNoRedirectsAndNoGlobalTlsOverrides(){
        AiHttp().use{client->
            val field=AiHttp::class.java.getDeclaredField("factory").apply{isAccessible=true};val native=field.get(client) as OkHttpClient
            assertSame(okhttp3.CookieJar.NO_COOKIES,native.cookieJar);assertFalse(native.followRedirects);assertFalse(native.followSslRedirects);assertFalse(native.retryOnConnectionFailure)
            assertNull(native.cache);assertNotNull(native.x509TrustManager)
        }
    }
    @Test fun closeDisposesOnlyTheOwnedDefaultClient(){
        val field=AiHttp::class.java.getDeclaredField("factory").apply{isAccessible=true}
        val owned=AiHttp();val ownNative=field.get(owned) as OkHttpClient;owned.close()
        assertTrue(ownNative.dispatcher.executorService.isShutdown)
        val external=OkHttpClient();AiHttp(external).close();assertFalse(external.dispatcher.executorService.isShutdown)
        external.dispatcher.executorService.shutdown();external.connectionPool.evictAll()
    }

    @Test fun reviewedOpenAiModelsApplyOnlyTheSavedReasoningAndKeepTheCallerBody(){
        val models=listOf("gpt-6-luna","gpt-6-sol","gpt-6.1-terra","gpt-6.1-sol","gpt-6-astra","gpt-5.5")
        for(model in models)for(protocol in listOf("responses","chat_completions")){
            val efforts=if(model=="gpt-5.5")listOf("low","medium","high","xhigh")else listOf("low","medium","high","xhigh","max")
            for(effort in efforts){
                val endpoint=endpoint(protocol,selectedModel=model).copy(provider="openai",reasoning=obj("mode" to "effort","effort" to effort))
                val input=request(endpoint);val before=input.toString()
                http{sent->val body=parseRequest(sent);assertEquals(effort,if(protocol=="responses")body.getJSONObject("reasoning").getString("effort")else body.getString("reasoning_effort"));response(sent)}.use{it.generate(endpoint,"reasoning_request",input,AiCancellation())}
                assertEquals(before,input.toString())
            }
            if(model !in listOf("gpt-6.1-sol","gpt-6-astra")){
                val endpoint=endpoint(protocol,selectedModel=model).copy(provider="openai",reasoning=obj("mode" to "off"))
                http{sent->val body=parseRequest(sent);assertEquals("none",if(protocol=="responses")body.getJSONObject("reasoning").getString("effort")else body.getString("reasoning_effort"));response(sent)}.use{it.generate(endpoint,"off_request",request(endpoint),AiCancellation())}
            }
        }
    }
    @Test fun qwenAndDeepseekUseTheirOwnFieldsRatherThanOpenAiDefaults(){
        for(model in listOf("qwen-flash","qwen3.8-flash"))for(mode in listOf("default","off","on")){
            val endpoint=endpoint("chat_completions",selectedModel=model).copy(provider="qwen",reasoning=obj("mode" to mode))
            val input=request(endpoint);val before=input.toString()
            http{sent->
                val body=parseRequest(sent);assertEquals(mode!="default",body.has("enable_thinking"));if(mode!="default")assertEquals(mode=="on",body.getBoolean("enable_thinking"))
                assertFalse(body.has("reasoning_effort"));assertEquals(!AiReasoning.promptJsonOnly(endpoint),body.has("response_format"));response(sent)
            }.use{it.generate(endpoint,"qwen_request",input,AiCancellation())}
            assertEquals(before,input.toString())
        }
        for(model in listOf("deepseek-flash","deepseek-v4-pro"))for(mode in listOf("default","off","on","low","high","max")){
            val effort=mode in listOf("low","high","max")
            val endpoint=endpoint("chat_completions",selectedModel=model).copy(provider="deepseek",reasoning=if(effort)obj("mode" to "effort","effort" to mode)else obj("mode" to mode))
            http{sent->val body=parseRequest(sent);assertEquals(mode!="default",body.has("thinking"));if(mode!="default")assertEquals(if(mode=="off")"disabled" else "enabled",body.getJSONObject("thinking").getString("type"));assertEquals(effort,body.has("reasoning_effort"));if(effort)assertEquals(mode,body.getString("reasoning_effort"));assertFalse(body.has("enable_thinking"));response(sent)}.use{it.generate(endpoint,"deepseek_request",request(endpoint),AiCancellation())}
        }
    }
    @Test fun unknownModelsAndCustomGatewaysCannotGuessReasoningCapabilities(){
        val unknown=endpoint().copy(reasoning=obj("mode" to "off"))
        val known=endpoint(selectedModel="gpt-6-luna").copy(capabilityProvider="openai",reasoning=obj("mode" to "off"))
        http{sent->assertEquals("none",parseRequest(sent).getJSONObject("reasoning").getString("effort"));response(sent)}.use{it.generate(known,"custom_request",request(known),AiCancellation())}
        val invalid=listOf(unknown,known.copy(model="gpt-6-luna-new"),known.copy(capabilityProvider=null),known.copy(provider="qwen"),known.copy(model="gpt-6-astra"),known.copy(model="gpt-5.5",reasoning=obj("mode" to "effort","effort" to "max")))
        for(endpoint in invalid)http{error("unsupported capabilities must not send")}.use{fault("invalid_configuration"){it.generate(endpoint,"bad_request",request(endpoint),AiCancellation())}}
    }
    @Test fun callerCannotOverrideSavedReasoningOrInjectProviderFields(){
        val endpoint=endpoint(selectedModel="gpt-6-luna").copy(provider="openai",reasoning=obj("mode" to "off"))
        for((field,value) in listOf("reasoning" to obj("effort" to "high"),"reasoning" to obj("effort" to "none","summary" to "auto"),"thinking" to obj("type" to "disabled"),"enable_thinking" to false,"reasoning_effort" to "none")){
            val input=request(endpoint);input.getJSONObject("body").put(field,value)
            http{error("mismatched reasoning must not send")}.use{fault("invalid_configuration"){it.generate(endpoint,"bad_request",input,AiCancellation())}}
        }
        val input=request(endpoint);input.getJSONObject("body").put("reasoning",obj("effort" to "none"))
        http{sent->assertEquals("none",parseRequest(sent).getJSONObject("reasoning").getString("effort"));response(sent)}.use{it.generate(endpoint,"matching_request",input,AiCancellation())}
    }
    internal class TlsServer(val count:Int=1,val reply:(SSLSocket,List<String>)->Unit):AutoCloseable {
        val key=KeyStore.getInstance("PKCS12").apply{File(System.getProperty("household.test.tls")?:error("Missing synthetic TLS fixture")).inputStream().use{load(it,"synthetic-only".toCharArray())}}
        private val managers=KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply{init(key,"synthetic-only".toCharArray())}
        private val context=SSLContext.getInstance("TLS").apply{init(managers.keyManagers,null,null)}
        private val executor=Executors.newSingleThreadExecutor()
        val socket=(context.serverSocketFactory.createServerSocket(0,10,InetAddress.getByName("127.0.0.1")) as SSLServerSocket).apply{enabledProtocols=arrayOf("TLSv1.2");soTimeout=6000}
        private val active=AtomicReference<SSLSocket?>()
        val headers=ArrayList<List<String>>()
        val entered=CountDownLatch(1)
        val failure=AtomicReference<Throwable?>()
        private val task=executor.submit{
            try{repeat(count){(socket.accept() as SSLSocket).use{connection->
                active.set(connection);connection.soTimeout=6000;connection.startHandshake()
                val reader=BufferedReader(InputStreamReader(connection.inputStream,Charsets.UTF_8));val request=ArrayList<String>()
                while(true){val line=reader.readLine()?:break;if(line.isEmpty())break;request.add(line)}
                synchronized(headers){headers.add(request)};entered.countDown();reply(connection,request)
            }}}catch(error:Throwable){failure.set(error)}
        }
        val base:String get()="https://127.0.0.1:${socket.localPort}/v1"
        // Trust is local to this synthetic client only, never installed globally.
        fun trustedClient():OkHttpClient {
            val trusted=KeyStore.getInstance(KeyStore.getDefaultType()).apply{load(null);setCertificateEntry("synthetic-only",key.getCertificate("synthetic-only"))}
            val tm=TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply{init(trusted)}.trustManagers.filterIsInstance<X509TrustManager>().single()
            val ssl=SSLContext.getInstance("TLS").apply{init(null,arrayOf(tm),null)}
            return OkHttpClient.Builder().sslSocketFactory(ssl.socketFactory,tm).hostnameVerifier{host,_->host=="127.0.0.1"}
                .cookieJar(okhttp3.CookieJar.NO_COOKIES).followRedirects(false).followSslRedirects(false).retryOnConnectionFailure(false).build()
        }
        fun finish(){task.get(8,TimeUnit.SECONDS);failure.get()?.let{throw AssertionError(it)}}
        override fun close(){socket.close();active.get()?.let{try{it.close()}catch(_:IOException){}};executor.shutdownNow();executor.awaitTermination(3,TimeUnit.SECONDS)}
    }
    private fun reply(socket:SSLSocket,body:String="{\"data\":[]}",headers:String=""){
        val bytes=body.toByteArray();socket.outputStream.apply{write(("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n"+headers+"\r\n").toByteArray());write(bytes);flush()}
    }
    @Test fun realHttpsUsesNoGlobalJavaCookiesAndNeverPersistsSetCookie(){
        val previous=CookieHandler.getDefault();val manager=CookieManager();CookieHandler.setDefault(manager)
        try{
            TlsServer(2){socket,_->reply(socket,headers="Set-Cookie: synthetic_cookie=private; Path=/\r\n")}.use{server->
                manager.put(URI(server.base),mapOf("Set-Cookie" to listOf("global_cookie=private; Path=/")))
                AiHttp(server.trustedClient()).use{client->repeat(2){client.models(endpoint(base=server.base),AiCancellation())}}
                server.finish();assertEquals(2,server.headers.size)
                server.headers.flatten().forEach{assertFalse("Cookies must not accompany API credentials",it.startsWith("Cookie:",true))}
                server.headers.forEach{assertTrue(it.any{header->header=="Authorization: Bearer synthetic-key-one"})}
            }
        }finally{CookieHandler.setDefault(previous)}
    }
    @Test fun defaultProductionTrustRejectsAnUntrustedTlsCertificateBeforeAuthorization(){
        TlsServer{_,_->fail("Untrusted server must not receive HTTP credentials")}.use{server->
            AiHttp(modelsTimeoutMs=3000).use{client->fault("network_error"){client.models(endpoint(base=server.base),AiCancellation())}}
            assertFalse(server.entered.await(100,TimeUnit.MILLISECONDS));assertTrue(server.headers.isEmpty())
        }
    }
    @Test fun totalDeadlineCoversResponseHeaders(){
        val release=CountDownLatch(1)
        TlsServer{_,_->release.await(4,TimeUnit.SECONDS)}.use{server->
            try{AiHttp(server.trustedClient(),700,700).use{client->val start=System.nanoTime();fault("network_error"){client.models(endpoint(base=server.base),AiCancellation())};assertTrue(server.entered.await(1,TimeUnit.SECONDS));assertTrue(TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-start)<2500)}}finally{release.countDown()}
        }
    }
    @Test fun totalDeadlineCoversSlowResponseBody(){
        val release=CountDownLatch(1);val bodyStarted=CountDownLatch(1)
        TlsServer{socket,_->socket.outputStream.apply{write("HTTP/1.1 200 OK\r\nContent-Length: 100\r\nConnection: close\r\n\r\n{\"x\":\"".toByteArray());flush()};bodyStarted.countDown();release.await(4,TimeUnit.SECONDS)}.use{server->
            try{AiHttp(server.trustedClient(),1000,1000).use{client->val start=System.nanoTime();fault("network_error"){client.models(endpoint(base=server.base),AiCancellation())};assertTrue(bodyStarted.await(1,TimeUnit.SECONDS));assertTrue(TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-start)<3000)}}finally{release.countDown()}
        }
    }
    @Test fun activeCancellationInterruptsResponseBodyWithoutWaitingForDeadline(){
        val release=CountDownLatch(1);val bodyStarted=CountDownLatch(1)
        TlsServer{socket,_->socket.outputStream.apply{write("HTTP/1.1 200 OK\r\nContent-Length: 100\r\nConnection: close\r\n\r\n{\"x\":\"".toByteArray());flush()};bodyStarted.countDown();release.await(4,TimeUnit.SECONDS)}.use{server->
            val worker=Executors.newSingleThreadExecutor();val token=AiCancellation()
            try{AiHttp(server.trustedClient(),5000,5000).use{client->
                val pending=worker.submit<String>{try{client.models(endpoint(base=server.base),token);"success"}catch(e:AiFault){e.code}}
                assertTrue(bodyStarted.await(3,TimeUnit.SECONDS));token.cancel();assertEquals("cancelled",pending.get(2,TimeUnit.SECONDS))
            }}finally{release.countDown();worker.shutdownNow()}
        }
    }
    @Test fun closeInterruptsAnActiveRequestAndRejectsLaterWork(){
        val release=CountDownLatch(1)
        TlsServer{_,_->release.await(4,TimeUnit.SECONDS)}.use{server->
            val worker=Executors.newSingleThreadExecutor();val client=AiHttp(server.trustedClient(),5000,5000)
            try{
                val pending=worker.submit<String>{try{client.models(endpoint(base=server.base),AiCancellation());"success"}catch(e:AiFault){e.code}}
                assertTrue(server.entered.await(3,TimeUnit.SECONDS));client.close();assertEquals("cancelled",pending.get(2,TimeUnit.SECONDS))
                fault("unavailable"){client.models(endpoint(),AiCancellation())}
            }finally{client.close();release.countDown();worker.shutdownNow()}
        }
    }
}
