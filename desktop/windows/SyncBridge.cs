using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Threading;
using System.Threading.Tasks;

namespace HomeInventory.Desktop
{
    /// <summary>Bound only to the local desktop renderer. No LAN admin endpoint exists.</summary>
    public sealed class SyncBridge : IDisposable
    {
        private readonly string root, data;
        private readonly Func<bool> allowed;
        private readonly SemaphoreSlim requests = new SemaphoreSlim(1, 1);
        private readonly SyncPhp php;
        private Process process;
        private string pipeName;
        private Task<string> diagnostics;
        private volatile bool disposed;

        public SyncBridge(string dataDirectory, Func<bool> allowed)
        {
            root = AppDomain.CurrentDomain.BaseDirectory; data = dataDirectory;
            this.allowed = allowed; php = new SyncPhp(root, data);
        }

        public Task<string> Invoke(string json)
        {
            return Task.Run(async delegate
            {
                await requests.WaitAsync();
                try
                {
                    if (disposed || !allowed()) throw new InvalidOperationException("只能从本机应用页面管理设备联动");
                    if (json == null || json.Length > 65536) throw new InvalidDataException("本机联动请求不正确");
                    var request = SyncJson.Decode(json);
                    string action = SyncJson.Text(request, "action");
                    object raw;
                    var body = request.TryGetValue("body", out raw) && raw != null ? SyncJson.Object(raw) : SyncJson.Map();
                    object result;
                    if (action == "start") { Start(); result = Pipe(SyncJson.Map("action", "status")); }
                    else if (action == "stop") { Stop(); result = LocalStatus(); }
                    else if (Running()) result = Pipe(request);
                    else if (action == "status") result = LocalStatus();
                    else if (action == "undo") result = php.Call("undo", body);
                    else if (action == "unbind") result = php.Call("unbind", body);
                    else throw new InvalidOperationException("局域网连接尚未开启，请先开启设备联动");
                    return SyncJson.Encode(SyncJson.Map("ok", true, "data", result));
                }
                catch (Exception error)
                {
                    string message = error is InvalidOperationException || error is InvalidDataException || error is TimeoutException ? error.Message : "同步组件暂时不可用，日常物品管理不受影响，请关闭联动后重试";
                    return SyncJson.Encode(SyncJson.Map("ok", false, "error", message));
                }
                finally { requests.Release(); }
            });
        }
        private bool Running()
        {
            try { return process != null && !process.HasExited; }
            catch (InvalidOperationException) { return false; }
        }
        private object LocalStatus()
        {
            var status = SyncJson.Object(php.Call("status"));
            status["enabled"] = false; status["qr"] = null; status["pending"] = new object[0];
            return status;
        }
        private void Start()
        {
            if (Running()) return;
            if (process != null) { process.Dispose(); process = null; }
            string executable = Path.Combine(root, "HomeInventory.Sync.exe");
            if (!File.Exists(executable)) throw new InvalidOperationException("安装文件缺少同步组件，请重新安装程序；家庭数据会保留");
            pipeName = "HomeInventory-Sync-" + SyncJson.Random(16);
            var parent = Process.GetCurrentProcess();
            var info = new ProcessStartInfo(executable);
            info.Arguments = pipeName + " " + parent.Id + " " + parent.StartTime.ToUniversalTime().Ticks;
            info.WorkingDirectory = root; info.UseShellExecute = false; info.CreateNoWindow = true;
            info.RedirectStandardError = true;
            info.StandardErrorEncoding = SyncJson.Utf8;
            info.EnvironmentVariables["HOME_INVENTORY_DATA"] = data;
            process = Process.Start(info);
            diagnostics = process.StandardError.ReadToEndAsync();
            Launcher.AttachSyncProcess(process);
            // Initialization (including first certificate generation) takes place off the UI thread.
            for (int i = 0; i < 40; i++)
            {
                if (!Running())
                {
                    string message = diagnostics.GetAwaiter().GetResult().Trim();
                    throw new InvalidOperationException(message.Length > 0 && message.Length < 500 ? message : "无法开启局域网组件，请检查网络后重试");
                }
                try { Pipe(SyncJson.Map("action", "status"), 250); return; }
                catch (TimeoutException) { Thread.Sleep(50); }
                catch (IOException) { Thread.Sleep(50); }
            }
            Stop(); throw new TimeoutException("局域网组件启动超时，已停止本次连接；日常应用可以继续使用");
        }
        private object Pipe(Dictionary<string, object> request, int connectTimeout = 2000, int operationTimeout = 95000)
        {
            using (var pipe = new NamedPipeClientStream(".", pipeName, PipeDirection.InOut, PipeOptions.Asynchronous))
            {
                pipe.Connect(connectTimeout);
                var operation = Task.Run(delegate
                {
                    SyncJson.WriteFrame(pipe, request);
                    var result = SyncJson.ReadFrame(pipe);
                    object ok;
                    if (!result.TryGetValue("ok", out ok) || !(ok is bool) || !(bool)ok) throw new InvalidOperationException(SyncJson.Text(result, "error"));
                    return result.ContainsKey("data") ? result["data"] : null;
                });
                if (Task.WhenAny(operation, Task.Delay(operationTimeout)).GetAwaiter().GetResult() != operation) throw new TimeoutException("本机同步处理超时，请刷新检查结果，勿重复覆盖");
                return operation.GetAwaiter().GetResult();
            }
        }
        private void Stop()
        {
            if (Running())
            {
                try { Pipe(SyncJson.Map("action", "stop"), 1000, 1500); }
                catch (Exception) { }
                try { if (!process.WaitForExit(3000)) { process.Kill(); process.WaitForExit(); } }
                catch (InvalidOperationException) { }
            }
            if (process != null) { process.Dispose(); process = null; }
        }
        public void Dispose()
        {
            if (disposed) return;
            disposed = true; Stop();
        }
    }
}
