package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.ByteArrayOutputStream
import java.io.BufferedReader
import java.io.FilterInputStream
import java.io.InputStream
import java.io.InputStreamReader
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.nio.charset.CharacterCodingException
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

/** Times are durations in this native process, never wall-clock timestamps. */
internal class AiTiming(private val requestBytes:Int,private val clock:()->Long){
    private val start=clock()
    private var headers:Long?=null
    private var firstBody:Long?=null
    private var firstText:Long?=null
    private var responseBytes=0L
    private fun elapsed()=(clock()-start).coerceAtLeast(0)
    fun headers(){if(headers==null)headers=elapsed()}
    fun body(bytes:Int){if(bytes>0){if(firstBody==null)firstBody=elapsed();responseBytes+=bytes}}
    fun text(){if(firstText==null)firstText=elapsed()}
    fun snapshot()=AiData.json("total_ms" to elapsed(),"headers_ms" to headers,"first_body_ms" to firstBody,
        "first_text_ms" to firstText,"request_bytes" to requestBytes,"response_bytes" to responseBytes)
}

private class AiTrackedInput(input:InputStream,private val timing:AiTiming?,private val cancel:AiCancellation):FilterInputStream(input){
    private var count=0
    private fun received(size:Int){if(size>0){count+=size;timing?.body(size);if(count>AiData.LIMIT)throw AiFault("invalid_response")};cancel.check()}
    override fun read():Int {cancel.check();val value=super.read();received(if(value<0)0 else 1);return value}
    override fun read(bytes:ByteArray,offset:Int,length:Int):Int {
        cancel.check();val size=super.read(bytes,offset,minOf(length,AiData.LIMIT+1-count));received(size);return size
    }
}

/** A bounded SSE reader that returns as soon as the protocol proves completion. */
internal object AiAnswers {
    private fun invalid():Nothing=throw AiFault("invalid_response")
    private fun present(value:JSONObject,key:String)=value.has(key)&&!value.isNull(key)
    private fun noRefusal(value:JSONObject){if(present(value,"refusal")&&value.opt("refusal")!="")invalid()}
    private fun noTools(value:JSONObject){
        val tools=AiData.value(value,"tool_calls")
        if((tools!=null&&(tools !is JSONArray||tools.length()!=0))||present(value,"function_call"))invalid()
    }
    private fun validText(value:String):String {
        var index=0
        while(index<value.length){
            val c=value[index++]
            if(c.isHighSurrogate()){if(index>=value.length||!value[index++].isLowSurrogate())invalid()}
            else if(c.isLowSurrogate())invalid()
        }
        return value
    }
    fun text(protocol:String,response:JSONObject):String {
        if(present(response,"error"))invalid()
        val text=when(protocol){
            "chat_completions"->{
                val choices=response.opt("choices") as? JSONArray?:invalid()
                if(choices.length()!=1)invalid()
                val choice=choices.opt(0) as? JSONObject?:invalid()
                if((choice.has("index")&&choice.opt("index")!=0)||choice.opt("finish_reason")!="stop")invalid()
                val message=choice.opt("message") as? JSONObject?:invalid()
                if(message.opt("role")!="assistant")invalid();noTools(message)
                noRefusal(message);validText(message.opt("content") as? String?:invalid())
            }
            "responses"->{
                if(response.opt("status")!="completed"||present(response,"incomplete_details"))invalid()
                val output=response.opt("output") as? JSONArray?:invalid();val result=StringBuilder()
                for(index in 0 until output.length()){
                    val item=output.opt(index) as? JSONObject?:invalid()
                    if(item.opt("type")=="reasoning")continue
                    if(item.opt("type")!="message"||item.opt("role")!="assistant"||(item.has("status")&&item.opt("status")!="completed"))invalid()
                    noRefusal(item)
                    val content=item.opt("content") as? JSONArray?:invalid()
                    for(partIndex in 0 until content.length()){
                        val part=content.opt(partIndex) as? JSONObject?:invalid()
                        if(part.opt("type")!="output_text")invalid();noRefusal(part)
                        result.append(validText(part.opt("text") as? String?:invalid()))
                    }
                }
                result.toString()
            }
            else->invalid()
        }
        return text.also{if(it.isBlank())invalid()}
    }
    fun response(protocol:String,text:String):JSONObject=if(protocol=="responses")AiData.json("status" to "completed","output" to JSONArray().put(
        AiData.json("type" to "message","role" to "assistant","status" to "completed","content" to JSONArray().put(AiData.json("type" to "output_text","text" to text,"annotations" to JSONArray())))))
        else AiData.json("choices" to JSONArray().put(AiData.json("index" to 0,"finish_reason" to "stop","message" to AiData.json("role" to "assistant","content" to text))))
    fun stream(protocol:String,input:InputStream,cancel:AiCancellation,onText:(String)->Unit):JSONObject {
        val decoder=Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT)
        val reader=BufferedReader(InputStreamReader(input,decoder),4096)
        val text=StringBuilder();var stopped=false;val data=StringBuilder();var declaredEvent:String?=null;var firstLine=true
        fun append(value:String){validText(value);if(value.isNotEmpty()){text.append(value);if(text.length>AiData.LIMIT)invalid();onText(value)}}
        fun partialItem(item:JSONObject){
            if(item.opt("type")=="reasoning")return
            if(item.opt("type")!="message"||item.opt("role")!="assistant")invalid()
            noRefusal(item)
            if(!item.has("content"))return
            val parts=item.opt("content") as? JSONArray?:invalid()
            for(i in 0 until parts.length()){
                val part=parts.opt(i) as? JSONObject?:invalid()
                if(part.opt("type")!="output_text")invalid();noRefusal(part)
            }
        }
        fun event(payload:String,declared:String?):JSONObject? {
            cancel.check()
            if(protocol=="chat_completions"&&declared!=null&&declared!="message")invalid()
            if(protocol=="chat_completions"&&payload.trim()=="[DONE]"){
                if(!stopped||text.isBlank())invalid()
                return response(protocol,text.toString())
            }
            val frame=AiData.decode(payload,"invalid_response")
            if(present(frame,"error"))invalid()
            if(protocol=="chat_completions"){
                val choices=frame.opt("choices") as? JSONArray?:invalid()
                if(choices.length()==0){if(!frame.has("usage"))invalid();return null}
                if(choices.length()!=1)invalid()
                val choice=choices.opt(0) as? JSONObject?:invalid()
                if(choice.opt("index")!=0||present(choice,"message"))invalid();noTools(choice)
                val delta=choice.opt("delta") as? JSONObject?:invalid()
                noTools(delta);noRefusal(delta)
                if(present(delta,"role")&&delta.opt("role")!="assistant")invalid()
                val content=AiData.value(delta,"content")
                if(content!=null&&content !is String)invalid()
                if(stopped){if((content is String&&content.isNotEmpty())||AiData.value(choice,"finish_reason")!=null)invalid();return null}
                if(content is String)append(content)
                when(AiData.value(choice,"finish_reason")){null->{};"stop"->stopped=true;else->invalid()}
                return null
            }
            val type=frame.opt("type") as? String?:invalid()
            if(declared!=null&&declared!=type)invalid()
            when(type){
                "response.output_text.delta"->append(frame.opt("delta") as? String?:invalid())
                "response.completed"->{
                    val completed=frame.opt("response") as? JSONObject?:invalid()
                    val final=text(protocol,completed)
                    if(text.isEmpty())append(final)else if(text.toString()!=final)invalid()
                    return response(protocol,final)
                }
                "response.output_item.added","response.output_item.done"->partialItem(frame.opt("item") as? JSONObject?:invalid())
                "response.content_part.added","response.content_part.done"->{
                    val part=frame.opt("part") as? JSONObject?:invalid()
                    if(part.opt("type")!="output_text")invalid();noRefusal(part)
                }
                "response.created","response.in_progress","response.queued","response.output_text.done","response.output_text.annotation.added"->{}
                "response.reasoning_summary_part.added","response.reasoning_summary_part.done","response.reasoning_summary_text.delta","response.reasoning_summary_text.done","response.reasoning_text.delta","response.reasoning_text.done"->{}
                else->invalid()
            }
            return null
        }
        while(true){
            cancel.check();val rawLine=reader.readLine()?:throw AiFault("invalid_response");cancel.check()
            val line=if(firstLine)rawLine.removePrefix("\uFEFF")else rawLine;firstLine=false
            if(line.isEmpty()){
                val declared=declaredEvent;declaredEvent=null
                if(data.isNotEmpty()){
                    val payload=data.toString().removeSuffix("\n");data.setLength(0)
                    if(payload.isNotBlank())event(payload,declared)?.let{return it}
                }
            }else if(!line.startsWith(':')){
                val separator=line.indexOf(':');val field=if(separator<0)line else line.substring(0,separator)
                if(field=="data"||field=="event"){
                    var value=if(separator<0)"" else line.substring(separator+1)
                    if(value.startsWith(' '))value=value.substring(1)
                    if(field=="event")declaredEvent=value.takeIf{it.isNotEmpty()}else data.append(value).append('\n')
                }
            }
        }
    }
}

/** Independent text-only AI HTTPS client. It never opens the household database. */
internal open class AiHttp(
    factory:okhttp3.Call.Factory?=null,
    private val modelsTimeoutMs:Long=30_000,
    private val generationTimeoutMs:Long=120_000,
    private val clock:()->Long={android.os.SystemClock.elapsedRealtime()}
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
    open fun generate(endpoint:AiEndpoint,requestId:String,request:JSONObject,cancel:AiCancellation,purpose:String="intent",onText:((String)->Unit)?=null):JSONObject {
        val prefix=validateEndpoint(endpoint,true)
        if(AiData.id(requestId)!=requestId)throw AiFault("invalid_configuration")
        if(purpose !in setOf("intent","answer"))throw AiFault("invalid_configuration")
        val path=if(endpoint.protocol=="responses")"/responses" else "/chat/completions"
        val bytes=generationBody(endpoint,request,path,purpose)
        val streaming=request.getJSONObject("body").getBoolean("stream")
        val timing=AiTiming(bytes.size,clock)
        try{
            val emit:(String)->Unit={text->if(text.isNotEmpty()){timing.text();onText?.invoke(text)}}
            var response=send(endpoint,prefix+path,bytes,generationTimeoutMs,false,cancel,timing,streaming,if(purpose=="answer")emit else null)
            var answer:String?=null
            if(purpose=="answer"){
                answer=AiAnswers.text(endpoint.protocol,response)
                if(!streaming)emit(answer)
                response=AiAnswers.response(endpoint.protocol,answer)
            }
            cancel.check()
            return AiData.json("request_id" to requestId,"response" to response,"timing" to timing.snapshot()).apply{if(answer!=null)put("text",answer)}
        }catch(e:AiFault){throw AiFault(e.code,timing.snapshot())}
        catch(_:Exception){throw AiFault("invalid_response",timing.snapshot())}
    }

    private fun validateEndpoint(endpoint:AiEndpoint,requireModel:Boolean):String {
        if(endpoint.protocol!in setOf("responses","chat_completions"))throw AiFault("invalid_configuration")
        if(endpoint.provider !in setOf("custom","openai","qwen","deepseek")||(endpoint.provider=="qwen"&&endpoint.protocol!="chat_completions"))throw AiFault("invalid_configuration")
        AiReasoning.validate(endpoint.provider,endpoint.capabilityProvider,endpoint.protocol,endpoint.model,endpoint.reasoning)
        val model=AiData.text(endpoint.model,200,!requireModel,false)
        if(model!=model.trim()||AiData.secret(endpoint.key)!=endpoint.key)throw AiFault("invalid_configuration")
        return AiData.baseUrl(endpoint.baseUrl)
    }
    private fun generationBody(endpoint:AiEndpoint,request:JSONObject,path:String,purpose:String):ByteArray {
        try{
            AiData.keys(request,"path","body")
            if(request.opt("path")!=path)throw AiFault("invalid_configuration")
            val body=AiData.decode(AiData.obj(request.opt("body")).toString())
            val stream=body.opt("stream") as? Boolean?:throw AiFault("invalid_configuration")
            if(body.opt("model")!=endpoint.model||(purpose=="intent"&&stream)||(endpoint.compatibilityMode&&stream))throw AiFault("invalid_configuration")
            val parameters=AiReasoning.parameters(endpoint)
            for(field in listOf("reasoning","reasoning_effort","thinking","enable_thinking")){
                if(body.has(field)&&(!parameters.has(field)||body.opt(field).let{actual->val expected=parameters.opt(field);if(actual is JSONObject)expected !is JSONObject||actual.toString()!=expected.toString() else actual!=expected}))throw AiFault("invalid_configuration")
                if(parameters.has(field))body.put(field,parameters.opt(field))
            }
            if(endpoint.protocol=="responses"){
                AiData.keys(body,"model","instructions","input","store","stream","text","reasoning")
                if(body.opt("store")!=false||body.opt("instructions") !is String)throw AiFault("invalid_configuration")
                conversation(body.opt("input"),false)
                if(endpoint.compatibilityMode||purpose=="answer"){if(body.has("text"))throw AiFault("invalid_configuration")}
                else{val text=AiData.obj(body.opt("text"));AiData.keys(text,"format");jsonFormat(text.opt("format"))}
            }else{
                AiData.keys(body,"model","messages","stream","response_format","reasoning_effort","thinking","enable_thinking")
                conversation(body.opt("messages"),true)
                if(endpoint.compatibilityMode||purpose=="answer"){if(body.has("response_format"))throw AiFault("invalid_configuration")}
                else if(AiReasoning.promptJsonOnly(endpoint)){if(body.has("response_format")){jsonFormat(body.opt("response_format"));body.remove("response_format")}}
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

    private fun send(endpoint:AiEndpoint,url:String,body:ByteArray?,timeoutMs:Long,models:Boolean,cancel:AiCancellation,timing:AiTiming?=null,streaming:Boolean=false,onText:((String)->Unit)?=null):JSONObject {
        if(closed.get())throw AiFault("unavailable")
        cancel.check()
        var call:okhttp3.Call?=null
        try{
            val request=okhttp3.Request.Builder().url(url)
                .header("Authorization","Bearer ${endpoint.key}")
                .header("Accept",if(streaming)"text/event-stream" else "application/json")
                .header("Accept-Encoding","identity")
                .apply{if(body!=null)post(body.toRequestBody("application/json; charset=utf-8".toMediaType()))}
                .build()
            call=factory.newCall(request)
            call.timeout().timeout(timeoutMs,TimeUnit.MILLISECONDS)
            calls.add(call);cancel.attach(call)
            if(closed.get()){call.cancel();throw AiFault("cancelled")}
            call.execute().use{response->
                timing?.headers()
                cancel.check()
                when(response.code){
                    401,403->throw AiFault("unauthorized")
                    429->throw AiFault("rate_limited")
                    404->throw AiFault(if(models)"unsupported" else "model_not_found")
                }
                if(response.code !in 200..299)throw AiFault("request_failed")
                val content=response.body?:throw AiFault("invalid_response")
                if(content.contentLength()>AiData.LIMIT)throw AiFault("invalid_response")
                if(streaming&&response.header("Content-Type").orEmpty().substringBefore(';').trim().lowercase()!="text/event-stream")throw AiFault("stream_unsupported")
                if(streaming){
                    val tracked=AiTrackedInput(content.byteStream(),timing,cancel)
                    val result=try{tracked.use{AiAnswers.stream(endpoint.protocol,it,cancel,onText?:{})}}catch(_:CharacterCodingException){throw AiFault("invalid_response")}
                    cancel.check();if(closed.get())throw AiFault("cancelled");if(call.isCanceled())throw AiFault("network_error")
                    return result
                }
                val bytes=content.byteStream().use{stream->
                    val output=ByteArrayOutputStream();val buffer=ByteArray(16*1024)
                    while(true){
                        cancel.check()
                        val read=stream.read(buffer,0,minOf(buffer.size,AiData.LIMIT+1-output.size()))
                        if(read>0)timing?.body(read)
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
