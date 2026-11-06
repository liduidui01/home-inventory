package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException

/** Owns no household store. Slow AI requests cannot hold the database/sync queue. */
internal class AiEngine(
    private val storeFactory:()->AiStore,
    private val httpFactory:()->AiHttp={AiHttp()}
):AutoCloseable {
    private val storageExecutor=Executors.newSingleThreadExecutor()
    private val networkExecutor=Executors.newSingleThreadExecutor()
    private val requestGate=Any()
    private val servicesGate=Any()
    private var store:AiStore?=null
    @Volatile private var http:AiHttp?=null
    @Volatile private var closed=false
    private var configurationChanging=false
    private var configurationGeneration=0L
    private data class Request(val id:String,val configuration:Long,val cancel:AiCancellation=AiCancellation())
    private var active:Request?=null
    private fun store():AiStore=synchronized(servicesGate){if(closed)throw AiFault("unavailable");store?:storeFactory().also{store=it}}
    private fun http():AiHttp=synchronized(servicesGate){
        if(closed)throw AiFault("unavailable")
        http?:httpFactory().also{if(closed){it.close();throw AiFault("unavailable")};http=it}
    }
    private fun check(allowed:()->Boolean){if(closed)throw AiFault("unavailable");if(!try{allowed()}catch(_:Exception){false})throw AiFault("unauthorized")}

    fun invoke(action:String,body:JSONObject,allowed:()->Boolean,complete:(JSONObject)->Unit){
        fun finish(work:()->Any){
            val result=try{check(allowed);val value=work();check(allowed);AiData.json("ok" to true,"data" to value)}
                catch(e:AiFault){failure(e.code)}catch(e:Exception){failure("request_failed")}
            try{complete(result)}catch(_:Exception){}
        }
        try{
            check(allowed)
            when(action){
                "capabilities"->finish{AiData.keys(body);AiData.json("version" to 1,"actions" to JSONArray(ACTIONS))}
                "chat.cancel"->finish{
                    AiData.keys(body,"request_id");val id=AiData.id(body.opt("request_id"))
                    val cancelled=synchronized(requestGate){active?.takeIf{it.id==id}?.let{it.cancel.cancel();true}?:false}
                    AiData.json("request_id" to id,"cancelled" to cancelled)
                }
                "models.list","chat.generate"->{
                    val generation=action=="chat.generate"
                    AiData.keys(body,*if(generation)arrayOf("profile_id","request_id","request")else arrayOf("profile_id"))
                    val profile=AiData.id(body.opt("profile_id"))
                    val id=if(generation)AiData.id(body.opt("request_id"))else "models_"+java.util.UUID.randomUUID().toString().replace("-","")
                    val request=synchronized(requestGate){
                        check(allowed);if(active!=null||configurationChanging)throw AiFault("busy")
                        Request(id,configurationGeneration).also{active=it}
                    }
                    try{networkExecutor.execute{
                        try{finish{
                            try{
                                val endpoint=store().resolve(profile)
                                synchronized(requestGate){
                                    check(allowed);request.cancel.check()
                                    if(configurationChanging||request.configuration!=configurationGeneration)throw AiFault("cancelled")
                                }
                                val result=if(generation)http().generate(endpoint,request.id,AiData.obj(body.opt("request")),request.cancel)else http().models(endpoint,request.cancel)
                                synchronized(requestGate){request.cancel.check();if(active===request)active=null;result}
                            }finally{synchronized(requestGate){if(active===request)active=null}}
                        }}finally{synchronized(requestGate){if(active===request)active=null}}
                    }}catch(e:RejectedExecutionException){synchronized(requestGate){if(active===request)active=null};throw AiFault("unavailable")}
                }
                "config.get","config.save","history.load","history.save","history.clear"->storageExecutor.execute{
                    finish{when(action){
                        "config.get"->{AiData.keys(body);store().readConfig()}
                        "config.save"->{
                            val prior=synchronized(requestGate){check(allowed);configurationChanging=true;configurationGeneration++;active?.cancel}
                            prior?.cancel()
                            try{store().saveConfig(body)}finally{synchronized(requestGate){configurationChanging=false}}
                        }
                        "history.load"->{AiData.keys(body);store().loadHistory()}
                        "history.save"->store().saveHistory(body)
                        else->{AiData.keys(body);store().clearHistory()}
                    }}
                }
                else->throw AiFault("unsupported")
            }
        }catch(e:AiFault){complete(failure(e.code))}catch(e:RejectedExecutionException){complete(failure("unavailable"))}catch(e:Exception){complete(failure("request_failed"))}
    }
    fun cancelAll(){val pending=synchronized(requestGate){active?.cancel};pending?.cancel()}
    override fun close(){
        val pending=synchronized(requestGate){if(closed)return;closed=true;active?.cancel}
        pending?.cancel();http?.close()
        networkExecutor.shutdownNow();storageExecutor.shutdown()
    }
    companion object {
        val ACTIONS=listOf("capabilities","config.get","config.save","models.list","chat.generate","chat.cancel","history.load","history.save","history.clear")
        fun failure(code:String):JSONObject=AiData.json("ok" to false,"error" to AiData.json("code" to if(code in setOf("unavailable","unsupported","invalid_configuration","invalid_native_response","invalid_response","cancelled","unauthorized","rate_limited","model_not_found","network_error","storage_error","busy"))code else "request_failed"))
    }
}
