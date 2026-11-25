package app.homeinventory

import android.content.Intent
import android.content.pm.ApplicationInfo
import android.graphics.Bitmap
import android.os.Build
import android.os.SystemClock
import android.webkit.WebView
import android.view.MotionEvent
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/** Real shipped WebView assets; the runner freshly installs into its owned synthetic AVD. */
@RunWith(AndroidJUnit4::class)
class HouseholdMobileInstrumentedTest {
    private val instrumentation get() = InstrumentationRegistry.getInstrumentation()
    private lateinit var activity: MainActivity
    private lateinit var webView: WebView

    private fun withApp(requireHome: Boolean = true, shellOverride: String? = null, check: () -> Unit) {
        val context = instrumentation.targetContext
        assertEquals("Use test/android_ai_instrumented.py --stage 9 on the owned AVD only",
            "stage9", InstrumentationRegistry.getArguments().getString("household_owned_avd"))
        assertTrue("Refusing a release application", context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0)
        assertTrue("Refusing a physical device", Build.HARDWARE in listOf("ranchu", "goldfish"))
        activity = instrumentation.startActivitySync(Intent(context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)) as MainActivity
        try {
            instrumentation.runOnMainSync {
                webView = activity.bridge.webView
                val provider = WebView.getCurrentWebViewPackage()
                println("Stage9 System WebView: ${provider?.packageName} ${provider?.versionName}")
            }
            val shell = "window.Capacitor && window.Capacitor.getPlatform && window.Capacitor.getPlatform()==='android' && " +
                "location.hash==='#/home' && !!document.querySelector('.app-shell') && !!document.querySelector('.mobile-bottom-nav')"
            val readiness = shellOverride ?: (shell + if (requireHome) " && !!document.querySelector('.mobile-home #home-search')" else "")
            awaitJs(readiness, 120000)
            if (requireHome) {
                // Behavioral tests require App.onMounted's listener; the diagnosis must observe its absence.
                awaitJs("(()=>{const e=new CustomEvent('household-back',{cancelable:true,detail:{action:'fallback'}});" +
                    "window.dispatchEvent(e);return e.defaultPrevented&&e.detail.action==='exit'})()")
            }
            check()
        } finally {
            instrumentation.runOnMainSync { activity.finish() }
            instrumentation.waitForIdleSync()
        }
    }

    private fun js(expression: String): String {
        val latch = CountDownLatch(1)
        val result = AtomicReference<String>()
        instrumentation.runOnMainSync {
            webView.evaluateJavascript("($expression)") { value -> result.set(value); latch.countDown() }
        }
        assertTrue("WebView did not evaluate the test expression", latch.await(60, TimeUnit.SECONDS))
        return result.get()
    }

    private fun until(timeout: Long = 20000, condition: () -> Boolean): Boolean {
        val deadline = SystemClock.uptimeMillis() + timeout
        while (SystemClock.uptimeMillis() < deadline) {
            if (condition()) return true
            SystemClock.sleep(100)
        }
        return false
    }

    private fun awaitJs(expression: String, timeout: Long = 20000) {
        if (!until(timeout) { js(expression) == "true" }) {
            val diagnostic = js("JSON.stringify({hash:location.hash,ready:document.readyState," +
                "platform:window.Capacitor&&window.Capacitor.getPlatform?window.Capacitor.getPlatform():null," +
                "app:!!document.querySelector('.app-shell'),home:!!document.querySelector('.mobile-home')," +
                "nav:!!document.querySelector('.mobile-bottom-nav,.android-tabs'),text:document.body.innerText.slice(0,200)})")
            fail("WebView condition did not become true: $expression; state=$diagnostic")
        }
    }

    private fun nativeBack() {
        instrumentation.runOnMainSync { activity.onBackPressedDispatcher.onBackPressed() }
    }

    private fun imeVisible(): Boolean {
        var visible = false
        instrumentation.runOnMainSync {
            visible = ViewCompat.getRootWindowInsets(activity.window.decorView)
                ?.isVisible(WindowInsetsCompat.Type.ime()) == true
        }
        return visible
    }

    @Test fun quickItemDraftResumesAfterNativeBack() = withApp(false, "!!document.querySelector('.android-today')") {
        awaitJs("typeof window.householdSystemDark==='boolean' && !!document.documentElement.dataset.systemTheme")
        js("document.querySelector('.android-tabs a[href=\"#/items\"]').click()")
        awaitJs("!!document.querySelector('.android-create-button[aria-label=\"新增物品\"]:not(:disabled)')")
        js("document.querySelector('.android-create-button').click()")
        val field = "document.querySelector('dialog[open] .android-quick-form input[name=name]')"
        awaitJs("!!$field")
        val title = "Native offline fixture ${SystemClock.uptimeMillis()}"
        js("(function(){var f=$field;f.value='$title';f.dispatchEvent(new Event('input',{bubbles:true}));return true})()")
        nativeBack()
        awaitJs("!document.querySelector('dialog[open]') && !document.documentElement.classList.contains('android-sheet-open')")
        js("document.querySelector('.android-create-button').click()")
        awaitJs("$field && $field.value==='$title'")
        js("document.querySelector('dialog[open] button[type=submit]').click()")
        awaitJs("!document.querySelector('dialog[open]') && document.body.innerText.indexOf('$title')>=0", 30000)
    }

    /** Single-method diagnosis only: never emits household rows or changes stored data. */
    @Test fun probeReadinessOnly() = withApp(false) {
        val report = JSONObject()
        val provider = WebView.getCurrentWebViewPackage()
        report.put("webview", JSONObject().put("package", provider?.packageName).put("version", provider?.versionName))
        fun snapshot(): JSONObject = JSONObject(js("(function(){var cap=window.Capacitor||{};" +
            "function text(s){var e=document.querySelector(s);return e?e.textContent.slice(0,500):null}" +
            "var header=(cap.PluginHeaders||[]).filter(function(h){return h.name==='Household'})[0];" +
            "return {route:location.hash,hidden:document.hidden,readyState:document.readyState," +
            "home:!!document.querySelector('.mobile-home'),pageState:text('.page-state'),error:text('.error-panel')," +
            "visualViewport:!!window.visualViewport,viewportAddEvent:window.visualViewport?typeof window.visualViewport.addEventListener:null," +
            "viewportRemoveEvent:window.visualViewport?typeof window.visualViewport.removeEventListener:null," +
            "activeElementMatches:document.activeElement?typeof document.activeElement.matches:null," +
            "windowAddEvent:typeof window.addEventListener," +
            "nativePromise:typeof cap.nativePromise,householdHeader:!!header," +
            "requestHeader:!!header&&(header.methods||[]).some(function(m){return m.name==='request'})}})()"))
        report.put("initial", snapshot())
        js("(function(){window.__mobileReadinessNative={settled:false};var start=Date.now();try{" +
            "window.Capacitor.nativePromise('Household','request',{path:'/state',method:'GET'}).then(function(r){" +
            "var value=null,parsed=false;try{value=JSON.parse(r.content);parsed=true}catch(e){}" +
            "window.__mobileReadinessNative={settled:true,elapsedMs:Date.now()-start,status:r.status," +
            "parseable:parsed,items:!!value&&Array.isArray(value.items),metadata:!!value&&Array.isArray(value.metadata)," +
            "lists:!!value&&Array.isArray(value.lists)}},function(e){window.__mobileReadinessNative={settled:true," +
            "elapsedMs:Date.now()-start,rejected:true,code:String(e.code||'').slice(0,100)," +
            "message:String(e.message||e).slice(0,500)}})}catch(e){window.__mobileReadinessNative={settled:true," +
            "threw:true,message:String(e.message||e).slice(0,500)}}return true})()")
        until(30000) { js("window.__mobileReadinessNative.settled") == "true" }
        report.put("nativeRequest", JSONObject(js("window.__mobileReadinessNative")))
        until(20000) { js("!!document.querySelector('.mobile-home')||!!document.querySelector('.error-panel')") == "true" }
        report.put("beforeRetry", snapshot())
        var focused = false
        instrumentation.runOnMainSync { focused = activity.hasWindowFocus() }
        val retry = focused && js("(function(){var e=document.querySelector('.page-state.error-panel');" +
            "return !document.hidden&&!!e&&e.textContent.indexOf('读取时间较长')!==-1})()") == "true"
        report.put("retried", retry)
        if (retry) {
            js("(function(){document.querySelector('.page-state.error-panel button').click();return true})()")
            until(30000) { js("!!document.querySelector('.mobile-home')") == "true" }
        }
        report.put("after", snapshot())
        File(instrumentation.targetContext.cacheDir, "stage9-readiness-probe.json").writeText(report.toString(2))
        instrumentation.uiAutomation.takeScreenshot()?.let { bitmap ->
            FileOutputStream(File(instrumentation.targetContext.cacheDir, "stage9-readiness-probe.png")).use {
                bitmap.compress(Bitmap.CompressFormat.PNG, 100, it)
            }
            bitmap.recycle()
        }
    }

    @Test fun homeSafeAreaDialogsNavigationAndBackgroundUseRealNativeBack() = withApp {
        // Test actual interactive content against system insets, independent of CSS/native inset ownership.
        val geometry = JSONObject(js("(()=>{const a=document.querySelector('.home-welcome').getBoundingClientRect();" +
            "const b=document.querySelector('.mobile-bottom-nav a').getBoundingClientRect();" +
            "return {top:a.top,bottom:b.bottom,width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth+1}})()"))
        assertFalse("Mobile content must fit the WebView width", geometry.getBoolean("overflow"))
        instrumentation.runOnMainSync {
            val decor = activity.window.decorView
            val insets = ViewCompat.getRootWindowInsets(decor)!!
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            val webPosition = IntArray(2).also { webView.getLocationOnScreen(it) }
            val decorPosition = IntArray(2).also { decor.getLocationOnScreen(it) }
            val scale = webView.width / geometry.getDouble("width")
            assertTrue("Home heading overlaps the status bar/cutout",
                webPosition[1] + geometry.getDouble("top") * scale >= decorPosition[1] + bars.top - 3)
            assertTrue("Bottom navigation overlaps the system navigation area",
                webPosition[1] + geometry.getDouble("bottom") * scale <= decorPosition[1] + decor.height - bars.bottom + 3)
        }

        // Open and dismiss a real Vue Modal without changing household data.
        js("(()=>{document.querySelector('button.mobile-add').click();return true})()")
        awaitJs("document.querySelectorAll('dialog[open]').length===1")
        nativeBack()
        awaitJs("!document.querySelector('dialog[open]') && location.hash==='#/home'")

        // Synthetic dialogs isolate nested cancel/busy behavior without requesting a business mutation.
        js("(()=>{window.__mobileCancel=[];for(const [id,busy] of [['outer',false],['inner',true]]){" +
            "const d=document.createElement('dialog');d.id='instrumented-'+id;d.dataset.busy=String(busy);" +
            "d.innerHTML='<button autofocus>synthetic '+id+'</button>';" +
            "d.addEventListener('cancel',e=>{e.preventDefault();window.__mobileCancel.push(id);" +
            "if(d.dataset.busy!=='true'){d.close();d.remove()}});document.body.append(d);d.showModal()}return true})()")
        nativeBack()
        awaitJs("document.querySelectorAll('dialog[open]').length===2 && window.__mobileCancel.join(',')==='inner'")
        js("(()=>{document.querySelector('#instrumented-inner').dataset.busy='false';return true})()")
        nativeBack()
        awaitJs("!document.querySelector('#instrumented-inner') && !!document.querySelector('#instrumented-outer[open]')")
        nativeBack()
        awaitJs("!document.querySelector('dialog[open]') && window.__mobileCancel.join(',')==='inner,inner,outer'")

        js("(()=>{document.querySelector('.mobile-bottom-nav a[href=\"#/items\"]').click();return true})()")
        awaitJs("location.hash==='#/items' && !!document.querySelector('.inventory-toolbar')")
        nativeBack()
        awaitJs("location.hash==='#/home' && !!document.querySelector('.mobile-home')")

        // A fresh document entering a subpage has no Vue router back entry.
        instrumentation.runOnMainSync {
            val localEntry = webView.url!!.substringBefore('#').substringBefore('?')
            webView.loadUrl(localEntry + "?mobile-instrumented=stage9#/settings")
        }
        awaitJs("location.hash==='#/settings' && history.state && history.state.back===null && " +
            "!!document.querySelector('.android-shell .mobile-back') && " +
            "document.documentElement.classList.contains('android-app') && " +
            "!!document.querySelector('.settings-content') && document.querySelector('.settings-content').getAttribute('aria-busy')==='false' && " +
            "!!document.querySelector('.ai-connection-settings') && document.querySelector('.ai-connection-settings').getAttribute('aria-busy')==='false'")
        nativeBack()
        awaitJs("location.hash==='#/home' && !!document.querySelector('.mobile-home')")
        nativeBack()
        assertTrue("Home back must background the task", until {
            var focused = true
            instrumentation.runOnMainSync { focused = activity.hasWindowFocus() }
            !focused
        })
        assertFalse("Backgrounding must preserve the activity", activity.isFinishing)
        assertEquals("true", js("location.hash==='#/home'"))
    }

    @Test fun visibleImeBackPreservesRouteAndRestoresViewport() = withApp {
        val viewportHeight = "(window.visualViewport?window.visualViewport.height:innerHeight)"
        val height = js(viewportHeight).toDouble()
        js("(()=>{window.__mobileBackEvents=0;window.addEventListener('household-back',()=>window.__mobileBackEvents++);" +
            "return true})()")
        assertTrue("Search must have foreground window focus before requesting IME", until {
            var focused = false
            instrumentation.runOnMainSync { focused = activity.hasWindowFocus() }
            focused
        })
        // WebView needs a trusted touch to establish the served input connection.
        val search = JSONObject(js("(()=>{const r=document.querySelector('#home-search').getBoundingClientRect();" +
            "return {x:r.left+r.width/2,y:r.top+r.height/2,width:innerWidth}})()"))
        var tapX = 0f
        var tapY = 0f
        instrumentation.runOnMainSync {
            val position = IntArray(2).also { webView.getLocationOnScreen(it) }
            val scale = webView.width / search.getDouble("width")
            tapX = (position[0] + search.getDouble("x") * scale).toFloat()
            tapY = (position[1] + search.getDouble("y") * scale).toFloat()
        }
        val downTime = SystemClock.uptimeMillis()
        val down = MotionEvent.obtain(downTime, downTime, MotionEvent.ACTION_DOWN, tapX, tapY, 0)
        val up = MotionEvent.obtain(downTime, downTime + 70, MotionEvent.ACTION_UP, tapX, tapY, 0)
        try {
            instrumentation.sendPointerSync(down)
            SystemClock.sleep(70)
            instrumentation.sendPointerSync(up)
        } finally { down.recycle(); up.recycle() }
        awaitJs("document.activeElement && document.activeElement.id==='home-search'")
        instrumentation.runOnMainSync {
            webView.requestFocus()
            WindowCompat.getInsetsController(activity.window, webView).show(WindowInsetsCompat.Type.ime())
        }
        assumeTrue("AVD has no visible software IME; keyboard case requires an enabled software keyboard",
            until(10000) { imeVisible() })
        awaitJs("$viewportHeight<${height - 60}")
        nativeBack()
        assertTrue("First back must hide the IME", until { !imeVisible() })
        awaitJs("location.hash==='#/home' && window.__mobileBackEvents===0 && " +
            "Math.abs($viewportHeight-$height)<4")
        assertTrue("Hiding IME must preserve the foreground activity", activity.hasWindowFocus())
    }
}
