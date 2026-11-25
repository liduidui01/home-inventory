using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using CefSharp;
using CefSharp.WinForms;
using Microsoft.Win32;

namespace HomeInventory.Desktop
{
    /// <summary>A small native window around the existing household application.</summary>
    public sealed class DesktopWindow : Form
    {
        private readonly Uri applicationOrigin;
        private readonly Label loading;
        private readonly StatusStrip status;
        private readonly ToolStripStatusLabel statusText;
        private readonly System.Windows.Forms.Timer activationTimer;
        private readonly System.Windows.Forms.Timer serviceTimer;
        private readonly string windowStatePath;
        private static bool applicationPrepared;
        private volatile bool mainLoadFailed;
        private bool serviceStopped;
        private readonly SyncBridge syncBridge;
        private readonly AiBridge aiBridge;
        private readonly SpeechBridge speechBridge;
        private volatile bool minimized;

        [DllImport("user32.dll")]
        private static extern bool SystemParametersInfo(uint action, uint parameter, [MarshalAs(UnmanagedType.Bool)] out bool value, uint flags);

        internal static bool SystemReducesMotion()
        {
            bool enabled;
            return SystemParametersInfo(0x1042, 0, out enabled, 0) && !enabled;
        }

        internal static bool SystemUsesDarkApps()
        {
            try
            {
                object value = Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 1);
                return value is int && (int)value == 0;
            }
            catch (System.Security.SecurityException) { return false; }
            catch (UnauthorizedAccessException) { return false; }
            catch (IOException) { return false; }
        }

        internal static Color AppBackground(bool dark)
        {
            return dark ? Color.FromArgb(21, 26, 34) : Color.FromArgb(246, 247, 248);
        }

        private void ApplySystemTheme(bool dark)
        {
            BackColor = loading.BackColor = AppBackground(dark);
            loading.ForeColor = status.ForeColor = dark ? Color.FromArgb(143, 186, 255) : Color.FromArgb(21, 93, 195);
            status.BackColor = dark ? Color.FromArgb(32, 39, 51) : Color.FromArgb(240, 243, 246);
            if (Browser != null && Browser.CanExecuteJavascriptInMainFrame && IsApplicationUrl(Browser.Address))
                Browser.ExecuteScriptAsync("window.householdSystemDark=" + (dark ? "true" : "false") + ";window.householdReduceMotion=" + (SystemReducesMotion() ? "true" : "false") + ";window.dispatchEvent(new Event('household-theme'));");
        }

        private void SystemPreferenceChanged(object sender, UserPreferenceChangedEventArgs args)
        {
            Ui(delegate { ApplySystemTheme(SystemUsesDarkApps()); });
        }

        public ChromiumWebBrowser Browser { get; private set; }

        public static Icon LoadApplicationIcon()
        {
            using (Stream resource = typeof(DesktopWindow).Assembly.GetManifestResourceStream("HomeInventory.AppIcon"))
            {
                if (resource == null) return null;
                using (Icon icon = new Icon(resource)) return (Icon)icon.Clone();
            }
        }

        public static void PrepareApplication()
        {
            if (applicationPrepared) return;
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            applicationPrepared = true;
        }

        public static void InitializeRuntime(string dataDirectory)
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string profile = Path.GetFullPath(Path.Combine(dataDirectory, "cef-userdata"));
            Directory.CreateDirectory(profile);
            PrepareApplication();
            // Native sync methods return Task so network/database work never runs
            // on the renderer or WinForms UI thread. CefSharp requires this opt-in
            // before constructing the first ChromiumWebBrowser.
            CefSharpSettings.ConcurrentTaskExecution = true;
            CefSettings settings = new CefSettings();
            settings.BackgroundColor = unchecked((uint)AppBackground(SystemUsesDarkApps()).ToArgb());
            settings.BrowserSubprocessPath = Path.Combine(root, "CefSharp.BrowserSubprocess.exe");
            settings.ResourcesDirPath = root;
            settings.LocalesDirPath = Path.Combine(root, "locales");
            settings.RootCachePath = profile;
            settings.CachePath = Path.Combine(profile, "default");
            settings.PersistSessionCookies = true;
            settings.Locale = "zh-CN";
            settings.AcceptLanguageList = "zh-CN,zh,en-US,en";
            settings.LogSeverity = LogSeverity.Error;
            settings.LogFile = Path.Combine(dataDirectory, "cef.log");
            if (!Cef.Initialize(settings, performDependencyCheck: true, browserProcessHandler: null))
                throw new InvalidOperationException("内置浏览组件未能启动，请确认程序已完整解压到 Windows 本地磁盘。");
        }

        public static void Run(string url, string dataDirectory, WaitHandle activation = null, Func<bool> serviceAlive = null)
        {
            InitializeRuntime(dataDirectory);
            try
            {
                using (DesktopWindow window = new DesktopWindow(url, dataDirectory, activation, serviceAlive))
                    Application.Run(window);
            }
            finally { Cef.Shutdown(); }
        }

        public DesktopWindow(string url, string dataDirectory, WaitHandle activation = null, Func<bool> serviceAlive = null)
        {
            applicationOrigin = new Uri(url, UriKind.Absolute);
            windowStatePath = Path.Combine(dataDirectory, "window-state.txt");
            Text = "家中物品";
            Icon = LoadApplicationIcon();
            Name = "HomeInventoryDesktop";
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(1200, 800);
            MinimumSize = new Size(720, 540);
            AutoScaleMode = AutoScaleMode.Dpi;
            Font = new Font("Microsoft YaHei UI", 9F);

            loading = new Label();
            loading.Text = "正在打开家中物品…";
            loading.TextAlign = ContentAlignment.MiddleCenter;
            loading.Dock = DockStyle.Fill;
            loading.Font = new Font(Font.FontFamily, 12F);
            loading.Padding = new Padding(48);

            status = new StatusStrip();
            status.SizingGrip = false;
            status.Padding = new Padding(12,6,12,6);
            status.Visible = false;
            statusText = new ToolStripStatusLabel();
            statusText.Spring = true;
            statusText.TextAlign = ContentAlignment.MiddleLeft;
            statusText.Padding = new Padding(4);
            status.Items.Add(statusText);

            aiBridge = new AiBridge(dataDirectory);
            speechBridge = new SpeechBridge();
            Resize += delegate
            {
                minimized = WindowState == FormWindowState.Minimized;
                if (minimized) speechBridge.Cancel();
            };
            var aiBrowser = new AiChromiumWebBrowser(url);
            Browser = aiBrowser;
            Browser.Dock = DockStyle.Fill;
            Browser.RequestHandler = new LocalNavigation(this);
            syncBridge = new SyncBridge(dataDirectory, delegate { return !IsDisposed && IsApplicationUrl(Browser.Address); });
            Browser.JavascriptObjectRepository.Register("householdSync", syncBridge, isAsync: true, options: BindingOptions.DefaultBinder);
            Browser.LifeSpanHandler = new ManagedPopups(this);
            Browser.DownloadHandler = new NativeDownloads(this);
            aiBrowser.LocalAiMessage += AiMessageReceived;
            Browser.FrameLoadStart += AiFrameLoadStart;
            Browser.LoadingStateChanged += LoadingStateChanged;
            Browser.LoadError += LoadError;
            Controls.Add(Browser);
            Controls.Add(loading);
            Controls.Add(status);
            ApplySystemTheme(SystemUsesDarkApps());
            SystemEvents.UserPreferenceChanged += SystemPreferenceChanged;
            loading.BringToFront();

            if (activation != null)
            {
                activationTimer = new System.Windows.Forms.Timer();
                activationTimer.Interval = 200;
                activationTimer.Tick += delegate
                {
                    if (!activation.WaitOne(0)) return;
                    if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
                    Show();
                    Activate();
                    BringToFront();
                    SetForegroundWindow(Handle);
                };
                activationTimer.Start();
            }
            if (serviceAlive != null)
            {
                serviceTimer = new System.Windows.Forms.Timer();
                serviceTimer.Interval = 1000;
                serviceTimer.Tick += delegate
                {
                    bool alive;
                    try { alive = serviceAlive(); }
                    catch (InvalidOperationException) { alive = false; }
                    if (alive) return;
                    serviceTimer.Stop();
                    serviceStopped = true;
                    mainLoadFailed = true;
                    Text = "家中物品 · 服务已停止";
                    loading.Text = "本机服务已停止，请关闭窗口后重新打开应用。\n已保存的家庭数据仍保留在本机。";
                    loading.Visible = true;
                    loading.BringToFront();
                    Browser.Enabled = false;
                };
                serviceTimer.Start();
            }
        }

        protected override void OnLoad(EventArgs eventArgs)
        {
            base.OnLoad(eventArgs);
            Rectangle area = Screen.FromPoint(Cursor.Position).WorkingArea;
            int maxWidth = Math.Max(320, area.Width - 32);
            int maxHeight = Math.Max(240, area.Height - 32);
            MinimumSize = new Size(Math.Min(720, maxWidth), Math.Min(540, maxHeight));
            int width = Width, height = Height;
            bool maximized = false;
            try
            {
                string[] saved = File.ReadAllLines(windowStatePath);
                int savedWidth, savedHeight;
                if (saved.Length >= 3 && Int32.TryParse(saved[0], out savedWidth)
                    && Int32.TryParse(saved[1], out savedHeight) && savedWidth >= 400 && savedHeight >= 300)
                {
                    width = savedWidth; height = savedHeight; maximized = saved[2] == "maximized";
                }
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            Size = new Size(Math.Max(MinimumSize.Width, Math.Min(width, maxWidth)),
                Math.Max(MinimumSize.Height, Math.Min(height, maxHeight)));
            StartPosition = FormStartPosition.Manual;
            Location = new Point(area.Left + (area.Width - Width) / 2, area.Top + (area.Height - Height) / 2);
            if (maximized) WindowState = FormWindowState.Maximized;
        }

        protected override void OnFormClosing(FormClosingEventArgs eventArgs)
        {
            base.OnFormClosing(eventArgs);
            if (eventArgs.Cancel) return;
            Rectangle bounds = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
            try
            {
                File.WriteAllLines(windowStatePath, new[] { bounds.Width.ToString(), bounds.Height.ToString(),
                    WindowState == FormWindowState.Maximized ? "maximized" : "normal" });
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        protected override bool ProcessCmdKey(ref Message message, Keys keyData)
        {
            if (keyData == Keys.F5 && !serviceStopped)
            {
                if (Browser.IsBrowserInitialized) Browser.Reload(ignoreCache: true);
                return true;
            }
            return base.ProcessCmdKey(ref message, keyData);
        }

        private void LoadingStateChanged(object sender, LoadingStateChangedEventArgs eventArgs)
        {
            if (eventArgs.IsLoading) { mainLoadFailed = false; return; }
            Ui(delegate
            {
                if (mainLoadFailed || serviceStopped) return;
                ApplySystemTheme(SystemUsesDarkApps());
                loading.Visible = false;
                Browser.Visible = true;
                Browser.Focus();
            });
        }

        private void LoadError(object sender, LoadErrorEventArgs eventArgs)
        {
            // Downloads and replaced navigations normally abort their originating navigation.
            if (eventArgs.ErrorCode == CefErrorCode.Aborted || !eventArgs.Frame.IsMain) return;
            mainLoadFailed = true;
            Ui(delegate
            {
                loading.Text = "页面暂时无法打开。请关闭应用后重新启动。";
                loading.Visible = true;
                loading.BringToFront();
            });
        }

        private bool IsAiFrameAllowed(IFrame frame)
        {
            try { return !IsDisposed && frame != null && frame.IsValid && frame.IsMain && IsApplicationUrl(frame.Url) && IsApplicationUrl(Browser.Address); }
            catch { return false; }
        }
        private long aiNavigationGeneration;
        private bool IsAiFrameAllowed(string identifier, long generation)
        {
            if (System.Threading.Interlocked.Read(ref aiNavigationGeneration) != generation) return false;
            try
            {
                using (IFrame frame = Browser.GetBrowser().GetFrameByIdentifier(identifier))
                    return IsAiFrameAllowed(frame);
            }
            catch { return false; }
        }
        private void AiFrameLoadStart(object sender, FrameLoadStartEventArgs args)
        {
            if (args.Frame.IsMain)
            {
                System.Threading.Interlocked.Increment(ref aiNavigationGeneration);
                aiBridge.CancelAll();
                speechBridge.Cancel();
            }
        }
        private async void AiMessageReceived(object sender, JavascriptMessageReceivedEventArgs args)
        {
            // PostMessage supplies the actual calling frame. A renderer-supplied
            // URL or the main-window address alone cannot authorize subframes.
            IFrame frame = args.Frame;
            if (!IsAiFrameAllowed(frame)) return;
            // Event-owned frame wrappers expire when this callback first yields.
            // Retain only the identifier and reject any intervening navigation.
            string identifier = frame.Identifier;
            long generation = System.Threading.Interlocked.Read(ref aiNavigationGeneration);
            string raw = args.Message as string;
            if (raw == null || raw.Length > AiData.Limit) return;
            try
            {
                var message = AiData.Decode(raw);
                string channel = SyncJson.Text(message, "channel");
                if (channel == "household-speech-v1")
                {
                    AiData.Keys(message, "channel", "id", "action");
                    string speechId = AiData.Id(AiData.Get(message, "id"));
                    string action = AiData.Text(AiData.Get(message, "action"), 8);
                    var response = SyncJson.Object(await speechBridge.Invoke(action,
                        delegate { return !minimized && IsAiFrameAllowed(identifier, generation); }));
                    response["id"] = speechId;
                    PublishLocal(identifier, generation, "household-speech-response", response);
                    return;
                }
                if (channel != "household-ai-v1") return;
                AiData.Keys(message, "channel", "id", "request");
                string id = AiData.Id(AiData.Get(message, "id"));
                string request = AiData.Get(message, "request") as string;
                if (String.IsNullOrEmpty(request) || request.Length > AiData.Limit) return;
                string reply = await aiBridge.Invoke(request, delegate { return IsAiFrameAllowed(identifier, generation); },
                    delegate(object value) { PublishLocal(identifier, generation, "household-ai-response", SyncJson.Map("id", id, "event", value)); });
                PublishLocal(identifier, generation, "household-ai-response", SyncJson.Map("id", id, "reply", reply));
            }
            catch { /* Invalid/unrelated renderer messages never reach local AI storage. */ }
        }

        private void PublishLocal(string identifier, long generation, string eventName, object value)
        {
            if (!IsAiFrameAllowed(identifier, generation)) return;
            try {
                string detail = SyncJson.Encode(value).Replace("\u2028", "\\u2028").Replace("\u2029", "\\u2029");
                using (IFrame current = Browser.GetBrowser().GetFrameByIdentifier(identifier)) {
                    if (!IsAiFrameAllowed(current) || System.Threading.Interlocked.Read(ref aiNavigationGeneration) != generation) return;
                    current.ExecuteJavaScriptAsync("window.dispatchEvent(new CustomEvent('" + eventName + "',{detail:" + detail + "}));");
                }
            } catch { /* Navigation or renderer disposal drops old callbacks. */ }
        }

        private bool IsApplicationUrl(string address)
        {
            Uri uri;
            return Uri.TryCreate(address, UriKind.Absolute, out uri)
                && uri.Scheme == applicationOrigin.Scheme
                && String.Equals(uri.Host, applicationOrigin.Host, StringComparison.OrdinalIgnoreCase)
                && uri.Port == applicationOrigin.Port;
        }

        private bool IsApplicationDownload(string address)
        {
            if (IsApplicationUrl(address)) return true;
            return address != null && address.StartsWith("blob:", StringComparison.OrdinalIgnoreCase)
                && IsApplicationUrl(address.Substring(5));
        }

        private void UserLink(string address, bool userGesture)
        {
            if (!userGesture) return;
            Uri uri;
            if (!Uri.TryCreate(address, UriKind.Absolute, out uri)) return;
            if (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps) return;
            Ui(delegate
            {
                try { Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true }); }
                catch (Exception) { ShowStatus("无法打开链接，请稍后重试。"); }
            });
        }

        private void ShowStatus(string text)
        {
            Ui(delegate { statusText.Text = text; status.Visible = true; });
        }

        private void Ui(Action action)
        {
            if (IsDisposed || Disposing || !IsHandleCreated) return;
            try
            {
                if (InvokeRequired) BeginInvoke(action);
                else action();
            }
            catch (InvalidOperationException) { }
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                SystemEvents.UserPreferenceChanged -= SystemPreferenceChanged;
                if (activationTimer != null) activationTimer.Dispose();
                if (serviceTimer != null) serviceTimer.Dispose();
                if (aiBridge != null) aiBridge.Dispose();
                if (speechBridge != null) speechBridge.Dispose();
                if (syncBridge != null) syncBridge.Dispose();
                if (Browser != null)
                {
                    ((AiChromiumWebBrowser)Browser).LocalAiMessage -= AiMessageReceived;
                    Browser.FrameLoadStart -= AiFrameLoadStart;
                    Browser.LoadingStateChanged -= LoadingStateChanged;
                    Browser.LoadError -= LoadError;
                    Browser.Dispose();
                }
            }
            base.Dispose(disposing);
        }

        private sealed class LocalNavigation : CefSharp.Handler.RequestHandler
        {
            private readonly DesktopWindow owner;
            public LocalNavigation(DesktopWindow owner) { this.owner = owner; }

            protected override bool OnBeforeBrowse(IWebBrowser chromiumWebBrowser, IBrowser browser,
                IFrame frame, IRequest request, bool userGesture, bool isRedirect)
            {
                if (request.Url == "about:blank" || owner.IsApplicationDownload(request.Url)) return false;
                owner.UserLink(request.Url, userGesture);
                return true;
            }
        }

        private sealed class ManagedPopups : CefSharp.Handler.LifeSpanHandler
        {
            private readonly DesktopWindow owner;
            public ManagedPopups(DesktopWindow owner) { this.owner = owner; }

            protected override bool OnBeforePopup(IWebBrowser chromiumWebBrowser, IBrowser browser,
                IFrame frame, string targetUrl, string targetFrameName, WindowOpenDisposition targetDisposition,
                bool userGesture, IPopupFeatures popupFeatures, IWindowInfo windowInfo,
                IBrowserSettings browserSettings, ref bool noJavascriptAccess, out IWebBrowser newBrowser)
            {
                newBrowser = null;
                if (owner.IsApplicationUrl(targetUrl)) owner.Ui(delegate { owner.Browser.Load(targetUrl); });
                else owner.UserLink(targetUrl, userGesture);
                return true;
            }
        }

        private sealed class NativeDownloads : CefSharp.Handler.DownloadHandler
        {
            private readonly DesktopWindow owner;
            public NativeDownloads(DesktopWindow owner) { this.owner = owner; }

            protected override bool CanDownload(IWebBrowser chromiumWebBrowser, IBrowser browser,
                string url, string requestMethod)
            {
                return owner.IsApplicationDownload(url);
            }

            protected override bool OnBeforeDownload(IWebBrowser chromiumWebBrowser, IBrowser browser,
                DownloadItem downloadItem, IBeforeDownloadCallback callback)
            {
                string name = Path.GetFileName(downloadItem.SuggestedFileName);
                if (String.IsNullOrWhiteSpace(name)) name = "家庭数据备份.json";
                string directory = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
                string suggestedPath = Path.Combine(directory, name);
                owner.ShowStatus("请选择文件保存位置。");
                using (callback)
                {
                    if (!callback.IsDisposed) callback.Continue(suggestedPath, showDialog: true);
                }
                return true;
            }

            protected override void OnDownloadUpdated(IWebBrowser chromiumWebBrowser, IBrowser browser,
                DownloadItem downloadItem, IDownloadItemCallback callback)
            {
                if (downloadItem.IsComplete) owner.ShowStatus("已保存：" + Path.GetFileName(downloadItem.FullPath));
                else if (downloadItem.IsCancelled) owner.ShowStatus("已取消保存。");
                else if (downloadItem.IsInterrupted) owner.ShowStatus("文件未能保存，请重新导出。");
            }
        }

        [DllImport("user32.dll")]
        private static extern bool SetForegroundWindow(IntPtr window);
    }

    // The pinned CefSharp version queues JavascriptMessageReceived on a worker
    // after its event-owned frame has been disposed. Capture the real caller in
    // the native callback instead; all other browser behavior stays inherited.
    internal sealed class AiChromiumWebBrowser : ChromiumWebBrowser, CefSharp.Internals.IWebBrowserInternal
    {
        internal event EventHandler<JavascriptMessageReceivedEventArgs> LocalAiMessage;
        internal AiChromiumWebBrowser(string url) : base(url) { }
        void CefSharp.Internals.IWebBrowserInternal.SetJavascriptMessageReceived(JavascriptMessageReceivedEventArgs args)
        {
            var handler = LocalAiMessage;
            if (handler != null) handler(this, args);
        }
    }
}
