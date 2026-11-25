package app.homeinventory;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;
import android.os.Bundle;
import android.os.Build;
import android.content.Intent;
import android.content.res.Configuration;
import android.database.ContentObserver;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.WindowManager;
import android.view.View;
import android.webkit.WebView;
import androidx.activity.OnBackPressedCallback;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

public class MainActivity extends BridgeActivity {
    private boolean backRequestPending;
    private boolean dark;
    private final ContentObserver motionSettings = new ContentObserver(new Handler(Looper.getMainLooper())) {
        @Override public void onChange(boolean selfChange) {
            publishSystemTheme();
        }
    };

    private void applySystemTheme() {
        dark = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
            == Configuration.UI_MODE_NIGHT_YES;
        int background = getColor(R.color.household_window_background);
        View decor = getWindow().getDecorView();
        getWindow().setStatusBarColor(background);
        getWindow().setNavigationBarColor(background);
        WindowCompat.getInsetsController(getWindow(), decor).setAppearanceLightStatusBars(!dark);
        WindowCompat.getInsetsController(getWindow(), decor).setAppearanceLightNavigationBars(!dark);
        if (getBridge() != null && getBridge().getWebView() != null) {
            getBridge().getWebView().setBackgroundColor(background);
            publishSystemTheme();
        }
    }

    private void publishSystemTheme() {
        if (getBridge() == null || getBridge().getWebView() == null) return;
        // Read the setting that triggered the observer. ValueAnimator's cache
        // can still hold the previous scale when this callback is delivered.
        boolean reducedMotion = Settings.Global.getFloat(getContentResolver(),
            Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f;
        getBridge().getWebView().evaluateJavascript(
            "(function(d,r){if(window.householdSystemDark===d&&window.householdReduceMotion===r)return;window.householdSystemDark=d;window.householdReduceMotion=r;window.dispatchEvent(new Event('household-theme'))})(" + dark + "," + reducedMotion + ")", null);
    }

    @Override public void onConfigurationChanged(Configuration configuration) {
        super.onConfigurationChanged(configuration);
        applySystemTheme();
    }

    @Override public void onStart() {
        super.onStart();
        getContentResolver().registerContentObserver(
            Settings.Global.getUriFor(Settings.Global.ANIMATOR_DURATION_SCALE), false, motionSettings);
    }

    @Override public void onStop() {
        getContentResolver().unregisterContentObserver(motionSettings);
        super.onStop();
    }

    @Override public void onResume() {
        super.onResume();
        publishSystemTheme();
    }

    private void publishImeVisibility() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return;
        if (getBridge() == null || getBridge().getWebView() == null) return;
        View decor = getWindow().getDecorView();
        WindowInsetsCompat insets = ViewCompat.getRootWindowInsets(decor);
        if (insets == null) return;
        boolean visible = insets.isVisible(WindowInsetsCompat.Type.ime());
        getBridge().getWebView().evaluateJavascript(
            "(function(v){if(window.householdImeVisible===v)return;window.householdImeVisible=v;window.dispatchEvent(new Event('household-ime'))})(" + visible + ")", null);
    }

    private void rememberNotificationRoute(Intent intent) {
        if (intent != null && intent.getBooleanExtra("household_reminder_route", false)) {
            getSharedPreferences("household-local-notifications", MODE_PRIVATE).edit().putString("pending_route", "/reminders").apply();
            intent.removeExtra("household_reminder_route");
            if (getBridge() != null && getBridge().getWebView() != null) getBridge().getWebView().evaluateJavascript("window.dispatchEvent(new Event('household-notification'))", null);
        }
    }
    @Override protected void onNewIntent(Intent intent) { super.onNewIntent(intent); setIntent(intent); rememberNotificationRoute(intent); }
    @Override public void onCreate(Bundle state) {
        registerPlugin(HouseholdPlugin.class);
        registerPlugin(HouseholdAiPlugin.class);
        bridgeBuilder.addWebViewListener(new WebViewListener() {
            @Override public void onPageLoaded(WebView view) { publishSystemTheme(); }
        });
        super.onCreate(state);
        rememberNotificationRoute(getIntent());
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        applySystemTheme();
        // Capacitor 8's built-in SystemBars owns safe-area and IME insets.
        // Observe layout after Capacitor has applied its insets without replacing its listener.
        if (getBridge() != null && getBridge().getWebView() != null) {
            getBridge().getWebView().addOnLayoutChangeListener((view, l, t, r, b, ol, ot, or, ob) -> view.post(this::publishImeVisibility));
        }
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() {
                View decor = getWindow().getDecorView();
                WindowInsetsCompat insets = ViewCompat.getRootWindowInsets(decor);
                if (insets != null && insets.isVisible(WindowInsetsCompat.Type.ime())) {
                    WindowCompat.getInsetsController(getWindow(), decor).hide(WindowInsetsCompat.Type.ime());
                    return;
                }
                if (backRequestPending) return;
                if (getBridge() == null || getBridge().getWebView() == null) { moveTaskToBack(true); return; }
                backRequestPending = true;
                getBridge().getWebView().evaluateJavascript("(function(){var e=new CustomEvent('household-back',{cancelable:true,detail:{action:'fallback'}});window.dispatchEvent(e);return e.defaultPrevented?(e.detail.action==='exit'?'exit':'handled'):'fallback'})()", result -> {
                    backRequestPending = false;
                    if (isFinishing() || isDestroyed()) return;
                    if ("\"handled\"".equals(result)) return;
                    if ("\"exit\"".equals(result)) { moveTaskToBack(true); return; }
                    if (getBridge() == null || getBridge().getWebView() == null) { moveTaskToBack(true); return; }
                    if (getBridge().getWebView().canGoBack()) getBridge().getWebView().goBack();
                    else moveTaskToBack(true);
                });
            }
        });
    }
}
