using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace HomeInventory.Desktop
{
    internal static class SyncJson
    {
        internal const int Limit = 40 * 1024 * 1024;
        internal static readonly Encoding Utf8 = new UTF8Encoding(false, true);
        internal static JavaScriptSerializer Serializer() { return new JavaScriptSerializer { MaxJsonLength = Limit, RecursionLimit = 512 }; }
        internal static string Encode(object value) { return Serializer().Serialize(value); }
        internal static Dictionary<string, object> Decode(string value)
        {
            var result = Serializer().DeserializeObject(value) as Dictionary<string, object>;
            if (result == null) throw new InvalidDataException("请求格式不正确");
            return result;
        }
        internal static Dictionary<string, object> Object(object value)
        {
            var result = value as Dictionary<string, object>;
            if (result == null) throw new InvalidDataException("请求字段不正确");
            return result;
        }
        internal static Dictionary<string, object> Map(params object[] pairs)
        {
            var result = new Dictionary<string, object>();
            for (int i = 0; i < pairs.Length; i += 2) result.Add((string)pairs[i], pairs[i + 1]);
            return result;
        }
        internal static string Text(Dictionary<string, object> value, string key)
        {
            object raw;
            return value.TryGetValue(key, out raw) && raw is string ? (string)raw : "";
        }
        internal static int Number(Dictionary<string, object> value, string key)
        {
            object raw;
            return value.TryGetValue(key, out raw) ? Convert.ToInt32(raw) : 0;
        }
        internal static string Random(int bytes)
        {
            byte[] value = new byte[bytes];
            using (var random = RandomNumberGenerator.Create()) random.GetBytes(value);
            return BitConverter.ToString(value).Replace("-", "").ToLowerInvariant();
        }
        internal static string Hash(byte[] value)
        {
            using (var sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(value)).Replace("-", "").ToLowerInvariant();
        }
        internal static void WriteFrame(Stream stream, object value)
        {
            byte[] body = Utf8.GetBytes(Encode(value));
            if (body.Length > Limit) throw new InvalidDataException("同步数据超过40MB");
            byte[] header = { (byte)(body.Length >> 24), (byte)(body.Length >> 16), (byte)(body.Length >> 8), (byte)body.Length };
            stream.Write(header, 0, 4); stream.Write(body, 0, body.Length); stream.Flush();
        }
        internal static Dictionary<string, object> ReadFrame(Stream stream)
        {
            byte[] header = ReadExactly(stream, 4);
            long length = ((long)header[0] << 24) | ((long)header[1] << 16) | ((long)header[2] << 8) | header[3];
            if (length <= 0 || length > Limit) throw new InvalidDataException("同步数据长度不正确或超过40MB");
            return Decode(Utf8.GetString(ReadExactly(stream, (int)length)));
        }
        private static byte[] ReadExactly(Stream stream, int length)
        {
            byte[] value = new byte[length]; int offset = 0;
            while (offset < length)
            {
                int read = stream.Read(value, offset, length - offset);
                if (read == 0) throw new EndOfStreamException("连接已中断，未完整收到同步数据");
                offset += read;
            }
            return value;
        }
    }

    internal sealed class SyncPhp
    {
        private readonly string root;
        private readonly string data;
        internal SyncPhp(string root, string data) { this.root = root; this.data = data; }
        internal object Call(string operation, Dictionary<string, object> body = null)
        {
            var request = body == null ? SyncJson.Map() : new Dictionary<string, object>(body);
            request["operation"] = operation;
            var info = new ProcessStartInfo(Path.Combine(root, "runtime/php/php.exe"));
            info.Arguments = "-c \"" + Path.Combine(root, "runtime/php/php.ini") + "\" \"" + Path.Combine(root, "app/server/sync-cli.php") + "\"";
            info.WorkingDirectory = Path.Combine(root, "runtime/php");
            info.UseShellExecute = false; info.CreateNoWindow = true;
            info.RedirectStandardInput = true; info.RedirectStandardOutput = true; info.RedirectStandardError = true;
            info.StandardOutputEncoding = SyncJson.Utf8; info.StandardErrorEncoding = SyncJson.Utf8;
            info.EnvironmentVariables["HOME_INVENTORY_DATA"] = data;
            using (var process = Process.Start(info))
            {
                var output = process.StandardOutput.ReadToEndAsync();
                var errors = process.StandardError.ReadToEndAsync();
                byte[] input = SyncJson.Utf8.GetBytes(SyncJson.Encode(request));
                if (input.Length > SyncJson.Limit) { process.Kill(); throw new InvalidDataException("同步数据超过40MB"); }
                var write = Task.Run(delegate { process.StandardInput.BaseStream.Write(input, 0, input.Length); process.StandardInput.Close(); });
                if (!process.WaitForExit(90000)) { process.Kill(); process.WaitForExit(); throw new TimeoutException("本机数据操作超时，原数据会保留，请重新检查"); }
                write.GetAwaiter().GetResult();
                var result = SyncJson.Decode(output.GetAwaiter().GetResult());
                errors.GetAwaiter().GetResult(); // Drain diagnostics; do not expose filesystem details to peers.
                object ok;
                if (!result.TryGetValue("ok", out ok) || !(ok is bool) || !(bool)ok)
                    throw new InvalidOperationException(SyncJson.Text(result, "error"));
                return result.ContainsKey("data") ? result["data"] : null;
            }
        }
    }
}
