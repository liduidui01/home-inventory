package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit

/** Owns no household store. Slow AI requests cannot hold the database/sync queue. */
internal class AiEngine(
    private val storeFactory:()->AiStore,
    private val httpFactory:()->AiHttp={AiHttp()}
):AutoCloseable {
    private val storageExecutor=Executors.newSingleThreadExecutor()
    private val networkExecutor=Executors.newSingleThreadExecutor()
    private val eventExecutor=Executors.newSingleThreadScheduledExecutor()
    private val requestGate=Any()
    private val servicesGate=Any()
    private var store:AiStore?=null
    @Volatile private var http:AiHttp?=null
    @Volatile private var closed=false
    private var configurationChanging=false
    private var configurationGeneration=0L
    private data class Request(val id:String,val configuration:Long,val purpose:String,val event:((JSONObject)->Unit)?,val cancel:AiCancellation=AiCancellation()){
        var seq=0;var started=false;var terminal=false;var deliveredText=false
        val pending=StringBuilder();var flush:ScheduledFuture<*>?=null
    }
    private var active:Request?=null
    private fun store():AiStore=synchronized(servicesGate){if(closed)throw AiFault("unavailable");store?:storeFactory().also{store=it}}
    private fun http():AiHttp=synchronized(servicesGate){
        if(closed)throw AiFault("unavailable")
        http?:httpFactory().also{if(closed){it.close();throw AiFault("unavailable")};http=it}
    }
    private fun check(allowed:()->Boolean){if(closed)throw AiFault("unavailable");if(!try{allowed()}catch(_:Exception){false})throw AiFault("unauthorized")}

    private fun publish(request:Request,type:String,data:JSONObject){
        if(request.terminal)return
        if(type in setOf("complete","error","cancelled")){
            request.terminal=true;request.flush?.cancel(false)
            if(active===request)active=null
        }
        val event=AiData.json("request_id" to request.id,"seq" to ++request.seq,"type" to type,"data" to data)
        try{request.event?.invoke(event)}catch(_:Exception){/* A consumer cannot break cancellation or expose raw data. */}
    }
    private fun flush(request:Request){
        if(request.pending.isEmpty())return
        val text=request.pending.toString();request.pending.setLength(0);request.deliveredText=true
        publish(request,"delta",AiData.json("text" to text))
    }
    private fun current(request:Request,allowed:()->Boolean){
        check(allowed);request.cancel.check()
        if(active!==request||request.terminal||configurationChanging||request.configuration!=configurationGeneration)throw AiFault("cancelled")
    }
    fun invoke(action:String,body:JSONObject,allowed:()->Boolean,event:((JSONObject)->Unit)?=null,complete:(JSONObject)->Unit){
        fun finish(recheck:Boolean=true,work:()->Any){
            val result=try{check(allowed);val value=work();if(recheck)check(allowed);AiData.json("ok" to true,"data" to value)}
                catch(e:AiFault){failure(e.code)}catch(e:Exception){failure("request_failed")}
            try{complete(result)}catch(_:Exception){}
        }
        try{
            check(allowed)
            when(action){
                "capabilities"->finish{AiData.keys(body);AiData.json("version" to 2,"actions" to JSONArray(ACTIONS),"features" to JSONArray(listOf("reasoning","model_catalog","streaming","timing","history_v2","history_v3","history_v4","assistant_state","organizer_full","chat_selection","relay_v3","anthropic_messages","auth_modes","codex_models")),"stream_events" to JSONArray(listOf("start","delta","complete","error","cancelled")))}
                "chat.cancel"->finish{
                    AiData.keys(body,"request_id");val id=AiData.id(body.opt("request_id"))
                    val cancelled=synchronized(requestGate){active?.takeIf{it.id==id&&!it.terminal}?.let{it.cancel.cancel();true}?:false}
                    AiData.json("request_id" to id,"cancelled" to cancelled)
                }
                "models.list","chat.generate"->{
                    val generation=action=="chat.generate"
                    AiData.keys(body,*if(generation)arrayOf("profile_id","request_id","request","purpose")else arrayOf("profile_id"))
                    val purpose=if(!generation||!body.has("purpose"))"intent"else body.opt("purpose") as? String?:throw AiFault("invalid_configuration")
                    if(purpose !in setOf("intent","answer"))throw AiFault("invalid_configuration")
                    val profile=AiData.id(body.opt("profile_id"))
                    val id=if(generation)AiData.id(body.opt("request_id"))else "models_"+java.util.UUID.randomUUID().toString().replace("-","")
                    val request=synchronized(requestGate){
                        check(allowed);if(active!=null&&active?.cancel?.isCancelled!=true||configurationChanging)throw AiFault("busy")
                        Request(id,configurationGeneration,purpose,if(generation)event else null).also{active=it}
                    }
                    try{networkExecutor.execute{
                        try{finish(false){
                            try{
                                val endpoint=store().resolve(profile)
                                synchronized(requestGate){
                                    current(request,allowed)
                                    if(generation){
                                        request.started=true;publish(request,"start",AiData.json("purpose" to purpose))
                                        if(purpose=="answer"&&event!=null)request.flush=eventExecutor.scheduleWithFixedDelay({
                                            synchronized(requestGate){
                                                if(active===request&&!request.terminal&&!request.cancel.isCancelled)try{current(request,allowed);flush(request)}catch(_:AiFault){request.cancel.cancel()}
                                            }
                                        },50,50,TimeUnit.MILLISECONDS)
                                    }
                                }
                                val result=if(generation)http().generate(endpoint,request.id,AiData.obj(body.opt("request")),request.cancel,purpose){text->
                                    synchronized(requestGate){
                                        current(request,allowed)
                                        if(event!=null&&purpose=="answer"&&text.isNotEmpty()){
                                            request.pending.append(text)
                                            if(request.pending.length>AiData.LIMIT)throw AiFault("invalid_response")
                                            if(!request.deliveredText||request.pending.length>=1024)flush(request)
                                        }
                                    }
                                }else http().models(endpoint,request.cancel)
                                synchronized(requestGate){
                                    current(request,allowed)
                                    // Linearize cache commit and completion with cancellation/config changes.
                                    // Store calls never acquire requestGate while retaining their own gate.
                                    if(!generation)result.put("config",store().cacheModels(endpoint,AiData.obj(result.opt("response"))))
                                    if(generation){
                                        flush(request)
                                        val text=if(purpose=="answer")result.opt("text") as? String?:throw AiFault("invalid_response")else ""
                                        if(event!=null)publish(request,"complete",AiData.json("text" to text,"timing" to AiData.obj(result.opt("timing"))))
                                        else request.terminal=true
                                    }
                                    if(active===request)active=null
                                    result
                                }
                            }catch(error:Exception){
                                synchronized(requestGate){
                                    if(request.started&&!request.terminal){
                                        val permitted=!closed&&try{allowed()}catch(_:Exception){false}
                                        if(permitted){
                                            val fault=error as? AiFault
                                            val code=if(request.cancel.isCancelled)"cancelled"else safeCode(fault?.code?:"request_failed")
                                            if(code!="cancelled")flush(request)else request.pending.setLength(0)
                                            val data=AiData.json("code" to code).apply{if(fault?.timing!=null)put("timing",fault.timing)}
                                            publish(request,if(code=="cancelled")"cancelled"else "error",data)
                                        }else{request.terminal=true;request.flush?.cancel(false)}
                                    }
                                }
                                if(request.cancel.isCancelled)throw AiFault("cancelled",(error as? AiFault)?.timing)
                                throw error
                            }finally{synchronized(requestGate){if(active===request)active=null}}
                        }}finally{synchronized(requestGate){if(active===request)active=null}}
                    }}catch(e:RejectedExecutionException){synchronized(requestGate){if(active===request)active=null};throw AiFault("unavailable")}
                }
                "config.get","config.save","config.select","history.load","history.save","history.clear","state.load","state.save"->storageExecutor.execute{
                    finish{when(action){
                        "config.get"->{AiData.keys(body);store().readConfig()}
                        "config.save","config.select"->{
                            val prior=synchronized(requestGate){check(allowed);configurationChanging=true;configurationGeneration++;active?.cancel}
                            prior?.cancel()
                            try{if(action=="config.select")store().selectConfig(body)else store().saveConfig(body)}finally{synchronized(requestGate){configurationChanging=false}}
                        }
                        "state.load"->{AiData.keys(body);store().assistantState()}
                        "state.save"->store().assistantState(body)
                        "history.load"->{AiData.keys(body);store().loadHistory()}
                        "history.save"->store().saveHistory(body)
                        else->{AiData.keys(body);store().clearHistory()}
                    }}
                }
                else->throw AiFault("unsupported")
            }
        }catch(e:AiFault){complete(failure(e.code))}catch(e:RejectedExecutionException){complete(failure("unavailable"))}catch(e:Exception){complete(failure("request_failed"))}
    }
    fun cancelAll(){synchronized(requestGate){active?.takeIf{!it.terminal}?.cancel?.cancel()}}
    override fun close(){
        val pending=synchronized(requestGate){if(closed)return;closed=true;active?.cancel}
        pending?.cancel();http?.close()
        networkExecutor.shutdownNow();eventExecutor.shutdownNow();storageExecutor.shutdown()
    }
    companion object {
        val ACTIONS=listOf("capabilities","config.get","config.save","config.select","models.list","chat.generate","chat.cancel","history.load","history.save","history.clear","state.load","state.save")
        fun safeCode(code:String)=if(code in setOf("unavailable","unsupported","stream_unsupported","invalid_configuration","invalid_native_response","invalid_response","cancelled","unauthorized","rate_limited","model_not_found","endpoint_or_model_not_found","network_error","storage_error","busy","provider_rejected_request","quota_exceeded","provider_unavailable"))code else "request_failed"
        fun failure(code:String):JSONObject=AiData.json("ok" to false,"error" to AiData.json("code" to safeCode(code)))
    }
}
