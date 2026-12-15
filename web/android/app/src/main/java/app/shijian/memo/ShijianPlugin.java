package app.shijian.memo;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

@CapacitorPlugin(name = "Shijian")
public final class ShijianPlugin extends Plugin {
    @PluginMethod public void openWebLink(PluginCall call) {
        Uri uri = Uri.parse(call.getString("url", ""));
        if (!("https".equals(uri.getScheme()) || "http".equals(uri.getScheme())) || uri.getHost() == null) {
            call.reject("网址无效");
            return;
        }
        try {
            getActivity().startActivity(new Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE));
            call.resolve();
        } catch (ActivityNotFoundException | SecurityException error) {
            call.reject("无法打开网页", error);
        }
    }

    @PluginMethod public void consumeShortcut(PluginCall call) {
        MainActivity activity = (MainActivity) getActivity();
        activity.runOnUiThread(() -> call.resolve(new JSObject().put("compose", activity.consumeShortcut())));
    }

    @PluginMethod public void systemPreferences(PluginCall call) {
        MainActivity activity = (MainActivity) getActivity();
        activity.runOnUiThread(() -> call.resolve(new JSObject()
            .put("dark", activity.isDarkTheme())
            .put("reduceMotion", activity.reduceMotion())));
    }

    @PluginMethod public void showKeyboard(PluginCall call) {
        MainActivity activity = (MainActivity) getActivity();
        activity.runOnUiThread(() -> {
            activity.showKeyboard();
            call.resolve();
        });
    }
}
