using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.AccessControl;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Security.Principal;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

namespace HomeInventory.Desktop
{
    internal sealed class SyncHost : IDisposable
    {
        private readonly object gate = new object();
        private readonly SyncPhp php;
        private readonly string local;
        private readonly string computerId;
        private readonly string computerName = Environment.MachineName;
        private readonly X509Certificate2 certificate;
        private readonly List<TcpListener> listeners = new List<TcpListener>();
        private readonly SemaphoreSlim clients = new SemaphoreSlim(4, 4);
        private readonly CancellationTokenSource stopping = new CancellationTokenSource();
        private readonly List<IPAddress> addresses;
        private Pending pending;
        private string nonce;
        private long nonceExpiry;
        private readonly int port;
        private volatile bool disposed;

        private sealed class Pending
        {
            internal readonly string Id = SyncJson.Random(16);
            internal readonly ManualResetEventSlim Done = new ManualResetEventSlim(false);
            internal string Kind, Name, DeviceId, Secret, Revision, TransferId;
            internal string InvitationToken;
            internal int MemberId;
            internal object Snapshot, Result;
            internal int Items;
            internal string Error;
            internal int Finished;
            internal object Summary() { return SyncJson.Map("id", Id, "kind", Kind, "name", Name, "items", Items, "member_id", MemberId); }
        }

        private SyncHost(string root, string data)
        {
            php = new SyncPhp(root, data);
            local = Path.Combine(data, ".sync"); Directory.CreateDirectory(local);
            addresses = PrivateAddresses();
            if (addresses.Count == 0) throw new InvalidOperationException("没有可用的局域网地址，请连接家庭 Wi-Fi 或有线网络后重试");
            var identity = LoadIdentity();
            computerId = SyncJson.Text(identity, "id");
            byte[] pfx = Convert.FromBase64String(SyncJson.Text(identity, "pfx"));
            // Framework SChannel needs a per-user private-key container. Without
            // PersistKeySet, disposing the imported certificate deletes that container.
            certificate = new X509Certificate2(pfx, "", X509KeyStorageFlags.UserKeySet);
            try
            {
                int previous;
                string savedPort = Path.Combine(local, "port.txt");
                int preferred = File.Exists(savedPort) && Int32.TryParse(File.ReadAllText(savedPort), out previous) && previous >= 1024 && previous <= 65535 ? previous : 48673;
                port = Bind(preferred);
                File.WriteAllText(savedPort, port.ToString());
                RefreshQr();
                foreach (var listener in listeners) { var item = listener; Task.Run(() => Accept(item)); }
            }
            catch { Dispose(); throw; }
        }

        private Dictionary<string, object> LoadIdentity()
        {
            string path = Path.Combine(local, "identity.bin");
            if (File.Exists(path)) return SyncJson.Decode(SyncJson.Utf8.GetString(ProtectedData.Unprotect(File.ReadAllBytes(path), null, DataProtectionScope.CurrentUser)));
            byte[] pfx;
            using (var rsa = RSA.Create(2048))
            {
                var request = new CertificateRequest("CN=HomeInventory Local Sync", rsa, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
                request.CertificateExtensions.Add(new X509BasicConstraintsExtension(false, false, 0, true));
                request.CertificateExtensions.Add(new X509KeyUsageExtension(X509KeyUsageFlags.DigitalSignature | X509KeyUsageFlags.KeyEncipherment, true));
                using (var created = request.CreateSelfSigned(DateTimeOffset.UtcNow.AddDays(-1), DateTimeOffset.UtcNow.AddYears(10))) pfx = created.Export(X509ContentType.Pfx, "");
            }
            var identity = SyncJson.Map("id", SyncJson.Random(16), "pfx", Convert.ToBase64String(pfx));
            byte[] protectedBytes = ProtectedData.Protect(SyncJson.Utf8.GetBytes(SyncJson.Encode(identity)), null, DataProtectionScope.CurrentUser);
            string temporary = path + ".new";
            File.WriteAllBytes(temporary, protectedBytes); File.Move(temporary, path);
            return identity;
        }

        private static bool IsPrivate(IPAddress address)
        {
            if (address.AddressFamily != AddressFamily.InterNetwork) return false;
            byte[] b = address.GetAddressBytes();
            return b[0] == 10 || (b[0] == 172 && b[1] >= 16 && b[1] <= 31) || (b[0] == 192 && b[1] == 168);
        }
        private static List<IPAddress> PrivateAddresses()
        {
            var result = new List<IPAddress>();
            var adapters = new List<NetworkInterface>(NetworkInterface.GetAllNetworkInterfaces());
            adapters.Sort(delegate(NetworkInterface first, NetworkInterface second) { return HasGateway(second).CompareTo(HasGateway(first)); });
            foreach (var adapter in adapters)
            {
                if (adapter.OperationalStatus != OperationalStatus.Up || adapter.NetworkInterfaceType == NetworkInterfaceType.Loopback || adapter.NetworkInterfaceType == NetworkInterfaceType.Tunnel) continue;
                foreach (var entry in adapter.GetIPProperties().UnicastAddresses)
                    if (IsPrivate(entry.Address) && !result.Contains(entry.Address)) result.Add(entry.Address);
            }
            return result;
        }
        private static int HasGateway(NetworkInterface adapter)
        {
            foreach (var gateway in adapter.GetIPProperties().GatewayAddresses)
                if (gateway.Address.AddressFamily == AddressFamily.InterNetwork && !gateway.Address.Equals(IPAddress.Any)) return 1;
            return 0;
        }
        private int Bind(int preferred)
        {
            for (int attempt = 0; attempt < 20; attempt++)
            {
                int candidate = attempt == 0 ? preferred : 49152 + (BitConverter.ToUInt16(RandomBytes(2), 0) % 16000);
                try
                {
                    foreach (var address in addresses) { var listener = new TcpListener(address, candidate); listener.Start(8); listeners.Add(listener); }
                    return candidate;
                }
                catch (SocketException) { foreach (var listener in listeners) listener.Stop(); listeners.Clear(); }
            }
            throw new InvalidOperationException("无法开启局域网端口，请检查网络或防火墙后重试");
        }
        private static byte[] RandomBytes(int count) { byte[] bytes = new byte[count]; using (var random = RandomNumberGenerator.Create()) random.GetBytes(bytes); return bytes; }
        private object RefreshQr()
        {
            lock (gate) { nonce = SyncJson.Random(32); nonceExpiry = DateTimeOffset.UtcNow.ToUnixTimeSeconds() + 120; }
            return Status();
        }
        private string Qr()
        {
            var ips = new List<string>(); foreach (var address in addresses) ips.Add(address.ToString());
            return SyncJson.Encode(SyncJson.Map("format", "home-inventory-pair", "version", 1, "host", ips[0], "addresses", ips.ToArray(), "port", port, "computer_id", computerId, "name", computerName, "fingerprint", SyncJson.Hash(certificate.RawData), "nonce", nonce, "expires_at", nonceExpiry));
        }
        private object Status()
        {
            var status = SyncJson.Object(php.Call("status"));
            lock (gate)
            {
                status["enabled"] = !disposed; status["qr"] = Qr();
                status["pending"] = pending != null && pending.Finished == 0 ? new object[] { pending.Summary() } : new object[0];
            }
            return status;
        }
        private async Task Accept(TcpListener listener)
        {
            while (!disposed)
            {
                TcpClient client;
                try { client = await listener.AcceptTcpClientAsync(); }
                catch (ObjectDisposedException) { return; }
                catch (SocketException) { if (disposed) return; continue; }
                if (!IsPrivate(((IPEndPoint)client.Client.RemoteEndPoint).Address) || !clients.Wait(0)) { client.Dispose(); continue; }
                Task.Run(delegate { try { Handle(client); } finally { client.Dispose(); clients.Release(); } });
            }
        }
        private void Handle(TcpClient client)
        {
            client.ReceiveTimeout = 15000; client.SendTimeout = 15000;
            int receiving = 0;
            // Bound the entire handshake/frame, including a peer trickling bytes.
            using (var receiveDeadline = new Timer(delegate { if (Interlocked.CompareExchange(ref receiving, 2, 0) == 0) client.Close(); }, null, 30000, Timeout.Infinite))
            using (var tls = new SslStream(client.GetStream(), false))
            {
                tls.ReadTimeout = 15000; tls.WriteTimeout = 15000;
                try
                {
                    tls.AuthenticateAsServer(certificate, false, SslProtocols.Tls12, false);
                    var request = SyncJson.ReadFrame(tls);
                    if (Interlocked.CompareExchange(ref receiving, 1, 0) != 0) throw new TimeoutException("接收同步数据超时，本次申请未执行");
                    receiveDeadline.Change(Timeout.Infinite, Timeout.Infinite);
                    if (SyncJson.Number(request, "v") != 1 || !Regex.IsMatch(SyncJson.Text(request, "id"), "^[a-f0-9]{32}$")) throw new InvalidDataException("同步协议版本或请求编号不正确");
                    object result = Operation(request);
                    SyncJson.WriteFrame(tls, SyncJson.Map("ok", true, "data", result));
                }
                catch (Exception error)
                {
                    try { SyncJson.WriteFrame(tls, SyncJson.Map("ok", false, "error", PublicError(error))); } catch (Exception) { }
                }
            }
        }
        private static string PublicError(Exception error)
        {
            if (error is InvalidOperationException || error is InvalidDataException || error is TimeoutException) return error.Message;
            return "连接或传输失败，未完整收到的数据不会覆盖本机，请检查网络后重试";
        }
        private object Operation(Dictionary<string, object> request)
        {
            string op = SyncJson.Text(request, "op");
            object raw;
            var body = request.TryGetValue("body", out raw) ? SyncJson.Object(raw) : SyncJson.Map();
            string deviceId = SyncJson.Text(request, "device");
            if (!Regex.IsMatch(deviceId, "^[a-f0-9]{32}$")) throw new InvalidDataException("设备标识不正确");
            if (op == "pair") return Pair(deviceId, body);
            var credentials = SyncJson.Map("id", deviceId, "secret", SyncJson.Text(request, "secret"));
            var device = SyncJson.Object(php.Call("authenticate", credentials));
            if (op == "capabilities") return SyncJson.Map("snapshot_versions", new int[] { 1, 2, 3, 4 }, "schema", 4, "app_version", "1.11.0", "max_frame", SyncJson.Limit);
            // Whole snapshots contain fields unknown to previous releases. Never
            // send one to a client which might discard reminders or photographs.
            if (op == "pull" && SyncJson.Number(body, "snapshot_version") != 4) throw new InvalidDataException("家庭数据格式已更新，请将电脑和安卓均升级到 v1.6.0 后再同步");
            if (op == "pull") return SyncJson.Map("snapshot", php.Call("snapshot", SyncJson.Map("device_auth", credentials)), "source", computerName);
            if (op == "unbind") return php.Call("unbind", SyncJson.Map("id", deviceId, "device_auth", credentials));
            if (op == "status")
            {
                string id = SyncJson.Text(body, "transfer_id"); ValidateTransferId(id);
                object result = php.Call("result", SyncJson.Map("transfer_id", id));
                if (result != null) return SyncJson.Map("state", "applied", "result", result);
                lock (gate) return SyncJson.Map("state", pending != null && pending.TransferId == id && pending.DeviceId == deviceId && pending.Finished == 0 ? "pending" : "unknown");
            }
            if (op == "push")
            {
                string transferId = SyncJson.Text(body, "transfer_id"); ValidateTransferId(transferId);
                // Return the committed receipt without ever creating another recovery point.
                object previous = php.Call("result", SyncJson.Map("transfer_id", transferId));
                var snapshot = SyncJson.Object(body.ContainsKey("snapshot") ? body["snapshot"] : null);
                if (SyncJson.Number(snapshot, "version") != 4) throw new InvalidDataException("家庭数据格式已更新，请将电脑和安卓均升级到 v1.6.0 后再同步");
                if (previous != null) return php.Call("apply", SyncJson.Map("snapshot", snapshot, "transfer_id", transferId, "expected_revision", new string('0', 64), "source", SyncJson.Text(device, "name"), "device_auth", credentials));
                var validation = SyncJson.Object(php.Call("validate", SyncJson.Map("snapshot", snapshot)));
                var p = new Pending { Kind = "upload", Name = SyncJson.Text(device, "name"), DeviceId = deviceId, Secret = SyncJson.Text(request, "secret"), Snapshot = snapshot, Items = SyncJson.Number(validation, "items"), TransferId = transferId, Revision = SyncJson.Text(SyncJson.Object(php.Call("status")), "revision") };
                return AwaitApproval(p);
            }
            throw new InvalidDataException("不支持的同步操作");
        }
        private static void ValidateTransferId(string id) { if (!Regex.IsMatch(id, "^[a-f0-9]{32}$")) throw new InvalidDataException("传输编号不正确"); }
        private object Pair(string deviceId, Dictionary<string, object> body)
        {
            string name = SyncJson.Text(body, "name").Trim();
            if (name.Length == 0 || SyncJson.Utf8.GetByteCount(name) > 300) throw new InvalidDataException("请填写简短的手机名称");
            int memberId = 0; string invitationToken = null;
            if (body.ContainsKey("invitation_token"))
            {
                invitationToken = SyncJson.Text(body, "invitation_token");
                if (!Regex.IsMatch(invitationToken, "^[a-f0-9]{48}$")) throw new InvalidDataException("邀请链接不正确或已失效");
                var invitation = SyncJson.Object(php.Call("invitation", SyncJson.Map("token", invitationToken)));
                memberId = SyncJson.Number(invitation, "member_id");
            }
            lock (gate)
            {
                if (nonceExpiry < DateTimeOffset.UtcNow.ToUnixTimeSeconds() || nonce != SyncJson.Text(body, "nonce")) throw new InvalidOperationException("二维码已失效，请在电脑刷新后重新扫码");
                if (pending != null && pending.Finished == 0) throw new InvalidOperationException("电脑正在处理另一份申请，请稍后重试");
                nonce = SyncJson.Random(32); nonceExpiry = 0;
            }
            return AwaitApproval(new Pending { Kind = "pair", Name = name, DeviceId = deviceId, Secret = SyncJson.Random(32), MemberId = memberId, InvitationToken = invitationToken });
        }
        private object AwaitApproval(Pending proposal)
        {
            lock (gate)
            {
                if (disposed) throw new InvalidOperationException("电脑已关闭设备联动");
                if (pending != null && pending.Finished == 0) throw new InvalidOperationException("电脑正在处理另一份申请，请稍后重试");
                pending = proposal;
            }
            bool signaled = proposal.Done.Wait(120000, stopping.Token);
            if (!signaled && Interlocked.CompareExchange(ref proposal.Finished, 2, 0) == 0) proposal.Error = "电脑确认已超时，本次申请未执行，请重新发起";
            // If confirmation started before the deadline, let its transaction finish.
            if (proposal.Finished == 1) proposal.Done.Wait(stopping.Token);
            lock (gate) { if (pending == proposal) pending = null; }
            if (proposal.Error != null) throw new InvalidOperationException(proposal.Error);
            return proposal.Result;
        }
        private object Control(Dictionary<string, object> request)
        {
            string action = SyncJson.Text(request, "action");
            object raw;
            var body = request.TryGetValue("body", out raw) && raw != null ? SyncJson.Object(raw) : SyncJson.Map();
            if (action == "status") return Status();
            if (action == "refreshQr") return RefreshQr();
            if (action == "invitationQr")
            {
                string token = SyncJson.Text(body, "token");
                php.Call("invitation", SyncJson.Map("token", token));
                RefreshQr();
                Dictionary<string, object> qr;
                lock (gate) { qr = SyncJson.Decode(Qr()); }
                qr["invitation_token"] = token;
                return SyncJson.Map("qr", SyncJson.Encode(qr));
            }
            if (action == "unbind") return php.Call("unbind", body);
            if (action == "undo") return php.Call("undo", body);
            if (action == "stop") { Dispose(); return SyncJson.Map("enabled", false); }
            if (action != "approve" && action != "reject") throw new InvalidDataException("不支持的本机联动操作");
            Pending proposal;
            lock (gate)
            {
                proposal = pending;
                if (proposal == null || proposal.Id != SyncJson.Text(body, "id") || Interlocked.CompareExchange(ref proposal.Finished, 1, 0) != 0) throw new InvalidOperationException("申请已过期或已经处理，请刷新状态");
            }
            try
            {
                if (action == "reject") { proposal.Error = "电脑拒绝了这次申请，原有数据保留"; return SyncJson.Map("rejected", true); }
                if (proposal.Kind == "pair")
                {
                    var approval = SyncJson.Map("id", proposal.DeviceId, "secret", proposal.Secret, "name", proposal.Name, "member_id", proposal.MemberId != 0 ? proposal.MemberId : SyncJson.Number(body, "member_id"));
                    if (proposal.InvitationToken != null) approval["invitation_token"] = proposal.InvitationToken;
                    var device = SyncJson.Object(php.Call("approveDevice", approval));
                    proposal.Result = SyncJson.Map("computer_id", computerId, "name", computerName, "device_id", proposal.DeviceId, "secret", proposal.Secret, "member_id", device["member_id"], "member_name", device["member_name"], "snapshot_versions", new int[] { 1, 2, 3, 4 });
                }
                else
                {
                    proposal.Result = php.Call("apply", SyncJson.Map("snapshot", proposal.Snapshot, "transfer_id", proposal.TransferId, "expected_revision", proposal.Revision, "source", proposal.Name, "device_auth", SyncJson.Map("id", proposal.DeviceId, "secret", proposal.Secret)));
                }
                return SyncJson.Map("approved", true);
            }
            catch (Exception error) { proposal.Error = PublicError(error); throw; }
            finally { Interlocked.Exchange(ref proposal.Finished, 2); proposal.Done.Set(); }
        }
        private void PipeLoop(string pipeName)
        {
            var security = new PipeSecurity();
            security.SetAccessRuleProtection(true, false);
            security.AddAccessRule(new PipeAccessRule(WindowsIdentity.GetCurrent().User, PipeAccessRights.FullControl, AccessControlType.Allow));
            while (!disposed)
            {
                using (var pipe = new NamedPipeServerStream(pipeName, PipeDirection.InOut, 1, PipeTransmissionMode.Byte, PipeOptions.Asynchronous, 65536, 65536, security))
                {
                    var wait = pipe.BeginWaitForConnection(null, null);
                    while (!wait.AsyncWaitHandle.WaitOne(250)) if (disposed) return;
                    try
                    {
                        pipe.EndWaitForConnection(wait);
                        object data = Control(SyncJson.ReadFrame(pipe));
                        SyncJson.WriteFrame(pipe, SyncJson.Map("ok", true, "data", data));
                    }
                    catch (Exception error) { try { SyncJson.WriteFrame(pipe, SyncJson.Map("ok", false, "error", PublicError(error))); } catch (Exception) { } }
                }
            }
        }
        public void Dispose()
        {
            if (disposed) return; disposed = true; stopping.Cancel();
            foreach (var listener in listeners) listener.Stop();
            lock (gate)
            {
                if (pending != null && Interlocked.CompareExchange(ref pending.Finished, 2, 0) == 0) { pending.Error = "电脑已关闭设备联动，本次申请未执行"; pending.Done.Set(); }
            }
            certificate.Dispose();
        }
        private static int Main(string[] args)
        {
            try
            {
                if (args.Length != 3 || !Regex.IsMatch(args[0], "^HomeInventory-Sync-[a-f0-9]{32}$")) return 2;
                string data = Environment.GetEnvironmentVariable("HOME_INVENTORY_DATA");
                if (String.IsNullOrWhiteSpace(data)) return 2;
                int parent = Int32.Parse(args[1]); long parentStart = Int64.Parse(args[2]);
                using (var host = new SyncHost(AppDomain.CurrentDomain.BaseDirectory, Path.GetFullPath(data)))
                using (var watcher = new Timer(delegate
                {
                    try { using (var process = Process.GetProcessById(parent)) { if (process.StartTime.ToUniversalTime().Ticks != parentStart || process.HasExited) host.Dispose(); } }
                    catch (Exception) { host.Dispose(); }
                }, null, 500, 500)) host.PipeLoop(args[0]);
                return 0;
            }
            catch (Exception error) { Console.Error.WriteLine(PublicError(error)); return 1; }
        }
    }
}
