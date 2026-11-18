using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

namespace HomeInventory.Desktop
{
    // Owns the local PHP service for either the desktop window or isolated verification mode.
    internal static class Launcher
    {
        private static readonly ManualResetEvent StopRequested = new ManualResetEvent(false);
        private static readonly object JobLock = new object();
        private static readonly object LogLock = new object();
        private static readonly Queue<string> RecentOutput = new Queue<string>();
        private static IntPtr jobHandle = IntPtr.Zero;

        [STAThread]
        private static int Main(string[] args)
        {
            bool noBrowser = false;
            bool checkOnly = false;
            foreach (string argument in args)
            {
                if (argument == "--no-browser") noBrowser = true;
                else if (argument == "--check") checkOnly = true;
                else
                {
                    Console.Error.WriteLine("未知参数：" + argument + "；可用参数：--check、--no-browser");
                    return 2;
                }
            }
            if (checkOnly || noBrowser)
            {
                try
                {
                    Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true });
                    Console.SetError(new StreamWriter(Console.OpenStandardError(), new UTF8Encoding(false)) { AutoFlush = true });
                }
                catch (IOException) { }
            }

            try
            {
                string root = Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory);
                string runtime = Path.Combine(root, "runtime", "php");
                string php = Path.Combine(runtime, "php.exe");
                string ini = Path.Combine(runtime, "php.ini");
                RequireFile(php, "随包附带的 PHP 运行程序");
                RequireFile(ini, "随包附带的 PHP 配置");
                CheckDesktopFiles(root);
                if (checkOnly) return CheckRuntime(php, ini, runtime, Path.Combine(root, "app", "runtime-check.php"));
                if (root.StartsWith("\\\\", StringComparison.Ordinal))
                    throw new InvalidOperationException("请把整个应用文件夹复制到 Windows 本地磁盘后再启动；此便携版不支持从 WSL 或网络共享目录直接运行，以避免数据库文件锁问题。");

                string app = Path.Combine(root, "app");
                string router = Path.Combine(app, "router.php");
                string publicPath = Path.Combine(app, "public");
                RequireFile(router, "应用路由文件");
                RequireFile(Path.Combine(publicPath, "app", "index.html"), "应用页面");
                string configuredData = Environment.GetEnvironmentVariable("HOME_INVENTORY_DATA");
                bool installed = File.Exists(Path.Combine(root, "installed-mode.txt"));
                string data = !String.IsNullOrWhiteSpace(configuredData) ? Path.GetFullPath(configuredData)
                    : installed ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "HomeInventory", "data")
                    : Path.Combine(root, "data");
                if (data.StartsWith("\\\\", StringComparison.Ordinal))
                    throw new InvalidOperationException("请把家庭数据保存在 Windows 本地磁盘，避免网络共享目录的数据库文件锁问题。");
                string stateFile = Path.Combine(data, ".launcher-state");

                using (Mutex instance = new Mutex(false, MutexName(data)))
                using (EventWaitHandle activation = new EventWaitHandle(false, EventResetMode.AutoReset, MutexName(data) + "-activate"))
                {
                    bool ownsMutex;
                    try { ownsMutex = instance.WaitOne(0); }
                    catch (AbandonedMutexException) { ownsMutex = true; }
                    if (!ownsMutex)
                    {
                        string existingUrl;
                        if (!WaitForExisting(stateFile, php, out existingUrl))
                            throw new InvalidOperationException("这份家庭数据已由另一个家中物品窗口打开，但暂时无法连接。请稍候重试，或关闭原窗口后重新打开。");
                        if (noBrowser) Console.WriteLine("应用已在运行：" + existingUrl);
                        if (!noBrowser) activation.Set();
                        return 0;
                    }
                    try
                    {
                        Directory.CreateDirectory(data);
                        return RunServer(php, ini, runtime, router, publicPath, data, stateFile, noBrowser, activation);
                    }
                    finally { instance.ReleaseMutex(); }
                }
            }
            catch (Exception error)
            {
                Console.Error.WriteLine("家中物品启动失败：" + error.Message);
                if (!checkOnly && !noBrowser)
                    try { StartupWindow.ShowFailure(error.Message); }
                    catch { MessageBox.Show(error.Message, "家中物品启动失败", MessageBoxButtons.OK, MessageBoxIcon.Error); }
                return 1;
            }
            finally { CloseJob(); }
        }

        private static int CheckRuntime(string php, string ini, string runtime, string checkPath)
        {
            // No application PHP is loaded and no database or data directory is opened by this check.
            RequireFile(checkPath, "运行环境检查脚本");
            ProcessStartInfo info = PhpInfo(php, ini, runtime);
            info.Arguments += " " + Quote(checkPath);
            using (Process process = new Process())
            {
                process.StartInfo = info;
                process.OutputDataReceived += CaptureOutput;
                process.ErrorDataReceived += CaptureOutput;
                if (!process.Start()) throw new InvalidOperationException("无法启动 PHP 运行环境。");
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();
                if (!process.WaitForExit(15000))
                {
                    KillProcess(process);
                    throw new InvalidOperationException("PHP 运行环境检查超时。");
                }
                process.WaitForExit();
                string output = OutputText();
                if (process.ExitCode != 0 || !Regex.IsMatch(output, "\"status\"\\s*:\\s*\"ok\""))
                    throw new InvalidOperationException("PHP 运行环境不完整。\n" + output);
                Console.WriteLine(output);
                return 0;
            }
        }

        private static int RunServer(string php, string ini, string runtime, string router, string publicPath,
            string data, string stateFile, bool noBrowser, WaitHandle activation)
        {
            int port = FindFreePort();
            string ownerToken;
            using (var random = System.Security.Cryptography.RandomNumberGenerator.Create()) { byte[] bytes = new byte[32]; random.GetBytes(bytes); ownerToken = BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant(); }
            string url = "http://127.0.0.1:" + port + "/assistant";
            ProcessStartInfo info = PhpInfo(php, ini, runtime);
            info.Arguments += " -S 127.0.0.1:" + port + " -t " + Quote(publicPath) + " " + Quote(router);
            info.EnvironmentVariables["HOME_INVENTORY_DATA"] = data;
            info.EnvironmentVariables["HOME_INVENTORY_OWNER_TOKEN"] = ownerToken;
            string ownState = null;
            ConsoleCancelEventHandler cancel = delegate(object sender, ConsoleCancelEventArgs eventArgs)
            {
                eventArgs.Cancel = true;
                StopRequested.Set();
            };
            EventHandler exit = delegate { CloseJob(); };
            if (noBrowser) Console.CancelKeyPress += cancel;
            AppDomain.CurrentDomain.ProcessExit += exit;
            try
            {
                CreateKillJob();
                using (Process process = new Process())
                {
                    process.StartInfo = info;
                    process.OutputDataReceived += CaptureOutput;
                    process.ErrorDataReceived += CaptureOutput;
                    if (!process.Start()) throw new InvalidOperationException("无法启动本机服务。");
                    try
                    {
                        if (!AssignProcessToJobObject(jobHandle, process.Handle))
                            throw new Win32Exception(Marshal.GetLastWin32Error(), "无法为本机服务建立退出清理保护。");
                        process.BeginOutputReadLine();
                        process.BeginErrorReadLine();
                        Func<bool> waitForServer = delegate
                        {
                            DateTime deadline = DateTime.UtcNow.AddSeconds(20);
                            while (!Healthy(port))
                            {
                                if (process.HasExited)
                                {
                                    process.WaitForExit();
                                    throw new InvalidOperationException("本机服务未能启动。\n" + OutputText());
                                }
                                if (StopRequested.WaitOne(100)) return false;
                                if (DateTime.UtcNow > deadline)
                                    throw new InvalidOperationException("等待本机服务启动超时。\n" + OutputText());
                            }
                            return !StopRequested.WaitOne(0);
                        };
                        bool ready = noBrowser ? waitForServer()
                            : StartupWindow.WaitFor(waitForServer, delegate { StopRequested.Set(); });
                        if (!ready) return 0;
                        ownState = process.Id + "\n" + process.StartTime.ToUniversalTime().Ticks + "\n" + port + "\n"
                            + Process.GetCurrentProcess().Id + "\n" + php + "\nowner_token=" + ownerToken + "\n";
                        WriteState(stateFile, ownState);
                        if (!noBrowser)
                        {
                            DesktopWindow.Run(url + "#owner=" + ownerToken, data, activation, delegate { return !process.HasExited; });
                            return 0;
                        }
                        Console.WriteLine("家中物品已启动");
                        Console.WriteLine("应用地址：" + url);
                        Console.WriteLine("数据保存在：" + data);
                        Console.WriteLine("后台验证模式；退出启动器会停止本机服务。");
                        while (!StopRequested.WaitOne(500))
                        {
                            if (process.HasExited)
                            {
                                process.WaitForExit();
                                throw new InvalidOperationException("本机服务意外停止。\n" + OutputText());
                            }
                        }
                        return 0;
                    }
                    finally
                    {
                        CloseJob();
                        KillProcess(process);
                    }
                }
            }
            finally
            {
                if (noBrowser) Console.CancelKeyPress -= cancel;
                AppDomain.CurrentDomain.ProcessExit -= exit;
                if (ownState != null)
                {
                    try { if (File.ReadAllText(stateFile) == ownState) File.Delete(stateFile); }
                    catch (IOException) { }
                    catch (UnauthorizedAccessException) { }
                }
            }
        }

        private static ProcessStartInfo PhpInfo(string php, string ini, string runtime)
        {
            ProcessStartInfo info = new ProcessStartInfo();
            info.FileName = php;
            // The bundled ini uses extension_dir=ext. Keeping the working directory here also works on UNC paths.
            info.Arguments = "-c " + Quote(ini);
            info.WorkingDirectory = runtime;
            info.UseShellExecute = false;
            info.EnvironmentVariables["HOME_INVENTORY_PREVIEW"] = "0";
            info.CreateNoWindow = true;
            info.RedirectStandardOutput = true;
            info.RedirectStandardError = true;
            info.StandardOutputEncoding = Encoding.UTF8;
            info.StandardErrorEncoding = Encoding.UTF8;
            return info;
        }

        private static void RequireFile(string path, string description)
        {
            if (!File.Exists(path)) throw new FileNotFoundException("缺少" + description + "：" + path + "。请完整解压压缩包后再启动。");
        }

        private static void CheckDesktopFiles(string root)
        {
            foreach (string name in new[] {
                "CefSharp.dll", "CefSharp.Core.dll", "CefSharp.Core.Runtime.dll", "CefSharp.WinForms.dll",
                "CefSharp.BrowserSubprocess.exe", "CefSharp.BrowserSubprocess.Core.dll", "libcef.dll",
                "chrome_elf.dll", "icudtl.dat", "resources.pak", "v8_context_snapshot.bin",
                "locales/zh-CN.pak", "locales/en-US.pak"
            }) RequireFile(Path.Combine(root, name.Replace('/', Path.DirectorySeparatorChar)), "桌面运行组件");
        }

        private static string MutexName(string root)
        {
            using (SHA256 hash = SHA256.Create())
                return "Local\\HomeInventory-" + BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(root.TrimEnd('\\', '/').ToUpperInvariant()))).Replace("-", "");
        }

        private static int FindFreePort()
        {
            TcpListener listener = new TcpListener(IPAddress.Loopback, 0);
            try { listener.Start(); return ((IPEndPoint)listener.LocalEndpoint).Port; }
            finally { listener.Stop(); }
        }

        private static bool Healthy(int port)
        {
            try
            {
                HttpWebRequest request = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + "/api/v1/health");
                request.Proxy = null;
                request.Timeout = 700;
                request.ReadWriteTimeout = 700;
                request.AllowAutoRedirect = false;
                using (HttpWebResponse response = (HttpWebResponse)request.GetResponse())
                using (StreamReader reader = new StreamReader(response.GetResponseStream(), Encoding.UTF8))
                {
                    string body = reader.ReadToEnd();
                    return response.StatusCode == HttpStatusCode.OK
                        && Regex.IsMatch(body, "\"status\"\\s*:\\s*\"ok\"")
                        && Regex.IsMatch(body, "\"application\"\\s*:\\s*\"home-inventory\"");
                }
            }
            catch (WebException) { return false; }
            catch (IOException) { return false; }
        }

        private static bool WaitForExisting(string stateFile, string php, out string url)
        {
            DateTime deadline = DateTime.UtcNow.AddSeconds(20);
            url = null;
            while (DateTime.UtcNow < deadline)
            {
                try
                {
                    string[] lines = File.ReadAllLines(stateFile);
                    int pid, port;
                    long ticks;
                    if (lines.Length >= 3 && Int32.TryParse(lines[0], out pid) && Int64.TryParse(lines[1], out ticks)
                        && Int32.TryParse(lines[2], out port) && port > 0 && port <= 65535)
                    {
                        using (Process process = Process.GetProcessById(pid))
                        {
                            string expectedPhp = lines.Length >= 5 ? lines[4] : php;
                            if (!process.HasExited && process.StartTime.ToUniversalTime().Ticks == ticks
                                && String.Equals(Path.GetFullPath(process.MainModule.FileName), expectedPhp, StringComparison.OrdinalIgnoreCase)
                                && Healthy(port))
                            {
                                url = "http://127.0.0.1:" + port + "/assistant";
                                return true;
                            }
                        }
                    }
                }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
                catch (ArgumentException) { }
                catch (InvalidOperationException) { }
                catch (Win32Exception) { }
                if (StopRequested.WaitOne(200)) return false;
            }
            return false;
        }

        private static void WriteState(string path, string content)
        {
            string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                File.WriteAllText(temporary, content, new UTF8Encoding(false));
                if (File.Exists(path)) File.Delete(path);
                File.Move(temporary, path);
            }
            finally { if (File.Exists(temporary)) File.Delete(temporary); }
        }

        private static void CaptureOutput(object sender, DataReceivedEventArgs eventArgs)
        {
            if (String.IsNullOrEmpty(eventArgs.Data)) return;
            lock (LogLock)
            {
                RecentOutput.Enqueue(eventArgs.Data);
                while (RecentOutput.Count > 30) RecentOutput.Dequeue();
            }
        }

        private static string OutputText()
        {
            lock (LogLock) return String.Join(Environment.NewLine, RecentOutput.ToArray());
        }

        private static void KillProcess(Process process)
        {
            try { if (!process.HasExited) { process.Kill(); process.WaitForExit(3000); } }
            catch (InvalidOperationException) { }
            catch (Win32Exception) { }
        }

        // Quote a single argv value according to Windows CommandLineToArgvW / CRT rules.
        private static string Quote(string value)
        {
            StringBuilder quoted = new StringBuilder("\"");
            int slashes = 0;
            foreach (char character in value)
            {
                if (character == '\\') { slashes++; continue; }
                if (character == '\"') quoted.Append('\\', slashes * 2 + 1);
                else quoted.Append('\\', slashes);
                quoted.Append(character);
                slashes = 0;
            }
            quoted.Append('\\', slashes * 2);
            return quoted.Append('"').ToString();
        }

        private static void CreateKillJob()
        {
            lock (JobLock)
            {
                jobHandle = CreateJobObject(IntPtr.Zero, null);
                if (jobHandle == IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error());
                JobObjectExtendedLimitInformation limits = new JobObjectExtendedLimitInformation();
                limits.BasicLimitInformation.LimitFlags = 0x00002000; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                int size = Marshal.SizeOf(typeof(JobObjectExtendedLimitInformation));
                IntPtr buffer = Marshal.AllocHGlobal(size);
                try
                {
                    Marshal.StructureToPtr(limits, buffer, false);
                    if (!SetInformationJobObject(jobHandle, 9, buffer, (uint)size))
                        throw new Win32Exception(Marshal.GetLastWin32Error());
                }
                finally { Marshal.FreeHGlobal(buffer); }
            }
        }

        private static void CloseJob()
        {
            lock (JobLock)
            {
                if (jobHandle == IntPtr.Zero) return;
                CloseHandle(jobHandle);
                jobHandle = IntPtr.Zero;
            }
        }

        internal static void AttachSyncProcess(Process process)
        {
            lock (JobLock)
            {
                if (jobHandle != IntPtr.Zero && !AssignProcessToJobObject(jobHandle, process.Handle))
                {
                    try { process.Kill(); } catch (InvalidOperationException) { }
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                }
            }
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct JobObjectBasicLimitInformation
        {
            public long PerProcessUserTimeLimit;
            public long PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize;
            public UIntPtr MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass;
            public uint SchedulingClass;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct IoCounters
        {
            public ulong ReadOperationCount, WriteOperationCount, OtherOperationCount;
            public ulong ReadTransferCount, WriteTransferCount, OtherTransferCount;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct JobObjectExtendedLimitInformation
        {
            public JobObjectBasicLimitInformation BasicLimitInformation;
            public IoCounters IoInfo;
            public UIntPtr ProcessMemoryLimit, JobMemoryLimit, PeakProcessMemoryUsed, PeakJobMemoryUsed;
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern IntPtr CreateJobObject(IntPtr attributes, string name);
        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool SetInformationJobObject(IntPtr job, int informationClass, IntPtr information, uint length);
        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool CloseHandle(IntPtr handle);
    }
}
