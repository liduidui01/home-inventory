package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/** Native request cancellation is independent of database and LAN synchronization work. */
internal class AiCancellation {
    private val cancelled=AtomicBoolean(false)
    private val calls=ConcurrentHashMap.newKeySet<okhttp3.Call>()
    val isCancelled:Boolean get()=cancelled.get()
    fun check(){if(isCancelled)throw AiFault("cancelled")}
    fun cancel(){if(cancelled.compareAndSet(false,true))calls.forEach{it.cancel()}}
    internal fun attach(call:okhttp3.Call){
        calls.add(call)
        if(isCancelled){call.cancel();calls.remove(call);throw AiFault("cancelled")}
    }
    internal fun detach(call:okhttp3.Call){calls.remove(call)}
}

/** Independent text-only AI HTTPS client. It never opens the household database. */
internal open class AiHttp(
    factory:okhttp3.Call.Factory?=null,
    private val modelsTimeoutMs:Long=30_000,
    private val generationTimeoutMs:Long=120_000
):AutoCloseable {
    private val ownedClient=if(factory==null)defaultClient() else null
    private val factory:okhttp3.Call.Factory=factory?:ownedClient!!
    private val closed=AtomicBoolean(false)
    private val calls=ConcurrentHashMap.newKeySet<okhttp3.Call>()
    init{require(modelsTimeoutMs in 1..Int.MAX_VALUE.toLong()&&generationTimeoutMs in 1..Int.MAX_VALUE.toLong())}

    open fun models(endpoint:AiEndpoint,cancel:AiCancellation):JSONObject {
        val prefix=validateEndpoint(endpoint,false)
        return AiData.json("response" to send(endpoint,prefix+"/models",null,modelsTimeoutMs,true,cancel))
    }
    open fun generate(endpoint:AiEndpoint,requestId:String,request:JSONObject,cancel:AiCancellation):JSONObject {
        val prefix=validateEndpoint(endpoint,true)
        if(AiData.id(requestId)!=requestId)throw AiFault("invalid_configuration")
        val path=if(endpoint.protocol=="responses")"/responses" else "/chat/completions"
        val bytes=generationBody(endpoint,request,path)
        return AiData.json("request_id" to requestId,"response" to send(endpoint,prefix+path,bytes,generationTimeoutMs,false,cancel))
    }

    private fun validateEndpoint(endpoint:AiEndpoint,requireModel:Boolean):String {
        if(endpoint.protocol!in setOf("responses","chat_completions"))throw AiFault("invalid_configuration")
        val model=AiData.text(endpoint.model,200,!requireModel,false)
        if(model!=model.trim()||AiData.secret(endpoint.key)!=endpoint.key)throw AiFault("invalid_configuration")
        return AiData.baseUrl(endpoint.baseUrl)
    }
    private fun generationBody(endpoint:AiEndpoint,request:JSONObject,path:String):ByteArray {
        try{
            AiData.keys(request,"path","body")
            if(request.opt("path")!=path)throw AiFault("invalid_configuration")
            val body=AiData.obj(request.opt("body"))
            if(body.opt("model")!=endpoint.model||body.opt("stream")!=false)throw AiFault("invalid_configuration")
            if(endpoint.protocol=="responses"){
                AiData.keys(body,"model","instructions","input","store","stream","text")
                if(body.opt("store")!=false||body.opt("instructions") !is String)throw AiFault("invalid_configuration")
                conversation(body.opt("input"),false)
                if(endpoint.compatibilityMode){if(body.has("text"))throw AiFault("invalid_configuration")}
                else{val text=AiData.obj(body.opt("text"));AiData.keys(text,"format");jsonFormat(text.opt("format"))}
            }else{
                AiData.keys(body,"model","messages","stream","response_format")
                conversation(body.opt("messages"),true)
                if(endpoint.compatibilityMode){if(body.has("response_format"))throw AiFault("invalid_configuration")}
                else jsonFormat(body.opt("response_format"))
            }
            return body.toString().toByteArray(Charsets.UTF_8).also{if(it.size>AiData.LIMIT)throw AiFault("invalid_configuration")}
        }catch(e:AiFault){throw e}catch(_:Exception){throw AiFault("invalid_configuration")}
    }
    private fun jsonFormat(value:Any?){
        val format=AiData.obj(value);AiData.keys(format,"type")
        if(format.opt("type")!="json_object")throw AiFault("invalid_configuration")
    }
    private fun conversation(value:Any?,systemFirst:Boolean){
        val messages=value as? JSONArray?:throw AiFault("invalid_configuration")
        if(systemFirst&&messages.length()==0)throw AiFault("invalid_configuration")
        for(i in 0 until messages.length()){
            val message=AiData.obj(messages.opt(i));AiData.keys(message,"role","content")
            val role=message.opt("role")
            if(message.opt("content") !is String||(if(systemFirst&&i==0)role!="system" else role!in setOf("user","assistant")))throw AiFault("invalid_configuration")
        }
    }

    private fun send(endpoint:AiEndpoint,url:String,body:ByteArray?,timeoutMs:Long,models:Boolean,cancel:AiCancellation):JSONObject {
        if(closed.get())throw AiFault("unavailable")
        cancel.check()
        var call:okhttp3.Call?=null
        try{
            val request=okhttp3.Request.Builder().url(url)
                .header("Authorization","Bearer ${endpoint.key}")
                .header("Accept","application/json")
                .header("Accept-Encoding","identity")
                .apply{if(body!=null)post(body.toRequestBody("application/json; charset=utf-8".toMediaType()))}
                .build()
            call=factory.newCall(request)
            call.timeout().timeout(timeoutMs,TimeUnit.MILLISECONDS)
            calls.add(call);cancel.attach(call)
            if(closed.get()){call.cancel();throw AiFault("cancelled")}
            call.execute().use{response->
                cancel.check()
                when(response.code){
                    401,403->throw AiFault("unauthorized")
                    429->throw AiFault("rate_limited")
                    404->throw AiFault(if(models)"unsupported" else "model_not_found")
                }
                if(response.code !in 200..299)throw AiFault("request_failed")
                val content=response.body?:throw AiFault("invalid_response")
                if(content.contentLength()>AiData.LIMIT)throw AiFault("invalid_response")
                val bytes=content.byteStream().use{stream->
                    val output=ByteArrayOutputStream();val buffer=ByteArray(16*1024)
                    while(true){
                        cancel.check()
                        val read=stream.read(buffer,0,minOf(buffer.size,AiData.LIMIT+1-output.size()))
                        cancel.check()
                        if(read<0)break
                        if(read==0)continue
                        output.write(buffer,0,read)
                        if(output.size()>AiData.LIMIT)throw AiFault("invalid_response")
                    }
                    output.toByteArray()
                }
                val result=try{
                    val decoder=Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT)
                    AiData.decode(decoder.decode(ByteBuffer.wrap(bytes)).toString(),"invalid_response")
                }catch(e:AiFault){throw e}catch(_:Exception){throw AiFault("invalid_response")}
                cancel.check()
                if(closed.get())throw AiFault("cancelled")
                if(call.isCanceled())throw AiFault("network_error")
                return result
            }
        }catch(e:AiFault){throw e}
        catch(_:Exception){cancel.check();throw AiFault(if(closed.get())"cancelled" else "network_error")}
        finally{call?.let{cancel.detach(it);calls.remove(it)}}
    }
    override fun close(){
        if(closed.compareAndSet(false,true)){
            calls.forEach{it.cancel()}
            ownedClient?.let{it.dispatcher.executorService.shutdown();it.connectionPool.evictAll()}
        }
    }

    companion object {
        private fun defaultClient()=okhttp3.OkHttpClient.Builder()
            .cookieJar(okhttp3.CookieJar.NO_COOKIES)
            .followRedirects(false).followSslRedirects(false)
            .retryOnConnectionFailure(false)
            .connectTimeout(120,TimeUnit.SECONDS).readTimeout(120,TimeUnit.SECONDS).writeTimeout(120,TimeUnit.SECONDS)
            .build()
    }

}
