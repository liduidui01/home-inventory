using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

namespace HomeInventory.Desktop
{
    internal sealed class AiFault : Exception
    {
        internal readonly string Code;
        internal AiFault(string code) : base(code) { Code = code; }
    }
    internal sealed class AiEndpoint
    {
        internal readonly string Id, BaseUrl, Model, Protocol, Key;
        internal readonly bool CompatibilityMode;
        internal AiEndpoint(string id, string baseUrl, string model, string protocol, string key, bool compatibilityMode)
        { Id = id; BaseUrl = baseUrl; Model = model; Protocol = protocol; Key = key; CompatibilityMode = compatibilityMode; }
    }
    internal static class AiData
    {
        internal const int Limit = 8 * 1024 * 1024;
        internal static Dictionary<string, object> Object(object value, string code = "invalid_configuration")
        {
            var result = value as Dictionary<string, object>;
            if (result == null) throw new AiFault(code);
            return result;
        }
        internal static object[] Array(object value, string code = "invalid_configuration")
        {
            var result = value as object[];
            if (result == null) throw new AiFault(code);
            return result;
        }
        internal static object Get(Dictionary<string, object> value, string key)
        { object result; return value.TryGetValue(key, out result) ? result : null; }
        internal static void Keys(Dictionary<string, object> value, params string[] allowed)
        {
            var keys = new HashSet<string>(allowed, StringComparer.Ordinal);
            foreach (var key in value.Keys) if (!keys.Contains(key)) throw new AiFault("invalid_configuration");
        }
        internal static string Text(object value, int max, bool empty = false, bool trim = true)
        {
            string text = value as string;
            if (text == null || text.Length > max) throw new AiFault("invalid_configuration");
            foreach (char c in text) if (Char.IsControl(c)) throw new AiFault("invalid_configuration");
            if (trim) text = text.Trim();
            if (!empty && text.Length == 0) throw new AiFault("invalid_configuration");
            return text;
        }
        internal static string Id(object value)
        {
            string id = Text(value, 80);
            if (!Regex.IsMatch(id, "^[a-zA-Z0-9_-]+$")) throw new AiFault("invalid_configuration");
            return id;
        }
        internal static bool Bool(object value)
        { if (!(value is bool)) throw new AiFault("invalid_configuration"); return (bool)value; }
        internal static void Version(Dictionary<string, object> value)
        { if (!(Get(value, "version") is int) || (int)value["version"] != 1) throw new AiFault("invalid_configuration"); }
        internal static string BaseUrl(object value)
        {
            string text = Text(value, 2048);
            foreach (char c in text) if (Char.IsWhiteSpace(c) || c == '\\') throw new AiFault("invalid_configuration");
            Uri uri;
            if (!Uri.TryCreate(text, UriKind.Absolute, out uri) || uri.Scheme != "https" || uri.UserInfo.Length != 0 || uri.Query.Length != 0 || uri.Fragment.Length != 0) throw new AiFault("invalid_configuration");
            string path = uri.AbsolutePath.TrimEnd('/');
            if (Regex.IsMatch(path, "/(responses|chat/completions|models)$", RegexOptions.IgnoreCase)) throw new AiFault("invalid_configuration");
            return uri.GetLeftPart(UriPartial.Authority) + path;
        }
        internal static Dictionary<string, object> Profile(Dictionary<string, object> value)
        {
            string provider = Text(Get(value, "provider"), 30), protocol = Text(Get(value, "protocol"), 30);
            if (provider != "openai" && provider != "deepseek" && provider != "custom") throw new AiFault("invalid_configuration");
            if (protocol != "responses" && protocol != "chat_completions") throw new AiFault("invalid_configuration");
            string model = Text(Get(value, "model"), 200, true, false);
            if (model != model.Trim()) throw new AiFault("invalid_configuration");
            return SyncJson.Map("id", Id(Get(value, "id")), "name", Text(Get(value, "name"), 80), "provider", provider,
                "protocol", protocol, "base_url", BaseUrl(Get(value, "base_url")), "model", model,
                "compatibility_mode", Bool(Get(value, "compatibility_mode")));
        }
        internal static string Secret(object value)
        {
            string key = Text(value, 8192, false, false).Trim();
            foreach (char c in key) if (Char.IsWhiteSpace(c)) throw new AiFault("invalid_configuration");
            if (key.Length == 0) throw new AiFault("invalid_configuration");
            return key;
        }
        internal static Dictionary<string, object> Decode(string json, string code = "invalid_configuration")
        {
            try
            {
                if (json == null || SyncJson.Utf8.GetByteCount(json) > Limit) throw new AiFault(code);
                return SyncJson.Decode(json);
            }
            catch (AiFault) { throw; }
            catch { throw new AiFault(code); }
        }
        internal static object Clone(object value) { return SyncJson.Serializer().DeserializeObject(SyncJson.Encode(value)); }
        internal static void AtomicWrite(string path, byte[] bytes)
        {
            string directory = Path.GetDirectoryName(path);
            Directory.CreateDirectory(directory);
            string temporary = path + ".new-" + Guid.NewGuid().ToString("N");
            try
            {
                using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                { stream.Write(bytes, 0, bytes.Length); stream.Flush(true); }
                if (File.Exists(path)) File.Replace(temporary, path, null); else File.Move(temporary, path);
            }
            finally { if (File.Exists(temporary)) File.Delete(temporary); }
        }
    }
}
