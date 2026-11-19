package app.homeinventory

import android.webkit.WebView
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.WebViewListener
import com.getcapacitor.annotation.CapacitorPlugin
import java.net.URI
import java.util.concurrent.atomic.AtomicLong

/** Unlike addJavascriptInterface, this transport knows the actual caller frame. */
@CapacitorPlugin(name="HouseholdAi")
class HouseholdAiPlugin:Plugin(){
    private lateinit var engine:AiEngine
    private val generation=AtomicLong()
    @Volatile private var foreground=true
    @Volatile private var destroyed=false
    private var installed=false
    private val deferredReplies=ArrayDeque<()->Unit>()
    private fun deliver(action:()->Unit){if(foreground)action() else deferredReplies.addLast(action)}
    private val navigation=object:WebViewListener(){
        override fun onPageStarted(webView:WebView){deferredReplies.clear();generation.incrementAndGet();if(::engine.isInitialized)engine.cancelAll()}
    }
    override fun load(){
        engine=AiEngine({AiStore(context.applicationContext)})
        bridge.addWebViewListener(navigation)
        if(!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER))return
        try{
            WebViewCompat.addWebMessageListener(bridge.webView,CHANNEL,setOf("https://localhost")){view,message,source,isMainFrame,reply->
                if(!AiOrigin.allowed(source.toString(),isMainFrame,view.url)||destroyed)return@addWebMessageListener
                try{
                    val envelope=AiData.decode(message.data?:return@addWebMessageListener)
                    AiData.keys(envelope,"id","request")
                    val id=AiData.id(envelope.opt("id"));val request=AiData.obj(envelope.opt("request"))
                    AiData.keys(request,"action","body")
                    val action=AiData.text(request.opt("action"),40)
                    if(!foreground&&action!="chat.cancel")return@addWebMessageListener
                    val body=if(request.isNull("body"))org.json.JSONObject()else AiData.obj(request.opt("body"))
                    val page=generation.get()
                    fun currentPage()=!destroyed&&generation.get()==page
                    fun post(payload:org.json.JSONObject){
                        activity.runOnUiThread{
                            if(currentPage()&&AiOrigin.local(view.url))deliver{
                                if(currentPage()&&AiOrigin.local(view.url))try{
                                    reply.postMessage(payload.toString())
                                }catch(_:Exception){}
                            }
                        }
                    }
                    engine.invoke(action,body,::currentPage,event={event->
                        post(AiData.json("id" to id,"event" to event))
                    }){result->post(AiData.json("id" to id,"reply" to result.toString()))}
                }catch(_:Exception){/* Invalid frames/envelopes cannot reach credentials; never log their data. */}
            }
            installed=true
        }catch(_:Exception){/* Keep local inventory usable on an unsupported WebView. */}
    }
    // Capacitor's legacy fallback cannot prove a calling frame. Do not expose a
    // second, weaker route around the source-aware listener above.
    @PluginMethod fun invoke(call:PluginCall){call.resolve(JSObject().put("content",AiEngine.failure("unavailable").toString()))}
    override fun handleOnPause(){
        foreground=false
        // Pause may just be a permission sheet or file picker. Keep same-page replies
        // valid, while the renderer stops only its automatic analysis.
        notifyLifecycle("household-ai-paused")
        super.handleOnPause()
    }
    override fun handleOnResume(){
        foreground=true;super.handleOnResume()
        notifyLifecycle("household-ai-resumed")
        while(deferredReplies.isNotEmpty())deferredReplies.removeFirst().invoke()
    }
    private fun notifyLifecycle(event:String){
        if(installed&&!destroyed&&AiOrigin.local(bridge.webView.url))try{
            bridge.webView.evaluateJavascript("window.dispatchEvent(new Event('$event'))",null)
        }catch(_:Exception){}
    }
    override fun handleOnDestroy(){
        destroyed=true;deferredReplies.clear();generation.incrementAndGet();if(::engine.isInitialized)engine.close()
        bridge.removeWebViewListener(navigation)
        if(installed&&WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER))try{WebViewCompat.removeWebMessageListener(bridge.webView,CHANNEL)}catch(_:Exception){}
        super.handleOnDestroy()
    }
    companion object{const val CHANNEL="householdAiNative"}
}

internal object AiOrigin {
    fun local(url:String?):Boolean=try{val uri=URI(url?:"");uri.scheme=="https"&&uri.host=="localhost"&&uri.rawUserInfo==null&&uri.port in listOf(-1,443)}catch(_:Exception){false}
    fun allowed(source:String?,main:Boolean,current:String?):Boolean=main&&local(source)&&local(current)
}
