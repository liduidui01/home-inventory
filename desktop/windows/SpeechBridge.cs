using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;

namespace HomeInventory.Desktop
{
    // The worker owns the audio device. Only control words and the final text
    // cross the process boundary.
    internal sealed class SpeechBridge : IDisposable
    {
        private sealed class Session
        {
            internal Process Process;
            internal bool StopRequested;
            internal bool Cancelled;
        }

        private readonly object gate = new object();
        private Session active;
        private bool disposed;

        internal Task<object> Invoke(string action, Func<bool> allowed)
        {
            if (!allowed()) return Task.FromResult(Error("unavailable"));
            if (action == "start")
            {
                lock (gate)
                {
                    if (disposed) return Task.FromResult(Error("unavailable"));
                    if (active != null) return Task.FromResult(Error("busy"));
                    var session = new Session();
                    active = session;
                    return Task.Run(() => Record(session, allowed));
                }
            }
            if (action == "cancel") Cancel();
            else if (action == "stop")
            {
                lock (gate)
                {
                    if (active != null)
                    {
                        active.StopRequested = true;
                        Stop(active);
                    }
                }
            }
            else return Task.FromResult(Error("unavailable"));
            return Task.FromResult(Text(""));
        }

        private async Task<object> Record(Session session, Func<bool> allowed)
        {
            Process process = null;
            try
            {
                string directory = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "speech");
                var info = new ProcessStartInfo
                {
                    FileName = Path.Combine(directory, "HomeInventory.Speech.exe"),
                    WorkingDirectory = directory,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardInput = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    StandardOutputEncoding = new UTF8Encoding(false)
                };
                lock (gate)
                {
                    if (!allowed() || session.Cancelled || session.StopRequested) return Text("");
                    process = Process.Start(info);
                    session.Process = process;
                    Launcher.AttachSyncProcess(process);
                }
                process.ErrorDataReceived += delegate { };
                process.BeginErrorReadLine();
                var read = process.StandardOutput.ReadLineAsync();
                if (await Task.WhenAny(read, Task.Delay(75000)) != read) return Error("unavailable");
                string line = await read;
                lock (gate)
                {
                    if (session.Cancelled || !allowed()) return Text("");
                }
                if (String.IsNullOrEmpty(line) || line.Length > 12000) return Error("unavailable");
                Dictionary<string, object> payload = AiData.Decode(line);
                string code = AiData.Get(payload, "code") as string;
                if (code == "no_device" || code == "device_lost" || code == "permission" || code == "no_speech") return Error(code);
                if (code != null) return Error("unavailable");
                string result = AiData.Get(payload, "text") as string;
                return result == null ? Error("unavailable") : Text(result);
            }
            catch
            {
                lock (gate) { return session.Cancelled ? Text("") : Error("unavailable"); }
            }
            finally
            {
                lock (gate)
                {
                    if (process != null)
                    {
                        try
                        {
                            if (!process.HasExited)
                            {
                                process.Kill();
                                process.WaitForExit(1000);
                            }
                        }
                        catch { }
                        process.Dispose();
                    }
                    if (active == session) active = null;
                }
            }
        }

        private static object Text(string text) { return SyncJson.Map("text", text); }
        private static object Error(string code) { return SyncJson.Map("code", code); }

        private static void Stop(Session session)
        {
            try
            {
                if (session.Process != null && !session.Process.HasExited)
                {
                    session.Process.StandardInput.WriteLine("stop");
                    session.Process.StandardInput.Flush();
                }
            }
            catch { }
        }

        internal void Cancel()
        {
            lock (gate)
            {
                if (active == null) return;
                active.Cancelled = true;
                Stop(active);
            }
        }

        public void Dispose()
        {
            lock (gate) { disposed = true; Cancel(); }
        }
    }
}
