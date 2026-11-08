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
    private val navigation=object:WebViewListener(){
        override fun onPageStarted(webView:WebView){generation.incrementAndGet();if(::engine.isInitialized)engine.cancelAll()}
    }
    override fun load(){
        engine=AiEngine({AiStore(context.applicationContext)})
        bridge.addWebViewListener(navigation)
        if(!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER))return
        try{
            WebViewCompat.addWebMessageListener(bridge.webView,CHANNEL,setOf("https://localhost")){view,message,source,isMainFrame,reply->
                if(!AiOrigin.allowed(source.toString(),isMainFrame,view.url)||destroyed||!foreground)return@addWebMessageListener
                try{
                    val envelope=AiData.decode(message.data?:return@addWebMessageListener)
                    AiData.keys(envelope,"id","request")
                    val id=AiData.id(envelope.opt("id"));val request=AiData.obj(envelope.opt("request"))
                    AiData.keys(request,"action","body")
                    val action=AiData.text(request.opt("action"),40)
                    val body=if(request.isNull("body"))org.json.JSONObject()else AiData.obj(request.opt("body"))
                    val page=generation.get()
                    engine.invoke(action,body,{!destroyed&&foreground&&generation.get()==page},event={event->
                        activity.runOnUiThread{
                            if(!destroyed&&foreground&&generation.get()==page&&AiOrigin.local(view.url)){
                                try{reply.postMessage(AiData.json("id" to id,"event" to event).toString())}catch(_:Exception){}
                            }
                        }
                    }){result->
                        activity.runOnUiThread{
                            if(!destroyed&&foreground&&generation.get()==page&&AiOrigin.local(view.url)){
                                try{reply.postMessage(AiData.json("id" to id,"reply" to result.toString()).toString())}catch(_:Exception){}
                            }
                        }
                    }
                }catch(_:Exception){/* Invalid frames/envelopes cannot reach credentials; never log their data. */}
            }
            installed=true
        }catch(_:Exception){/* Keep local inventory usable on an unsupported WebView. */}
    }
    // Capacitor's legacy fallback cannot prove a calling frame. Do not expose a
    // second, weaker route around the source-aware listener above.
    @PluginMethod fun invoke(call:PluginCall){call.resolve(JSObject().put("content",AiEngine.failure("unavailable").toString()))}
    override fun handleOnPause(){
        foreground=false;if(::engine.isInitialized)engine.cancelAll()
        // Pause need not unload the WebView (for example a permission sheet).
        // Resolve the renderer's waiting state without forwarding model data.
        if(installed&&!destroyed)try{bridge.webView.evaluateJavascript("window.dispatchEvent(new Event('household-ai-paused'))",null)}catch(_:Exception){}
        super.handleOnPause()
    }
    override fun handleOnResume(){foreground=true;super.handleOnResume()}
    override fun handleOnDestroy(){
        destroyed=true;generation.incrementAndGet();if(::engine.isInitialized)engine.close()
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
