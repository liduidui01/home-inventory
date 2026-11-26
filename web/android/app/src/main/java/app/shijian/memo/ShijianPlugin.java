package app.shijian.memo;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

@CapacitorPlugin(name = "Shijian")
public final class ShijianPlugin extends Plugin {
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
