package app.homeinventory;

import com.getcapacitor.BridgeActivity;
import android.os.Bundle;
import android.content.Intent;
import android.graphics.Color;
import android.view.WindowManager;
import android.view.View;
import androidx.activity.OnBackPressedCallback;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;

public class MainActivity extends BridgeActivity {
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
        super.onCreate(state);
        rememberNotificationRoute(getIntent());
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        getWindow().setStatusBarColor(Color.rgb(246,245,241));
        getWindow().setNavigationBarColor(Color.rgb(246,245,241));
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        View content = findViewById(android.R.id.content);
        ViewCompat.setOnApplyWindowInsetsListener(content, (view, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return insets;
        });
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() {
                if (getBridge() == null || getBridge().getWebView() == null) { moveTaskToBack(true); return; }
                getBridge().getWebView().evaluateJavascript("(function(){var ds=document.querySelectorAll('dialog[open]');var d=ds[ds.length-1];if(d){d.dispatchEvent(new Event('cancel',{cancelable:true}));return 'dialog'}return 'page'})()", result -> {
                    if ("\"dialog\"".equals(result)) return;
                    if (getBridge().getWebView().canGoBack()) getBridge().getWebView().goBack();
                    else moveTaskToBack(true);
                });
            }
        });
    }
}
