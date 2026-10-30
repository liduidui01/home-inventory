using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Security.Cryptography.X509Certificates;
using System.Threading;
using System.Threading.Tasks;
using HomeInventory.Desktop;

// Compiled beside a disposable subset of the application, never in a real installation.
internal static class WindowsSyncProbe
{
    private static int count;
    private static SyncBridge bridge;
    private static SyncPhp php;
    private static string root, data;
    private static void Check(bool value, string message)
    {
        if (!value) throw new InvalidOperationException("FAILED " + message);
        count++; Console.WriteLine("PASS " + message);
    }
    private static Dictionary<string, object> Control(string action, Dictionary<string, object> body = null)
    {
        var result = SyncJson.Decode(bridge.Invoke(SyncJson.Encode(SyncJson.Map("action", action, "body", body))).GetAwaiter().GetResult());
        if (!(bool)result["ok"]) throw new InvalidOperationException(SyncJson.Text(result, "error"));
        return SyncJson.Object(result["data"]);
    }
    private static Dictionary<string, object> Call(Dictionary<string, object> qr, string op, string device, string secret, Dictionary<string, object> body)
    {
        using (var client = new TcpClient())
        {
            client.Connect(SyncJson.Text(qr, "host"), SyncJson.Number(qr, "port"));
            using (var tls = new SslStream(client.GetStream(), false, delegate(object sender, X509Certificate certificate, X509Chain chain, SslPolicyErrors errors)
            {
                return certificate != null && SyncJson.Hash(certificate.GetRawCertData()) == SyncJson.Text(qr, "fingerprint");
            }))
            {
                tls.ReadTimeout = 135000; tls.WriteTimeout = 20000;
                tls.AuthenticateAsClient("HomeInventory", null, SslProtocols.Tls12, false);
                SyncJson.WriteFrame(tls, SyncJson.Map("v", 1, "op", op, "id", SyncJson.Random(16), "device", device, "secret", secret, "body", body));
                return SyncJson.ReadFrame(tls);
            }
        }
    }
    private static Dictionary<string, object> Result(Dictionary<string, object> reply)
    {
        if (!(bool)reply["ok"]) throw new InvalidOperationException(SyncJson.Text(reply, "error"));
        return SyncJson.Object(reply["data"]);
    }
    private static bool RejectsWrongCertificate(Dictionary<string, object> qr)
    {
        var wrong = new Dictionary<string, object>(qr); wrong["fingerprint"] = new string('0', 64);
        try { Call(wrong, "pull", SyncJson.Random(16), "", SyncJson.Map()); return false; }
        catch (AuthenticationException) { return true; }
        catch (IOException) { return true; }
    }
    private static bool RejectsOversizedFrame(Dictionary<string, object> qr)
    {
        using (var client = new TcpClient(SyncJson.Text(qr, "host"), SyncJson.Number(qr, "port")))
        using (var tls = new SslStream(client.GetStream(), false, delegate(object sender, X509Certificate certificate, X509Chain chain, SslPolicyErrors errors)
        { return certificate != null && SyncJson.Hash(certificate.GetRawCertData()) == SyncJson.Text(qr, "fingerprint"); }))
        {
            tls.ReadTimeout = 10000; tls.AuthenticateAsClient("HomeInventory", null, SslProtocols.Tls12, false);
            byte[] header = { 2, 128, 0, 1 }; tls.Write(header, 0, header.Length); tls.Flush();
            return !(bool)SyncJson.ReadFrame(tls)["ok"];
        }
    }
    private static Dictionary<string, object> Pending(string kind)
    {
        for (int i = 0; i < 120; i++)
        {
            object[] offers = (object[])Control("status")["pending"];
            if (offers.Length != 0)
            {
                var pending = SyncJson.Object(offers[0]);
                if (SyncJson.Text(pending, "kind") == kind) return pending;
            }
            Thread.Sleep(50);
        }
        throw new TimeoutException("pending approval did not become visible");
    }
    private static Dictionary<string, object> Snapshot() { return SyncJson.Object(php.Call("snapshot")); }
    private static int Items() { return ((object[])SyncJson.Object(Snapshot()["data"])["items"]).Length; }
    private static void Fixture(string operation)
    {
        var info = new ProcessStartInfo(Path.Combine(root, "runtime/php/php.exe"));
        info.Arguments = "-c \"" + Path.Combine(root, "runtime/php/php.ini") + "\" \"" + Path.Combine(root, "fixture.php") + "\" " + operation;
        info.WorkingDirectory = Path.Combine(root, "runtime/php"); info.UseShellExecute = false;
        info.EnvironmentVariables["HOME_INVENTORY_DATA"] = data;
        info.CreateNoWindow = true; info.RedirectStandardError = true;
        using (var process = Process.Start(info))
        {
            if (!process.WaitForExit(10000)) { process.Kill(); throw new TimeoutException("fixture timed out"); }
            if (process.ExitCode != 0) throw new InvalidOperationException(process.StandardError.ReadToEnd());
        }
    }
    private static Dictionary<string, object> Pair(Dictionary<string, object> qr, string deviceId, int memberId, string token = null)
    {
        var body = SyncJson.Map("nonce", qr["nonce"], "name", "合成手机 " + deviceId.Substring(0, 4));
        if (token != null) body["invitation_token"] = token;
        var wait = Task.Run(() => Call(qr, "pair", deviceId, "", body));
        var offer = Pending("pair");
        Control("approve", SyncJson.Map("id", offer["id"], "member_id", memberId));
        return Result(wait.GetAwaiter().GetResult());
    }
    private static int Main(string[] args)
    {
        Console.OutputEncoding = SyncJson.Utf8;
        try
        {
            root = AppDomain.CurrentDomain.BaseDirectory; data = args[0];
            Environment.SetEnvironmentVariable("HOME_INVENTORY_DATA", data);
            php = new SyncPhp(root, data);
            using (var denied = new SyncBridge(data, delegate { return false; }))
                Check(!(bool)SyncJson.Decode(denied.Invoke("{\"action\":\"start\"}").GetAwaiter().GetResult())["ok"], "desktop binding rejects a page outside the application origin");
            using (bridge = new SyncBridge(data, delegate { return true; }))
            {
                Check(!(bool)Control("status")["enabled"], "local status does not start a LAN listener");
                var status = Control("start");
                var qr = SyncJson.Decode(SyncJson.Text(status, "qr"));
                Check((bool)status["enabled"] && SyncJson.Number(qr, "version") == 1 && SyncJson.Text(qr, "fingerprint").Length == 64, "manual start creates a versioned private-address QR with a certificate fingerprint");
                Check(RejectsWrongCertificate(qr), "the client rejects a TLS certificate that does not match the scanned fingerprint");
                Check(RejectsOversizedFrame(qr) && Items() == 0, "oversized frames are rejected before receiving a body or modifying inventory");
                string firstId = SyncJson.Random(16);
                Check(!(bool)Call(qr, "pair", firstId, "", SyncJson.Map("nonce", "invalid", "name", "bad"))["ok"], "invalid QR pairing nonce is rejected before creating a member");
                Check(!(bool)Call(qr, "pull", firstId, new string('0', 64), SyncJson.Map())["ok"], "unbound devices cannot obtain a family snapshot");
                var first = Pair(qr, firstId, 0);
                Check(SyncJson.Text(first, "secret").Length == 64 && SyncJson.Text(first, "device_id") == firstId && SyncJson.Number(first, "member_id") != 1, "TLS-pinned pairing waits for PC approval and binds an ordinary member");
                Check(!(bool)Call(qr, "pair", SyncJson.Random(16), "", SyncJson.Map("nonce", qr["nonce"], "name", "duplicate"))["ok"], "a used pairing QR cannot be replayed");
                string secret = SyncJson.Text(first, "secret");
                var capability = Result(Call(qr, "capabilities", firstId, secret, SyncJson.Map()));
                Check(SyncJson.Number(capability, "schema") == 4 && SyncJson.Text(capability, "app_version") == "1.6.1", "authorized peers negotiate schema4 before transferring family data");
                Check(!(bool)Call(qr, "pull", firstId, secret, SyncJson.Map())["ok"], "old clients cannot download and silently discard reminder clocks or photographs");
                var download = Result(Call(qr, "pull", firstId, secret, SyncJson.Map("snapshot_version", 4)));
                var snapshot = SyncJson.Object(download["snapshot"]);
                Check(SyncJson.Number(snapshot, "version") == 4 && SyncJson.Text(snapshot, "format") == "household-backup", "an authenticated peer receives the complete v4 family backup format");
                var legacy = SyncJson.Decode(SyncJson.Encode(snapshot)); legacy["version"] = 3;
                Check(!(bool)Call(qr, "push", firstId, secret, SyncJson.Map("transfer_id", SyncJson.Random(16), "snapshot", legacy))["ok"], "old snapshots from network clients cannot overwrite the new family schema");
                var tables = SyncJson.Object(snapshot["data"]);
                tables["items"] = new object[] { SyncJson.Map("id", 1, "name", "合成旅行杯", "quantity", 2, "updated_by", 1, "tags_json", "[]", "custom_json", "{}", "reminder_time", "18:45") };
                byte[] photo;
                using (var bitmap = new System.Drawing.Bitmap(2, 2))
                using (var output = new MemoryStream()) { bitmap.SetPixel(0, 0, System.Drawing.Color.DarkGreen); bitmap.Save(output, System.Drawing.Imaging.ImageFormat.Jpeg); photo = output.ToArray(); }
                tables["item_photos"] = new object[] { SyncJson.Map("item_id", 1, "mime", "image/jpeg", "data", Convert.ToBase64String(photo), "hash", SyncJson.Hash(photo)) };
                tables["lists"] = new object[] { SyncJson.Map("id", 1, "name", "合成穿搭", "kind", "outfit", "scene", null) };
                tables["list_entries"] = new object[] { SyncJson.Map("id", 1, "list_id", 1, "item_id", 1, "title", "合成衣物", "quantity", 1, "checked", 0, "slot", "upper") };
                var refused = Task.Run(() => Call(qr, "push", firstId, secret, SyncJson.Map("transfer_id", SyncJson.Random(16), "snapshot", snapshot)));
                var refusedOffer = Pending("upload"); Control("reject", SyncJson.Map("id", refusedOffer["id"]));
                Check(!(bool)refused.GetAwaiter().GetResult()["ok"] && Items() == 0 && Control("status")["recovery"] == null, "rejecting a receive preserves inventory and does not create a recovery point");
                string transferId = SyncJson.Random(16);
                var pushBody = SyncJson.Map("transfer_id", transferId, "snapshot", snapshot);
                var push = Task.Run(() => Call(qr, "push", firstId, secret, pushBody));
                var pending = Pending("upload");
                Check(Items() == 0 && SyncJson.Number(pending, "items") == 1, "a complete upload remains unapplied while the PC waits for confirmation");
                Control("approve", SyncJson.Map("id", pending["id"]));
                var applied = Result(push.GetAwaiter().GetResult());
                Check((bool)applied["applied"] && Items() == 1, "receiving approval applies the complete uploaded snapshot");
                var received = SyncJson.Object(Snapshot()["data"]);
                Check(SyncJson.Text(SyncJson.Object(((object[])received["items"])[0]), "reminder_time") == "18:45" && SyncJson.Text(SyncJson.Object(((object[])received["item_photos"])[0]), "hash") == SyncJson.Hash(photo), "TLS whole-snapshot overwrite retains reminder clocks and exact photograph bytes");
                Check(SyncJson.Text(SyncJson.Object(((object[])received["lists"])[0]), "kind") == "outfit" && SyncJson.Text(SyncJson.Object(((object[])received["list_entries"])[0]), "slot") == "upper", "TLS overwrite retains typed outfit lists and clothing slots");
                string recovery = SyncJson.Encode(Control("status")["recovery"]);
                Check(Control("status")["recovery"] != null, "successful receive creates one local recovery point");
                Result(Call(qr, "push", firstId, secret, pushBody));
                Check(SyncJson.Encode(Control("status")["recovery"]) == recovery, "retrying a committed transfer returns its receipt without replacing recovery");
                var queried = Result(Call(qr, "status", firstId, secret, SyncJson.Map("transfer_id", transferId)));
                Check(SyncJson.Text(queried, "state") == "applied", "a peer can query the committed result after an interrupted acknowledgement");
                var modified = SyncJson.Decode(SyncJson.Encode(snapshot));
                SyncJson.Object(((object[])SyncJson.Object(modified["data"])["items"])[0])["name"] = "不同内容";
                Check(!(bool)Call(qr, "push", firstId, secret, SyncJson.Map("transfer_id", transferId, "snapshot", modified))["ok"], "reusing the same transfer id for different data is rejected");
                var stale = Task.Run(() => Call(qr, "push", firstId, secret, SyncJson.Map("transfer_id", SyncJson.Random(16), "snapshot", snapshot)));
                pending = Pending("upload"); Fixture("add");
                bool rejected = false;
                try { Control("approve", SyncJson.Map("id", pending["id"])); } catch (InvalidOperationException) { rejected = true; }
                Check(rejected && !(bool)stale.GetAwaiter().GetResult()["ok"] && Items() == 2 && SyncJson.Encode(Control("status")["recovery"]) == recovery, "a write made during confirmation blocks stale overwrite and preserves recovery");
                Control("undo", SyncJson.Map("expected_revision", Control("status")["revision"]));
                Check(Items() == 0 && Control("status")["recovery"] == null, "local undo restores the pre-overwrite inventory and consumes only one recovery point");
                Control("stop"); status = Control("start");
                var restartedQr = SyncJson.Decode(SyncJson.Text(status, "qr"));
                Check(SyncJson.Text(restartedQr, "computer_id") == SyncJson.Text(qr, "computer_id") && SyncJson.Text(restartedQr, "fingerprint") == SyncJson.Text(qr, "fingerprint"), "restart preserves DPAPI-protected device identity and certificate");
                string secondId = SyncJson.Random(16);
                var second = Pair(restartedQr, secondId, SyncJson.Number(first, "member_id"));
                Result(Call(restartedQr, "unbind", secondId, SyncJson.Text(second, "secret"), SyncJson.Map()));
                Check(!(bool)Call(restartedQr, "pull", secondId, SyncJson.Text(second, "secret"), SyncJson.Map("snapshot_version", 4))["ok"] && (bool)Call(restartedQr, "pull", firstId, secret, SyncJson.Map("snapshot_version", 4))["ok"], "unbinding one device preserves the other device belonging to the same member");
                var invite = SyncJson.Object(php.Call("invite", SyncJson.Map("name", "二维码受邀家人")));
                var invitationQr = SyncJson.Decode(SyncJson.Text(Control("invitationQr", SyncJson.Map("token", invite["token"])), "qr"));
                Check(SyncJson.Text(invitationQr, "invitation_token") == SyncJson.Text(invite, "token"), "a phone invitation QR retains its member-specific invitation token");
                var invited = Pair(invitationQr, SyncJson.Random(16), 0, SyncJson.Text(invite, "token"));
                Check(SyncJson.Number(invited, "member_id") == SyncJson.Number(invite, "member_id"), "an invitation pair activates its intended member instead of creating a duplicate");
                var cancelledInvite = SyncJson.Object(php.Call("invite", SyncJson.Map("name", "待撤销的邀请")));
                invitationQr = SyncJson.Decode(SyncJson.Text(Control("invitationQr", SyncJson.Map("token", cancelledInvite["token"])), "qr"));
                var awaitingInvite = Task.Run(() => Call(invitationQr, "pair", SyncJson.Random(16), "", SyncJson.Map("nonce", invitationQr["nonce"], "name", "待批准设备", "invitation_token", cancelledInvite["token"])));
                var invitationOffer = Pending("pair"); Fixture("removeLatest");
                bool inviteRejected = false;
                try { Control("approve", SyncJson.Map("id", invitationOffer["id"], "member_id", 0)); } catch (InvalidOperationException) { inviteRejected = true; }
                Check(inviteRejected && !(bool)awaitingInvite.GetAwaiter().GetResult()["ok"], "revoking an invitation while pairing is pending prevents approval");
                Check(!(bool)Call(invitationQr, "pair", SyncJson.Random(16), "", SyncJson.Map("nonce", invitationQr["nonce"], "name", "失效邀请设备", "invitation_token", cancelledInvite["token"]))["ok"], "a revoked invitation never falls back to generic device binding");
                Fixture("remove");
                Check(!(bool)Call(restartedQr, "pull", firstId, secret, SyncJson.Map("snapshot_version", 4))["ok"], "removing a member immediately rejects previously authorized TLS credentials");
                var finalQr = SyncJson.Decode(SyncJson.Text(Control("refreshQr"), "qr"));
                var closing = Task.Run(() => Call(finalQr, "pair", SyncJson.Random(16), "", SyncJson.Map("nonce", finalQr["nonce"], "name", "关闭前未批准手机")));
                Pending("pair");
                Control("stop");
                bool cancelled = false;
                try { cancelled = !(bool)closing.GetAwaiter().GetResult()["ok"]; } catch (IOException) { cancelled = true; }
                Check(cancelled, "closing the listener cancels a pending pairing without granting it access");
                Check(!(bool)Control("status")["enabled"], "stopping the auxiliary process leaves local household status usable");
                Check(Items() == 0, "failed authentication and sync shutdown leave the local inventory intact");
            }
            Console.WriteLine(count + " Windows TLS/bridge checks passed; all input data was synthetic.");
            return 0;
        }
        catch (Exception error) { Console.Error.WriteLine(error); if (bridge != null) bridge.Dispose(); return 1; }
    }
}
