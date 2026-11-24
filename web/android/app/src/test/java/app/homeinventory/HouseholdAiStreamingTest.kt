package app.homeinventory

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody
import okio.Buffer
import okio.Source
import okio.Timeout
import okio.buffer
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.IOException
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

/** No provider calls: byte-fragmented handlers plus the existing loopback TLS fixture. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
class HouseholdAiStreamingTest {
    private fun obj(vararg values:Pair<String,Any?>)=AiData.json(*values)
    private fun endpoint(protocol:String="chat_completions")=AiEndpoint("stream","https://example.invalid/v1","synthetic-model",protocol,"synthetic-stream-key",false)
    private fun request(endpoint:AiEndpoint,stream:Boolean=true,intent:Boolean=false)=obj("path" to if(endpoint.protocol=="responses")"/responses"else "/chat/completions","body" to
        obj("model" to endpoint.model,"stream" to stream).apply{
            if(endpoint.protocol=="responses"){
                put("store",false);put("instructions","Only JSON when asked.");put("input",JSONArray().put(obj("role" to "user","content" to "合成问题")))
                if(intent)put("text",obj("format" to obj("type" to "json_object")))
            }else{
                put("messages",JSONArray().put(obj("role" to "system","content" to "Only JSON when asked.")).put(obj("role" to "user","content" to "合成问题")))
                if(intent)put("response_format",obj("type" to "json_object"))
            }
        })
    private fun frame(delta:JSONObject=obj(),finish:Any?=null,index:Int=0)=obj("choices" to JSONArray().put(obj("index" to index,"delta" to delta,"finish_reason" to finish)))
    private fun sse(value:Any)="data: $value\n\n"
    private fun chat(text:String="橘子🍊还有5个")=sse(frame(obj("role" to "assistant","content" to text)))+sse(frame(finish="stop"))+sse("[DONE]")
    private fun rest(protocol:String,text:String)=AiAnswers.response(protocol,text)
    private fun completed(text:String)=obj("type" to "response.completed","response" to rest("responses",text))
    private fun fault(code:String,work:()->Unit):AiFault {
        try{work();fail("Expected $code")}catch(error:AiFault){assertEquals(code,error.code);assertEquals(code,error.message);assertNull(error.cause);return error}
        throw AssertionError()
    }
    private fun client(bytes:ByteArray,type:String="text/event-stream",chunk:Int=3,status:Int=200,sends:AtomicInteger=AtomicInteger(),consumed:AtomicInteger=AtomicInteger(),noReadAfterEnd:Boolean=false):AiHttp {
        val native=OkHttpClient.Builder().addInterceptor{chain->
            sends.incrementAndGet();var offset=0
            val source=object:Source {
                override fun timeout()=Timeout.NONE
                override fun close(){}
                override fun read(sink:Buffer,byteCount:Long):Long {
                    if(offset==bytes.size){if(noReadAfterEnd)throw IOException("must not read after completion");return -1}
                    val size=minOf(chunk.toLong(),byteCount,(bytes.size-offset).toLong()).toInt()
                    sink.write(bytes,offset,size);offset+=size;consumed.addAndGet(size);return size.toLong()
                }
            }.buffer()
            val body=object:ResponseBody(){override fun contentType()=type.toMediaType();override fun contentLength()=-1L;override fun source()=source}
            Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(status).message("synthetic").header("Content-Type",type).body(body).build()
        }.build()
        val time=AtomicLong(0)
        return AiHttp(native,clock={time.getAndIncrement()})
    }
    private fun timing(value:JSONObject,firstText:Boolean){
        assertEquals(setOf("total_ms","headers_ms","first_body_ms","first_text_ms","request_bytes","response_bytes"),value.keys().asSequence().toSet())
        for(key in listOf("total_ms","request_bytes","response_bytes"))assertTrue(value.getDouble(key)>=0)
        assertEquals(!firstText,value.isNull("first_text_ms"))
        for(key in listOf("headers_ms","first_body_ms","first_text_ms"))if(!value.isNull(key))assertTrue(value.getDouble(key) in 0.0..value.getDouble("total_ms"))
    }
    @Test fun fragmentedUtf8AndAllSseLineEndingsPreserveChineseEmojiAndIgnoreReasoning(){
        val raw=": heartbeat\n\n"+sse(frame(obj("role" to "assistant","reasoning_content" to "private-thinking","content" to JSONObject.NULL)))+
            "data: {\"choices\":[{\"index\":0,\n"+"data: \"delta\":{\"content\":\"橘子🍊\"},\"finish_reason\":null}]}\n\n"+
            sse(frame(obj("content" to "还有5个")))+sse(frame(finish="stop"))+sse(obj("choices" to JSONArray(),"usage" to obj("prompt_tokens" to 12,"completion_tokens" to 7)))+sse("[DONE]")
        for(ending in listOf("\n","\r\n","\r")){
            val text=raw.replace("\n",ending);val bytes=text.toByteArray();val fragments=mutableListOf<String>();val consumed=AtomicInteger();var firstAt=0
            client(bytes,chunk=1,consumed=consumed).use{
                val endpoint=endpoint();val input=request(endpoint);val before=input.toString()
                val result=it.generate(endpoint,"utf8",input,AiCancellation(),"answer"){part->if(fragments.isEmpty())firstAt=consumed.get();fragments.add(part)}
                assertEquals("橘子🍊还有5个",result.getString("text"));assertEquals(result.getString("text"),fragments.joinToString(""));assertEquals(before,input.toString())
                assertEquals(12,result.getJSONObject("usage").getInt("input_tokens"))
                assertEquals(7,result.getJSONObject("usage").getInt("output_tokens"))
                assertTrue(firstAt<bytes.size);assertFalse(result.toString().contains("private-thinking"));timing(result.getJSONObject("timing"),true)
                assertEquals(consumed.get().toLong(),result.getJSONObject("timing").getLong("response_bytes"));assertTrue(consumed.get()<=bytes.size)
            }
        }
    }
    @Test fun responsesRequiresCompletedAndConsistentFinalOutputWithoutReasoning(){
        val final=completed("合成物品5个");final.getJSONObject("response")
            .put("usage",obj("input_tokens" to 75,"output_tokens" to 13))
            .getJSONArray("output").put(obj("type" to "reasoning","summary" to JSONArray().put("private-thinking")))
        val wire=sse(obj("type" to "response.created"))+sse(obj("type" to "response.reasoning_summary_text.delta","delta" to "private-thinking"))+
            sse(obj("type" to "response.output_text.delta","delta" to "合成"))+sse(obj("type" to "response.output_text.delta","delta" to "物品5个"))+sse(final)
        val parts=mutableListOf<String>()
        client(wire.toByteArray()).use{
            val endpoint=endpoint("responses");val result=it.generate(endpoint,"response",request(endpoint),AiCancellation(),"answer"){parts.add(it)}
            assertEquals("合成物品5个",parts.joinToString(""));assertFalse(result.toString().contains("private-thinking"));assertEquals("completed",result.getJSONObject("response").getString("status"))
            assertEquals(75,result.getJSONObject("usage").getInt("input_tokens"));assertEquals(13,result.getJSONObject("usage").getInt("output_tokens"))
        }
    }
    @Test fun anthropicUsesFinalCumulativeCountsAndOmitsMissingUsage(){
        val opening=sse(obj("type" to "message_start","message" to obj("type" to "message","role" to "assistant","content" to JSONArray(),"usage" to obj("input_tokens" to 41,"output_tokens" to 0))))+
            sse(obj("type" to "content_block_start","index" to 0,"content_block" to obj("type" to "text","text" to "合成回答")))+
            sse(obj("type" to "content_block_stop","index" to 0))
        fun finish(usage:JSONObject?)=sse(obj("type" to "message_delta","delta" to obj("stop_reason" to "end_turn"),"usage" to usage))+
            sse(obj("type" to "message_stop"))
        fun usage(wire:String)=AiAnswers.readUsage("anthropic_messages",AiAnswers.stream("anthropic_messages",wire.byteInputStream(),AiCancellation()){}.optJSONObject("usage"))
        val measured=usage(opening+finish(obj("output_tokens" to 17)))!!
        assertEquals(41,measured.getInt("input_tokens"));assertEquals(17,measured.getInt("output_tokens"))
        assertNull(usage(opening+finish(null)))
        assertNull(usage(opening+finish(obj("output_tokens" to -1))))
    }
    @Test fun completedWithoutDeltasPublishesValidatedTextOnce(){
        val wire=sse(completed("只有完整答案"));val parts=mutableListOf<String>()
        client(wire.toByteArray()).use{val endpoint=endpoint("responses");assertEquals("只有完整答案",it.generate(endpoint,"complete_only",request(endpoint),AiCancellation(),"answer"){parts.add(it)}.getString("text"))}
        assertEquals(listOf("只有完整答案"),parts)
    }
    @Test fun terminalMarkerStopsReadingInsteadOfWaitingForAnOpenConnection(){
        for(protocol in listOf("responses","chat_completions")){
            val wire=if(protocol=="responses")sse(completed("完整答案"))else chat("完整答案")
            client(wire.toByteArray(),chunk=8192,noReadAfterEnd=true).use{val endpoint=endpoint(protocol);assertEquals("完整答案",it.generate(endpoint,"early_end",request(endpoint),AiCancellation(),"answer").getString("text"))}
        }
    }
    @Test fun chatMissingStopDoneOrNormalFinishNeverReportsCompletion(){
        val cases=listOf(sse(frame(obj("content" to "partial"))),sse(frame(obj("content" to "partial")))+sse("[DONE]"),chat().replace("\"stop\"","\"length\""),
            chat().replace("\"stop\"","\"content_filter\""),chat().replace("\"index\":0","\"index\":1"),chat().replace("data: [DONE]\n\n",""),chat("   "),"data: {broken}\n\n","event: error\n"+chat())
        for(wire in cases)client(wire.toByteArray()).use{val endpoint=endpoint();val error=fault("invalid_response"){it.generate(endpoint,"bad_chat",request(endpoint),AiCancellation(),"answer")};assertNotNull(error.timing)}
    }
    @Test fun chatToolCallsRefusalAndExtraChoicesAreRejectedEvenAfterSomeText(){
        val cases=listOf(frame(obj("tool_calls" to JSONArray().put(obj("id" to "tool")))),frame(obj("function_call" to obj("name" to "tool"))),frame(obj("refusal" to "no")),frame().apply{getJSONArray("choices").put(obj("index" to 1,"delta" to obj("content" to "extra")))})
        for(bad in cases)client((sse(frame(obj("content" to "partial")))+sse(bad)+sse(frame(finish="stop"))+sse("[DONE]")).toByteArray()).use{val endpoint=endpoint();fault("invalid_response"){it.generate(endpoint,"tool_chat",request(endpoint),AiCancellation(),"answer")}}
    }
    @Test fun responsesIncompleteMismatchRefusalAndToolsAreRejected(){
        val bad=listOf(obj("type" to "response.incomplete"),obj("type" to "response.failed"),obj("type" to "error","message" to "private-server-detail"),
            obj("type" to "response.refusal.delta","delta" to "no"),obj("type" to "response.output_item.added","item" to obj("type" to "function_call")),
            completed("different"),completed("partial").apply{getJSONObject("response").put("incomplete_details",obj("reason" to "length"))},
            completed("partial").apply{getJSONObject("response").getJSONArray("output").getJSONObject(0).getJSONArray("content").put(obj("type" to "refusal","refusal" to "no"))})
        for(frame in bad){val wire=sse(obj("type" to "response.output_text.delta","delta" to "partial"))+sse(frame)
            client(wire.toByteArray()).use{val endpoint=endpoint("responses");fault("invalid_response"){it.generate(endpoint,"bad_responses",request(endpoint),AiCancellation(),"answer")}}
        }
    }
    @Test fun invalidUtf8OrOversizedSseNeverSilentlyTruncates(){
        val bad="data: {\"choices\":[{\"index\":0,\"delta\":{\"content\":\"".toByteArray()+byteArrayOf(0xc3.toByte(),0x28)+"\"}}]}\n\n".toByteArray()
        for(bytes in listOf(bad,(":"+"x".repeat(AiData.LIMIT)+"\n\n").toByteArray()))client(bytes,chunk=8192).use{val endpoint=endpoint();fault("invalid_response"){it.generate(endpoint,"bad_bytes",request(endpoint),AiCancellation(),"answer")}}
    }
    @Test fun nonStreamingAnswersAreFullyValidatedAndSanitized(){
        for(protocol in listOf("responses","chat_completions")){
            val good=rest(protocol,"非流式答案")
            if(protocol=="chat_completions")good.getJSONArray("choices").getJSONObject(0).getJSONObject("message").put("reasoning_content","private-thinking")
            client(good.toString().toByteArray(),type="application/json").use{val endpoint=endpoint(protocol);val parts=mutableListOf<String>();val result=it.generate(endpoint,"plain",request(endpoint,false),AiCancellation(),"answer"){parts.add(it)};assertEquals(listOf("非流式答案"),parts);assertFalse(result.toString().contains("private-thinking"));timing(result.getJSONObject("timing"),true)}
            val invalid=rest(protocol,"partial").apply{if(protocol=="responses")put("status","incomplete")else getJSONArray("choices").getJSONObject(0).put("finish_reason","tool_calls")}
            client(invalid.toString().toByteArray(),type="application/json").use{val endpoint=endpoint(protocol);fault("invalid_response"){it.generate(endpoint,"plain_bad",request(endpoint,false),AiCancellation(),"answer")}}
        }
    }
    @Test fun intentRemainsBufferedAndCannotStreamOrPublishText(){
        val endpoint=endpoint();val parts=mutableListOf<String>()
        client("{\"synthetic\":true}".toByteArray(),type="application/json").use{val result=it.generate(endpoint,"intent",request(endpoint,false,true),AiCancellation(),onText={parts.add(it)});assertTrue(result.getJSONObject("response").getBoolean("synthetic"));assertTrue(parts.isEmpty());timing(result.getJSONObject("timing"),false)}
        val sends=AtomicInteger();client(chat().toByteArray(),sends=sends).use{fault("invalid_configuration"){it.generate(endpoint,"invalid_intent",request(endpoint,true,true),AiCancellation())}}
        assertEquals(0,sends.get())
    }
    @Test fun answerRejectsJsonFormatAndCompatibilityModeRequiresExplicitNonStream(){
        for(protocol in listOf("responses","chat_completions"))client(chat().toByteArray()).use{val endpoint=endpoint(protocol);fault("invalid_configuration"){it.generate(endpoint,"format",request(endpoint,true,true),AiCancellation(),"answer")};val compatible=endpoint.copy(compatibilityMode=true);fault("invalid_configuration"){it.generate(compatible,"compatible_stream",request(compatible),AiCancellation(),"answer")}}
    }
    @Test fun unsupportedStreamingNeverRetriesOrLeaksAnErrorBody(){
        for((status,type,code) in listOf(Triple(200,"application/json","stream_unsupported"),Triple(400,"application/json","provider_rejected_request"),Triple(415,"application/json","provider_rejected_request"),Triple(422,"application/json","provider_rejected_request"),Triple(401,"text/event-stream","unauthorized"),Triple(429,"text/event-stream","rate_limited"))){
            val sends=AtomicInteger();client("private-server-body".toByteArray(),type=type,status=status,sends=sends).use{val endpoint=endpoint();val error=fault(code){it.generate(endpoint,"unsupported",request(endpoint),AiCancellation(),"answer")};assertFalse(error.message.orEmpty().contains("private"));assertEquals(0,error.timing!!.getInt("response_bytes"));assertTrue(error.timing!!.isNull("first_text_ms"))};assertEquals(1,sends.get())
        }
    }
    @Test fun heartbeatDoesNotExtendTheOverallTlsDeadline(){
        val started=CountDownLatch(1)
        HouseholdAiHttpTest.TlsServer{socket,_->
            socket.outputStream.apply{write("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n".toByteArray());flush()};started.countDown()
            try{repeat(80){socket.outputStream.write(": heartbeat\n\n".toByteArray());socket.outputStream.flush();Thread.sleep(25)}}catch(_:Exception){}
        }.use{server->AiHttp(server.trustedClient(),generationTimeoutMs=700).use{val endpoint=endpoint().copy(baseUrl=server.base);val start=System.nanoTime();fault("network_error"){it.generate(endpoint,"heartbeat",request(endpoint),AiCancellation(),"answer")};assertTrue(started.await(1,TimeUnit.SECONDS));assertTrue(TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-start)<3000)}}
    }
    @Test fun cancellingAStalledSseBodyStopsWithoutWaitingForItsDeadline(){
        val entered=CountDownLatch(1);val release=CountDownLatch(1)
        HouseholdAiHttpTest.TlsServer{socket,_->socket.outputStream.apply{write("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n".toByteArray());write(sse(frame(obj("content" to "已收到"))).toByteArray());flush()};entered.countDown();release.await(4,TimeUnit.SECONDS)}.use{server->
            val worker=Executors.newSingleThreadExecutor();val cancel=AiCancellation()
            try{AiHttp(server.trustedClient(),generationTimeoutMs=5000).use{client->val endpoint=endpoint().copy(baseUrl=server.base);val pending=worker.submit<String>{try{client.generate(endpoint,"cancel_stream",request(endpoint),cancel,"answer");"success"}catch(e:AiFault){e.code}};assertTrue(entered.await(2,TimeUnit.SECONDS));cancel.cancel();assertEquals("cancelled",pending.get(2,TimeUnit.SECONDS))}}
            finally{release.countDown();worker.shutdownNow()}
        }
    }
    @Test fun initialBomAndEmptyPostStopFramesPreserveOnlyTheAnswer(){
        val empty=frame(obj("content" to JSONObject.NULL,"tool_calls" to JSONArray()))
        val wire="\uFEFF"+sse(frame(obj("content" to "有效答案","tool_calls" to JSONArray())))+sse(frame(finish="stop"))+sse(empty)+sse(obj("choices" to JSONArray(),"usage" to obj("total_tokens" to 1)))+sse("[DONE]")
        client(wire.toByteArray(),chunk=1).use{val endpoint=endpoint();assertEquals("有效答案",it.generate(endpoint,"bom",request(endpoint),AiCancellation(),"answer").getString("text"))}
        for(bad in listOf("\uFEFF\uFEFF"+chat(),": first\n\n\uFEFF"+chat(),sse(frame(obj("content" to "before")))+sse(frame(finish="stop"))+sse(frame(obj("content" to "after")))+sse("[DONE]")))
            client(bad.toByteArray()).use{val endpoint=endpoint();fault("invalid_response"){it.generate(endpoint,"extra",request(endpoint),AiCancellation(),"answer")}}
    }
    @Test fun unpairedSurrogatesAndNestedRefusalsAreRejected(){
        val invalidChat="data: {\"choices\":[{\"index\":0,\"delta\":{\"content\":\"\\ud83d\"}}]}\n\n"+sse(frame(finish="stop"))+sse("[DONE]")
        val invalidResponses="data: {\"type\":\"response.output_text.delta\",\"delta\":\"\\ud83d\"}\n\n"+sse(completed("otherwise-valid"))
        for((protocol,wire) in listOf("chat_completions" to invalidChat,"responses" to invalidResponses))client(wire.toByteArray()).use{val endpoint=endpoint(protocol);fault("invalid_response"){it.generate(endpoint,"surrogate",request(endpoint),AiCancellation(),"answer")}}
        for(protocol in listOf("chat_completions","responses")){
            val raw=rest(protocol,"marker").toString().replace("marker","\\udc00")
            client(raw.toByteArray(),type="application/json").use{val endpoint=endpoint(protocol);fault("invalid_response"){it.generate(endpoint,"plain_surrogate",request(endpoint,false),AiCancellation(),"answer")}}
        }
        val part=obj("type" to "output_text","text" to "text","refusal" to "refused")
        val events=listOf(obj("type" to "response.content_part.added","part" to part),obj("type" to "response.content_part.done","part" to part),
            obj("type" to "response.output_item.added","item" to obj("type" to "message","role" to "assistant","content" to JSONArray().put(part))))
        for(event in events)client((sse(event)+sse(completed("valid"))).toByteArray()).use{val endpoint=endpoint("responses");fault("invalid_response"){it.generate(endpoint,"refusal_part",request(endpoint),AiCancellation(),"answer")}}
    }
    @Test fun safeMetadataAndMissingRestIndexDoNotPermitToolsOrUnknownSemantics(){
        val good=rest("chat_completions","兼容答案");good.getJSONArray("choices").getJSONObject(0).apply{remove("index");getJSONObject("message").put("tool_calls",JSONArray())}
        client(good.toString().toByteArray(),type="application/json").use{val endpoint=endpoint();assertEquals("兼容答案",it.generate(endpoint,"no_index",request(endpoint,false),AiCancellation(),"answer").getString("text"))}
        for(tools in listOf(JSONArray().put(obj("id" to "tool")),obj(),"wrong")){
            val bad=JSONObject(good.toString());bad.getJSONArray("choices").getJSONObject(0).getJSONObject("message").put("tool_calls",tools)
            client(bad.toString().toByteArray(),type="application/json").use{val endpoint=endpoint();fault("invalid_response"){it.generate(endpoint,"bad_tools",request(endpoint,false),AiCancellation(),"answer")}}
        }
        val metadata=sse(obj("type" to "response.queued"))+sse(obj("type" to "response.output_text.annotation.added"))+sse(obj("type" to "response.output_item.added","item" to obj("type" to "message","role" to "assistant")))
        client((metadata+sse(completed("正文"))).toByteArray()).use{val endpoint=endpoint("responses");assertEquals("正文",it.generate(endpoint,"metadata",request(endpoint),AiCancellation(),"answer").getString("text"))}
        client((sse(obj("type" to "response.unknown_semantics"))+sse(completed("正文"))).toByteArray()).use{val endpoint=endpoint("responses");fault("invalid_response"){it.generate(endpoint,"unknown_event",request(endpoint),AiCancellation(),"answer")}}
    }
}
