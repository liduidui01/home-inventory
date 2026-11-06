// Test-only host. Compiled beside a disposable package; never shipped to users.
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using CefSharp;
using HomeInventory.Desktop;

internal static class DesktopProbe
{
    private static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    private static int exitCode = 1;

    [STAThread]
    private static int Main(string[] arguments)
    {
        if (arguments.Length != 5 && arguments.Length != 6) return 2;
        string url = arguments[0], data = arguments[1], report = arguments[2];
        string script = File.ReadAllText(arguments[3], Encoding.UTF8), fixture = arguments[4];
        string work = Path.GetDirectoryName(report);
        string backup = Path.Combine(work, "download-backup.json");
        string csv = Path.Combine(work, "download-current.csv");
        bool initialized = false;
        try
        {
            DesktopWindow.InitializeRuntime(data);
            initialized = true;
            using (DesktopWindow window = new DesktopWindow(url, data))
            using (System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer())
            {
                // AI authorization tests deliberately admit a loopback child
                // that product navigation normally blocks. This isolates the
                // native AI frame check; no public/external URL is permitted.
                if (arguments.Length == 6 && arguments[5] == "--ai-frame-probe")
                    window.Browser.RequestHandler = new ProbeFrameNavigation(new Uri(url).Port);
                // Keep the product download handler. This test-only chooser observes
                // its saveDialog=true request and supplies isolated file destinations;
                // it also completes actual CEF file-input requests for XLSX/restore.
                ProbeDialogs dialogs = new ProbeDialogs(backup, csv, fixture);
                window.Browser.DialogHandler = dialogs;
                window.Browser.JavascriptObjectRepository.Register("desktopProbe", new ProbeClicks(window), isAsync: true, options: null);
                bool injecting = false, injected = false;
                DateTime deadline = DateTime.UtcNow.AddSeconds(100);
                timer.Interval = 150;
                timer.Tick += async delegate
                {
                    if (injecting) return;
                    injecting = true;
                    try
                    {
                        if (DateTime.UtcNow > deadline) throw new TimeoutException("Embedded desktop UI probe timed out");
                        if (!window.Browser.IsBrowserInitialized || !window.Browser.CanExecuteJavascriptInMainFrame) return;
                        if (!injected)
                        {
                            JavascriptResponse ready = await window.Browser.EvaluateScriptAsync("!!document.querySelector('#app')");
                            if (!ready.Success || !Object.Equals(ready.Result, true)) return;
                            window.Browser.ExecuteScriptAsync(script);
                            injected = true;
                        }
                        window.Browser.ExecuteScriptAsync("window.__desktopFiles=" + Json.Serialize(new {
                            backup = File.Exists(backup) && new FileInfo(backup).Length > 0,
                            csv = File.Exists(csv) && new FileInfo(csv).Length > 0
                        }) + ";");
                        JavascriptResponse response = await window.Browser.EvaluateScriptAsync("JSON.stringify(window.__desktopResult||null)");
                        if (!response.Success) throw new InvalidOperationException(response.Message);
                        string result = response.Result as string;
                        if (String.IsNullOrEmpty(result) || result == "null") return;
                        Dictionary<string, object> parsed = Json.Deserialize<Dictionary<string, object>>(result);
                        if (!parsed.ContainsKey("done") || !Object.Equals(parsed["done"], true)) return;
                        parsed["dialogs"] = dialogs.Snapshot();
                        parsed["native_size"] = new {
                            clientWidth = window.ClientSize.Width, clientHeight = window.ClientSize.Height,
                            browserWidth = window.Browser.Width, browserHeight = window.Browser.Height,
                            browserVisible = window.Browser.Visible, browserBounds = window.Browser.Bounds.ToString()
                        };
                        // CEF captures only this synthetic page, never the user's desktop.
                        try
                        {
                            using (var developer = window.Browser.GetDevToolsClient())
                            {
                                var image = await developer.Page.CaptureScreenshotAsync();
                                File.WriteAllBytes(Path.Combine(work, "desktop.png"), image.Data);
                            }
                        }
                        catch (Exception screenshotError) { parsed["screenshot_error"] = screenshotError.Message; }
                        File.WriteAllText(report, Json.Serialize(parsed), new UTF8Encoding(false));
                        exitCode = parsed.ContainsKey("error") && !String.IsNullOrEmpty(parsed["error"] as string) ? 1 : 0;
                        timer.Stop();
                        window.Close();
                    }
                    catch (Exception error)
                    {
                        File.WriteAllText(report, Json.Serialize(new {done = true, error = error.ToString(), dialogs = dialogs.Snapshot()}), new UTF8Encoding(false));
                        timer.Stop();
                        window.Close();
                    }
                    finally { injecting = false; }
                };
                window.Shown += delegate { timer.Start(); };
                Application.Run(window);
            }
        }
        catch (Exception error)
        {
            File.WriteAllText(report, Json.Serialize(new {done = true, error = error.ToString()}), new UTF8Encoding(false));
        }
        finally { if (initialized) Cef.Shutdown(); }
        return exitCode;
    }

    public sealed class ProbeClicks
    {
        private readonly DesktopWindow window;
        public ProbeClicks(DesktopWindow window) { this.window = window; }

        public void ClickAt(int x, int y)
        {
            // A second file picker requires a trusted user gesture in Chromium.
            // Send actual host mouse input rather than a synthetic DOM click.
            window.BeginInvoke(new Action(delegate
            {
                window.Browser.Focus();
                IBrowserHost host = window.Browser.GetBrowser().GetHost();
                host.SendMouseMoveEvent(x, y, false, CefEventFlags.None);
                host.SendMouseClickEvent(x, y, MouseButtonType.Left, false, 1, CefEventFlags.None);
                host.SendMouseClickEvent(x, y, MouseButtonType.Left, true, 1, CefEventFlags.None);
            }));
        }
    }

    private sealed class ProbeFrameNavigation : CefSharp.Handler.RequestHandler
    {
        private readonly int port;
        internal ProbeFrameNavigation(int port) { this.port = port; }
        protected override bool OnBeforeBrowse(IWebBrowser chromiumWebBrowser, IBrowser browser,
            IFrame frame, IRequest request, bool userGesture, bool isRedirect)
        {
            Uri uri;
            if (request.Url == "about:blank") return false;
            return !Uri.TryCreate(request.Url, UriKind.Absolute, out uri)
                || uri.Scheme != "http" || !uri.IsLoopback || uri.Port != port;
        }
    }

    private sealed class ProbeDialogs : CefSharp.Handler.DialogHandler
    {
        private readonly string backup, csv, fixture;
        private readonly object gate = new object();
        private readonly List<object> calls = new List<object>();

        public ProbeDialogs(string backup, string csv, string fixture)
        { this.backup = backup; this.csv = csv; this.fixture = fixture; }

        public object[] Snapshot() { lock (gate) return calls.ToArray(); }

        protected override bool OnFileDialog(IWebBrowser chromiumWebBrowser, IBrowser browser,
            CefFileDialogMode mode, string title, string defaultFilePath,
            IReadOnlyCollection<string> acceptFilters, IReadOnlyCollection<string> acceptExtensions,
            IReadOnlyCollection<string> acceptDescriptions, IFileDialogCallback callback)
        {
            string destination;
            if (mode == CefFileDialogMode.Save)
                destination = String.Equals(Path.GetExtension(defaultFilePath), ".csv", StringComparison.OrdinalIgnoreCase) ? csv : backup;
            else
            {
                string filters = String.Join(";", acceptFilters);
                destination = filters.IndexOf("xlsx", StringComparison.OrdinalIgnoreCase) >= 0
                    || filters.IndexOf("spreadsheet", StringComparison.OrdinalIgnoreCase) >= 0 ? fixture : backup;
            }
            lock (gate) calls.Add(new { mode = mode.ToString(), suggested = Path.GetFileName(defaultFilePath), selected = Path.GetFileName(destination) });
            using (callback) { callback.Continue(new List<string> {destination}); }
            return true;
        }
    }
}
