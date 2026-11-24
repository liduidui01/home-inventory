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
            "anthropic_messages"->{
                if(response.opt("type")!="message"||response.opt("role")!="assistant"||response.opt("stop_reason")!="end_turn")invalid()
                if(present(response,"incomplete_details")||(present(response,"status")&&response.opt("status")!="completed"))invalid()
                noTools(response);noRefusal(response)
                val content=response.opt("content") as? JSONArray?:invalid();val result=StringBuilder()
                for(index in 0 until content.length()){
                    val part=content.opt(index) as? JSONObject?:invalid();noTools(part);noRefusal(part)
                    when(part.opt("type")){
                        "text"->result.append(validText(part.opt("text") as? String?:invalid()))
                        "thinking","redacted_thinking"->{}
                        else->invalid()
                    }
                }
                result.toString()
            }
            else->invalid()
        }
        return text.also{if(it.isBlank())invalid()}
    }
    fun response(protocol:String,text:String):JSONObject=if(protocol=="anthropic_messages")AiData.json("type" to "message","role" to "assistant","stop_reason" to "end_turn","content" to JSONArray().put(AiData.json("type" to "text","text" to text)))
        else if(protocol=="responses")AiData.json("status" to "completed","output" to JSONArray().put(
        AiData.json("type" to "message","role" to "assistant","status" to "completed","content" to JSONArray().put(AiData.json("type" to "output_text","text" to text,"annotations" to JSONArray())))))
        else AiData.json("choices" to JSONArray().put(AiData.json("index" to 0,"finish_reason" to "stop","message" to AiData.json("role" to "assistant","content" to text))))
    fun readUsage(protocol:String,raw:JSONObject?):JSONObject? {
        if(raw==null)return null
        val inputKey=if(protocol=="chat_completions")"prompt_tokens" else "input_tokens"
        val outputKey=if(protocol=="chat_completions")"completion_tokens" else "output_tokens"
        fun count(key:String):Long? {
            val value=(raw.opt(key) as? Number)?.toDouble()?:return null
            return value.takeIf{it in 0.0..9_007_199_254_740_991.0&&it==kotlin.math.floor(it)}?.toLong()
        }
        val countIn=count(inputKey)?:return null
        val countOut=count(outputKey)?:return null
        return AiData.json("input_tokens" to countIn,"output_tokens" to countOut)
    }
    fun stream(protocol:String,input:InputStream,cancel:AiCancellation,onText:(String)->Unit):JSONObject {
        val decoder=Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT)
        val reader=BufferedReader(InputStreamReader(input,decoder),4096)
        val text=StringBuilder();var stopped=false;val data=StringBuilder();var declaredEvent:String?=null;var firstLine=true
        var messageStarted=false;var blockIndex:Int?=null;var blockType:String?=null;var nextBlock=0
        var usage:JSONObject?=null
        val messageUsage=JSONObject()
        fun updateMessageUsage(source:JSONObject?,includeOutput:Boolean){
            if(source==null)return
            if(source.has("input_tokens"))messageUsage.put("input_tokens",source.get("input_tokens"))
            if(includeOutput&&source.has("output_tokens"))messageUsage.put("output_tokens",source.get("output_tokens"))
        }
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
                return response(protocol,text.toString()).apply{put("usage",usage)}
            }
            val frame=AiData.decode(payload,"invalid_response")
            if(present(frame,"error"))invalid()
            if(protocol=="anthropic_messages"){
                val type=frame.opt("type") as? String?:invalid()
                if(declared!=null&&declared!=type)invalid()
                noTools(frame);noRefusal(frame)
                when(type){
                    "ping"->{}
                    "message_start"->{
                        if(messageStarted||stopped)invalid()
                        val message=frame.opt("message") as? JSONObject?:invalid()
                        if(message.opt("type")!="message"||message.opt("role")!="assistant"||present(message,"stop_reason"))invalid()
                        if(present(message,"incomplete_details")||(present(message,"status")&&message.opt("status")!="in_progress"))invalid()
                        noTools(message);noRefusal(message)
                        val content=message.opt("content") as? JSONArray?:invalid();if(content.length()!=0)invalid()
                        updateMessageUsage(message.optJSONObject("usage"),false)
                        messageStarted=true
                    }
                    "content_block_start"->{
                        if(!messageStarted||stopped||blockIndex!=null||frame.opt("index")!=nextBlock)invalid()
                        val block=frame.opt("content_block") as? JSONObject?:invalid();noTools(block);noRefusal(block)
                        val kind=block.opt("type") as? String?:invalid()
                        if(kind !in setOf("text","thinking","redacted_thinking"))invalid()
                        blockIndex=nextBlock++;blockType=kind
                        if(kind=="text")append(block.opt("text") as? String?:invalid())
                    }
                    "content_block_delta"->{
                        if(!messageStarted||stopped||blockIndex==null||frame.opt("index")!=blockIndex)invalid()
                        val delta=frame.opt("delta") as? JSONObject?:invalid();noTools(delta);noRefusal(delta)
                        when(delta.opt("type")){
                            "text_delta"->{if(blockType!="text")invalid();append(delta.opt("text") as? String?:invalid())}
                            "thinking_delta"->{if(blockType!="thinking"||delta.opt("thinking") !is String)invalid()}
                            "signature_delta"->{if(blockType!="thinking"||delta.opt("signature") !is String)invalid()}
                            else->invalid()
                        }
                    }
                    "content_block_stop"->{
                        if(!messageStarted||stopped||blockIndex==null||frame.opt("index")!=blockIndex)invalid()
                        blockIndex=null;blockType=null
                    }
                    "message_delta"->{
                        if(!messageStarted||stopped||blockIndex!=null)invalid()
                        val delta=frame.opt("delta") as? JSONObject?:invalid();noTools(delta);noRefusal(delta)
                        if(present(frame,"incomplete_details")||present(delta,"incomplete_details")||(present(delta,"status")&&delta.opt("status")!="completed"))invalid()
                        if(delta.opt("stop_reason")!="end_turn")invalid();stopped=true
                        updateMessageUsage(frame.optJSONObject("usage"),true)
                    }
                    "message_stop"->{if(!messageStarted||!stopped||blockIndex!=null||text.isBlank())invalid();return response(protocol,text.toString()).apply{put("usage",messageUsage)}}
                    else->invalid()
                }
                return null
            }
            if(protocol=="chat_completions"){
                frame.optJSONObject("usage")?.let{usage=it}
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
                    return response(protocol,final).apply{put("model",completed.opt("model") as? String);put("usage",completed.optJSONObject("usage"))}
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
        val suffix=if(endpoint.modelCatalogMode=="codex")"?client_version=0.158.0"else ""
        return AiData.json("response" to AiData.modelResponse(send(endpoint,prefix+"/models"+suffix,null,modelsTimeoutMs,true,cancel)))
    }
    open fun generate(endpoint:AiEndpoint,requestId:String,request:JSONObject,cancel:AiCancellation,purpose:String="intent",onText:((String)->Unit)?=null):JSONObject {
        val prefix=validateEndpoint(endpoint,true)
        if(AiData.id(requestId)!=requestId)throw AiFault("invalid_configuration")
        if(purpose !in setOf("intent","answer"))throw AiFault("invalid_configuration")
        val path=when(endpoint.protocol){"responses"->"/responses";"anthropic_messages"->"/messages";else->"/chat/completions"}
        val codex=!endpoint.compatibilityMode&&AiData.isCodexRelay(endpoint.provider,endpoint.protocol,endpoint.authType,prefix)
        val body=generationBody(endpoint,request,path,purpose)
        val live=body.getBoolean("stream")
        // Codex streams the response over HTTP; structured intents still reach
        // the WebView only after completion and subsequent JSON validation.
        if(codex){body.put("stream",true);body.remove("text")}
        if(live&&endpoint.protocol=="chat_completions"&&prefix=="https://api.openai.com/v1"){
            body.put("stream_options",AiData.json("include_usage" to true))
        }
        val bytes=body.toString().toByteArray(Charsets.UTF_8)
        if(bytes.size>AiData.LIMIT)throw AiFault("invalid_configuration")
        val timing=AiTiming(bytes.size,clock)
        try{
            var displayed=false
            val emit:(String)->Unit={text->if(text.isNotEmpty()){timing.text();onText?.invoke(text)}}
            val publish=if(purpose=="answer"&&live) ({text:String->displayed=true;emit(text)}) else null
            var response=send(endpoint,prefix+path,bytes,generationTimeoutMs,false,cancel,timing,live||codex,publish,codex)
            val usage=AiAnswers.readUsage(endpoint.protocol,response.optJSONObject("usage"))
            var answer:String?=null
            if(purpose=="answer"||endpoint.protocol=="anthropic_messages"||codex){
                val text=AiAnswers.text(endpoint.protocol,response)
                val model=(response.opt("model") as? String)?.takeIf{
                    it.isNotEmpty()&&it.length<=200&&it.trim()==it&&!it.contains(endpoint.key)&&it.none(Char::isISOControl)
                }
                if(purpose=="answer"){answer=text;if(!displayed)emit(text)}
                response=AiAnswers.response(endpoint.protocol,text).apply{put("model",model)}
            }
            cancel.check()
            return AiData.json("request_id" to requestId,"response" to response,"timing" to timing.snapshot()).apply{
                if(answer!=null)put("text",answer)
                if(usage!=null)put("usage",usage)
            }
        }catch(e:AiFault){throw AiFault(e.code,timing.snapshot())}
        catch(_:Exception){throw AiFault("invalid_response",timing.snapshot())}
    }

    private fun validateEndpoint(endpoint:AiEndpoint,requireModel:Boolean):String {
        if(endpoint.protocol!in setOf("responses","chat_completions","anthropic_messages"))throw AiFault("invalid_configuration")
        if(endpoint.provider !in setOf("custom","openai","qwen","deepseek")||(endpoint.provider=="qwen"&&endpoint.protocol!="chat_completions"))throw AiFault("invalid_configuration")
        AiData.relay(endpoint.protocol,endpoint.authType,endpoint.modelCatalogMode)
        AiReasoning.validate(endpoint.provider,endpoint.capabilityProvider,endpoint.protocol,endpoint.model,endpoint.reasoning)
        val model=AiData.text(endpoint.model,200,!requireModel,false)
        if(model!=model.trim()||AiData.secret(endpoint.key)!=endpoint.key)throw AiFault("invalid_configuration")
        return AiData.baseUrl(endpoint.baseUrl)
    }
    private fun generationBody(endpoint:AiEndpoint,request:JSONObject,path:String,purpose:String):JSONObject {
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
                conversation(body.opt("input"),endpoint.protocol,purpose)
                if(endpoint.compatibilityMode||purpose=="answer"){if(body.has("text"))throw AiFault("invalid_configuration")}
                else{val text=AiData.obj(body.opt("text"));AiData.keys(text,"format");jsonFormat(text.opt("format"))}
            }else if(endpoint.protocol=="anthropic_messages"){
                AiData.keys(body,"model","system","messages","max_tokens","stream")
                if(body.opt("system") !is String||body.opt("max_tokens")!=4096)throw AiFault("invalid_configuration")
                val messages=body.opt("messages") as? JSONArray?:throw AiFault("invalid_configuration")
                if(messages.length()==0)throw AiFault("invalid_configuration")
                conversation(messages,endpoint.protocol,purpose)
            }else{
                AiData.keys(body,"model","messages","stream","response_format","reasoning_effort","thinking","enable_thinking")
                conversation(body.opt("messages"),endpoint.protocol,purpose)
                if(endpoint.compatibilityMode||purpose=="answer"){if(body.has("response_format"))throw AiFault("invalid_configuration")}
                else if(AiReasoning.promptJsonOnly(endpoint)){if(body.has("response_format")){jsonFormat(body.opt("response_format"));body.remove("response_format")}}
                else jsonFormat(body.opt("response_format"))
            }
            return body
        }catch(e:AiFault){throw e}catch(_:Exception){throw AiFault("invalid_configuration")}
    }
    private fun jsonFormat(value:Any?){
        val format=AiData.obj(value);AiData.keys(format,"type")
        if(format.opt("type")!="json_object")throw AiFault("invalid_configuration")
    }
    private fun conversation(value:Any?,protocol:String,purpose:String){
        val messages=value as? JSONArray?:throw AiFault("invalid_configuration")
        val systemFirst=protocol=="chat_completions"
        if(systemFirst&&messages.length()==0)throw AiFault("invalid_configuration")
        for(i in 0 until messages.length()){
            val message=AiData.obj(messages.opt(i));AiData.keys(message,"role","content")
            val role=message.opt("role")
            if(if(systemFirst&&i==0)role!="system" else role!in setOf("user","assistant"))throw AiFault("invalid_configuration")
            val content=message.opt("content")
            if(content is String)continue
            if(role!="user"||i!=messages.length()-1||purpose!="intent"||content !is JSONArray||content.length() !in 2..13)throw AiFault("invalid_configuration")
            for(p in 0 until content.length()){
                val part=AiData.obj(content.opt(p))
                if(p==0){
                    AiData.keys(part,"type","text")
                    if(part.opt("type")!=(if(protocol=="responses")"input_text" else "text")||part.opt("text") !is String)throw AiFault("invalid_configuration")
                    continue
                }
                val image=when(protocol){
                    "responses"->{AiData.keys(part,"type","image_url");if(part.opt("type")!="input_image")throw AiFault("invalid_configuration");part.opt("image_url")}
                    "anthropic_messages"->{
                        AiData.keys(part,"type","source");val source=AiData.obj(part.opt("source"));AiData.keys(source,"type","media_type","data")
                        if(part.opt("type")!="image"||source.opt("type")!="base64"||source.opt("data") !is String)throw AiFault("invalid_configuration")
                        "data:${source.opt("media_type")};base64,${source.opt("data")}"
                    }
                    else->{
                        AiData.keys(part,"type","image_url");val url=AiData.obj(part.opt("image_url"));AiData.keys(url,"url")
                        if(part.opt("type")!="image_url")throw AiFault("invalid_configuration");url.opt("url")
                    }
                }
                if(image !is String||image.length>AiData.LIMIT||!Regex("data:image/(jpeg|png|webp);base64,[a-zA-Z0-9+/]+={0,2}").matches(image))throw AiFault("invalid_configuration")
            }
        }
    }

    private fun send(endpoint:AiEndpoint,url:String,body:ByteArray?,timeoutMs:Long,models:Boolean,cancel:AiCancellation,timing:AiTiming?=null,streaming:Boolean=false,onText:((String)->Unit)?=null,acceptCompleteJson:Boolean=false):JSONObject {
        if(closed.get())throw AiFault("unavailable")
        cancel.check()
        var call:okhttp3.Call?=null
        try{
            val request=okhttp3.Request.Builder().url(url)
                .apply{
                    if(endpoint.authType=="x_api_key")header("x-api-key",endpoint.key)else header("Authorization","Bearer ${endpoint.key}")
                    if(endpoint.protocol=="anthropic_messages")header("anthropic-version","2023-06-01")
                }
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
                    400,415,422->throw AiFault("provider_rejected_request")
                    401,403->throw AiFault("unauthorized")
                    402->throw AiFault("quota_exceeded")
                    429->throw AiFault("rate_limited")
                    404->throw AiFault("endpoint_or_model_not_found")
                    in 500..599->throw AiFault("provider_unavailable")
                }
                if(response.code !in 200..299)throw AiFault("request_failed")
                val content=response.body?:throw AiFault("invalid_response")
                if(content.contentLength()>AiData.LIMIT)throw AiFault("invalid_response")
                val media=response.header("Content-Type").orEmpty().substringBefore(';').trim().lowercase()
                val isEventStream=media=="text/event-stream"
                if(streaming&&!isEventStream&&!(acceptCompleteJson&&media=="application/json"))throw AiFault("stream_unsupported")
                if(streaming&&isEventStream){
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
