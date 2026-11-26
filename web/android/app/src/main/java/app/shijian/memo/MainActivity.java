package app.shijian.memo;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.res.Configuration;
import android.database.ContentObserver;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.View;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebView;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.PickVisualMediaRequest;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import com.getcapacitor.BridgeActivity;

public final class MainActivity extends BridgeActivity {
    private static final String COMPOSE = "app.shijian.memo.COMPOSE";
    private boolean shortcutPending;
    private boolean backPending;
    private ValueCallback<Uri[]> photoCallback;
    private final ContentObserver motionObserver = new ContentObserver(new Handler(Looper.getMainLooper())) {
        @Override public void onChange(boolean selfChange) {
            publishPreferences();
        }
    };

    @Override public void onCreate(Bundle savedState) {
        registerPlugin(ShijianPlugin.class);
        super.onCreate(savedState);
        if (getBridge() == null) return;
        installPhotoPicker();
        applySystemBars();
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() {
                onBackRequested();
            }
        });
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (intent == null || !COMPOSE.equals(intent.getAction())) return;
        shortcutPending = true;
        // On recreation, restore the draft without repeating the shortcut.
        intent.setAction(Intent.ACTION_MAIN);
        if (getBridge() != null) getBridge().triggerWindowJSEvent("shijian-shortcut");
    }

    boolean consumeShortcut() {
        boolean pending = shortcutPending;
        shortcutPending = false;
        return pending;
    }

    private void installPhotoPicker() {
        ActivityResultLauncher<PickVisualMediaRequest> picker = registerForActivityResult(
            new ActivityResultContracts.PickMultipleVisualMedia(),
            photos -> {
                ValueCallback<Uri[]> callback = photoCallback;
                photoCallback = null;
                if (callback != null) callback.onReceiveValue(photos.isEmpty() ? null : photos.toArray(new Uri[0]));
            }
        );
        getBridge().getWebView().setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                    FileChooserParams params) {
                if (photoCallback != null) photoCallback.onReceiveValue(null);
                photoCallback = callback;
                try {
                    picker.launch(new PickVisualMediaRequest.Builder()
                        .setMediaType(ActivityResultContracts.PickVisualMedia.ImageOnly.INSTANCE)
                        .build());
                } catch (ActivityNotFoundException unavailable) {
                    photoCallback = null;
                    callback.onReceiveValue(null);
                }
                return true;
            }
        });
    }

    @Override public void onStart() {
        super.onStart();
        getContentResolver().registerContentObserver(
            Settings.Global.getUriFor(Settings.Global.ANIMATOR_DURATION_SCALE), false, motionObserver);
        getContentResolver().registerContentObserver(
            Settings.Global.getUriFor(Settings.Global.TRANSITION_ANIMATION_SCALE), false, motionObserver);
        publishPreferences();
    }

    @Override public void onStop() {
        getContentResolver().unregisterContentObserver(motionObserver);
        super.onStop();
    }

    @Override public void onConfigurationChanged(Configuration configuration) {
        super.onConfigurationChanged(configuration);
        applySystemBars();
        publishPreferences();
    }

    private void applySystemBars() {
        if (getBridge() == null) return;
        boolean dark = isDarkTheme();
        int color = getColor(R.color.window_background);
        View decor = getWindow().getDecorView();
        getWindow().setStatusBarColor(color);
        getWindow().setNavigationBarColor(color);
        WindowCompat.getInsetsController(getWindow(), decor).setAppearanceLightStatusBars(!dark);
        WindowCompat.getInsetsController(getWindow(), decor).setAppearanceLightNavigationBars(!dark);
        getBridge().getWebView().setBackgroundColor(color);
    }

    boolean isDarkTheme() {
        return (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
            == Configuration.UI_MODE_NIGHT_YES;
    }

    boolean reduceMotion() {
        return Settings.Global.getFloat(getContentResolver(), Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f
            || Settings.Global.getFloat(getContentResolver(), Settings.Global.TRANSITION_ANIMATION_SCALE, 1f) == 0f;
    }

    private void publishPreferences() {
        if (getBridge() == null) return;
        getBridge().triggerWindowJSEvent("shijian-preferences");
    }

    void showKeyboard() {
        WebView view = getBridge().getWebView();
        WindowCompat.getInsetsController(getWindow(), view).show(WindowInsetsCompat.Type.ime());
    }

    private void onBackRequested() {
        View decor = getWindow().getDecorView();
        WindowInsetsCompat insets = ViewCompat.getRootWindowInsets(decor);
        if (insets != null && insets.isVisible(WindowInsetsCompat.Type.ime())) {
            WindowCompat.getInsetsController(getWindow(), decor).hide(WindowInsetsCompat.Type.ime());
            return;
        }
        if (backPending) return;
        if (getBridge() == null) {
            moveTaskToBack(true);
            return;
        }
        backPending = true;
        getBridge().getWebView().evaluateJavascript(
            "window.dispatchEvent(new Event('shijian-back', {cancelable: true}))", handled -> {
                backPending = false;
                if (!isFinishing() && !isDestroyed() && !"false".equals(handled)) moveTaskToBack(true);
            }
        );
    }
}
