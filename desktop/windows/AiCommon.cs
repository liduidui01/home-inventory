using System;
using System.Collections.Generic;
using System.IO;
using System.Globalization;
using System.Text;
using System.Text.RegularExpressions;

namespace HomeInventory.Desktop
{
    internal sealed class AiFault : Exception
    {
        internal readonly string Code;
        internal object Timing;
        internal AiFault(string code) : base(code) { Code = code; }
    }
    internal sealed class AiEndpoint
    {
        internal readonly string Id, BaseUrl, Model, Protocol, Key;
        internal readonly bool CompatibilityMode;
        internal readonly string Provider, CapabilityProvider, Snapshot;
        internal readonly string AuthType, ModelCatalogMode;
        internal readonly Dictionary<string, object> Reasoning;
        internal AiEndpoint(string id, string baseUrl, string model, string protocol, string key, bool compatibilityMode)
            : this(id, baseUrl, model, protocol, key, compatibilityMode, "custom", null, null, null) { }
        internal AiEndpoint(string id, string baseUrl, string model, string protocol, string key, bool compatibilityMode,
            string provider, string capabilityProvider, Dictionary<string, object> reasoning, string snapshot)
            : this(id, baseUrl, model, protocol, key, compatibilityMode, provider, capabilityProvider, reasoning, snapshot, "bearer", "standard") { }
        internal AiEndpoint(string id, string baseUrl, string model, string protocol, string key, bool compatibilityMode,
            string provider, string capabilityProvider, Dictionary<string, object> reasoning, string snapshot, string authType, string modelCatalogMode)
        { Id = id; BaseUrl = baseUrl; Model = model; Protocol = protocol; Key = key; CompatibilityMode = compatibilityMode;
          Provider = provider; CapabilityProvider = capabilityProvider; Reasoning = reasoning ?? SyncJson.Map("mode", "default"); Snapshot = snapshot;
          AuthType = authType; ModelCatalogMode = modelCatalogMode; }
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
        internal static int ConfigVersion(Dictionary<string, object> value)
        { object version = Get(value, "version"); if (!(version is int) || ((int)version < 1 || (int)version > 3)) throw new AiFault("invalid_configuration"); return (int)version; }
        internal static string BaseUrl(object value)
        {
            string text = Text(value, 2048);
            foreach (char c in text) if (Char.IsWhiteSpace(c) || c == '\\') throw new AiFault("invalid_configuration");
            Uri uri;
            if (!Uri.TryCreate(text, UriKind.Absolute, out uri) || uri.Scheme != "https" || uri.UserInfo.Length != 0 || uri.Query.Length != 0 || uri.Fragment.Length != 0) throw new AiFault("invalid_configuration");
            string path = uri.AbsolutePath.TrimEnd('/');
            if (Regex.IsMatch(path, "/(responses|chat/completions|messages|models)$", RegexOptions.IgnoreCase)) throw new AiFault("invalid_configuration");
            return uri.GetLeftPart(UriPartial.Authority) + path;
        }
        internal static Dictionary<string, object> Profile(Dictionary<string, object> value)
        {
            string provider = Text(Get(value, "provider"), 30), protocol = Text(Get(value, "protocol"), 30);
            if (provider != "openai" && provider != "deepseek" && provider != "custom" && provider != "qwen") throw new AiFault("invalid_configuration");
            if (protocol != "responses" && protocol != "chat_completions" && protocol != "anthropic_messages") throw new AiFault("invalid_configuration");
            if (provider == "qwen" && protocol != "chat_completions") throw new AiFault("invalid_configuration");
            string authType = value.ContainsKey("auth_type") ? Text(Get(value, "auth_type"), 20, false, false) : "bearer";
            string catalogMode = value.ContainsKey("model_catalog_mode") ? Text(Get(value, "model_catalog_mode"), 20, false, false) : "standard";
            RelayModes(protocol, authType, catalogMode);
            string model = Text(Get(value, "model"), 200, true, false);
            if (model != model.Trim()) throw new AiFault("invalid_configuration");
            string baseUrl = BaseUrl(Get(value, "base_url"));
            object capability = Get(value, "capability_provider");
            if (capability == null && provider == "custom" &&
                (IsHxGpt(provider, protocol, authType, baseUrl) || IsCodexRelay(provider, protocol, authType, baseUrl)))
                capability = "openai";
            if (capability != null && (provider != "custom" || !(capability is string) ||
                ((string)capability != "openai" && (string)capability != "qwen" && (string)capability != "deepseek"))) throw new AiFault("invalid_configuration");
            var reasoning = value.ContainsKey("reasoning") ? AiModels.Reasoning(Get(value, "reasoning")) : SyncJson.Map("mode", "default");
            AiModels.Parameters(provider, capability as string, model, protocol, reasoning);
            object[] catalog = value.ContainsKey("model_catalog") ? AiModels.Catalog(Get(value, "model_catalog"), false) : new object[0];
            object fetched = Get(value, "models_fetched_at");
            if (fetched != null) {
                DateTime timestamp; string date = Text(fetched, 30, false, false);
                if (!DateTime.TryParseExact(date, new string[] { "yyyy-MM-dd'T'HH:mm:ss'Z'", "yyyy-MM-dd'T'HH:mm:ss.fff'Z'" }, CultureInfo.InvariantCulture,
                    DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal, out timestamp)) throw new AiFault("invalid_configuration");
                fetched = timestamp.ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'", CultureInfo.InvariantCulture);
            }
            return SyncJson.Map("id", Id(Get(value, "id")), "name", Text(Get(value, "name"), 80), "provider", provider,
                "protocol", protocol, "base_url", baseUrl, "model", model,
                "compatibility_mode", Bool(Get(value, "compatibility_mode")), "reasoning", reasoning,
                "capability_provider", capability, "model_catalog", catalog, "models_fetched_at", fetched,
                "auth_type", authType, "model_catalog_mode", catalogMode);
        }
        internal static bool IsCodexRelay(string provider, string protocol, string authType, string baseUrl)
        {
            return (provider == "custom" || provider == "openai") && protocol == "responses" && authType == "bearer" &&
                (baseUrl == "https://ai.maok.shop/v1" || baseUrl == "https://gptch.cloud/v1");
        }
        private static bool IsHxGpt(string provider, string protocol, string authType, string baseUrl)
        {
            return (provider == "custom" || provider == "openai") && (protocol == "responses" || protocol == "chat_completions") &&
                authType == "bearer" && baseUrl == "https://ai.maok.shop/v1";
        }
        internal static bool CanKeepKey(Dictionary<string, object> prior, Dictionary<string, object> profile)
        {
            var baseUrl = (string)profile["base_url"];
            var authType = (string)profile["auth_type"];
            var protocol = (string)profile["protocol"];
            var formerProtocol = (string)prior["protocol"];
            if ((string)prior["base_url"] != baseUrl || (string)prior["auth_type"] != authType) return false;
            // Both HX GPT endpoints share the same HTTPS host and Bearer credential scope.
            return formerProtocol == protocol || (IsHxGpt((string)prior["provider"], formerProtocol, authType, baseUrl) &&
                IsHxGpt((string)profile["provider"], protocol, authType, baseUrl));
        }
        internal static void RelayModes(string protocol, string authType, string catalogMode)
        {
            if ((authType != "bearer" && authType != "x_api_key") || (authType == "x_api_key" && protocol != "anthropic_messages") ||
                (catalogMode != "standard" && catalogMode != "codex")) throw new AiFault("invalid_configuration");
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
    // This exact-ID matrix is mirrored by the shared web and Android adapters.
    // No wildcard recognition: an unknown vendor/model must keep service defaults.
    internal static class AiModels
    {
        internal static Dictionary<string, object> Reasoning(object value)
        {
            var raw = AiData.Object(value); AiData.Keys(raw, "mode", "effort");
            string mode = AiData.Text(AiData.Get(raw, "mode"), 10, false, false);
            if (mode != "default" && mode != "off" && mode != "on" && mode != "effort") throw new AiFault("invalid_configuration");
            if (mode == "effort") return SyncJson.Map("mode", mode, "effort", AiData.Text(AiData.Get(raw, "effort"), 20, false, false));
            if (raw.ContainsKey("effort")) throw new AiFault("invalid_configuration");
            return SyncJson.Map("mode", mode);
        }
        internal static Dictionary<string, object> Parameters(string provider, string capability, string model, string protocol, Dictionary<string, object> raw)
        {
            var selection = Reasoning(raw); string mode = (string)selection["mode"], vendor = provider == "custom" ? capability : provider;
            if (protocol == "anthropic_messages" && mode != "default") throw new AiFault("invalid_configuration");
            var result = SyncJson.Map(); if (mode == "default") return result;
            if (vendor == "openai") {
                bool six = model == "gpt-6-luna" || model == "gpt-6-sol" || model == "gpt-6.1-terra" || model == "gpt-6.1-sol" || model == "gpt-6-astra";
                bool five = model == "gpt-5.5";
                if ((!six && !five) || mode == "on" || (mode == "off" && (model == "gpt-6.1-sol" || model == "gpt-6-astra"))) throw new AiFault("invalid_configuration");
                string effort = mode == "off" ? "none" : (string)selection["effort"];
                if (effort != "none" && effort != "low" && effort != "medium" && effort != "high" && effort != "xhigh" && !(six && effort == "max")) throw new AiFault("invalid_configuration");
                if (mode == "effort" && effort == "none") throw new AiFault("invalid_configuration");
                result[protocol == "responses" ? "reasoning" : "reasoning_effort"] = protocol == "responses" ? (object)SyncJson.Map("effort", effort) : effort;
                return result;
            }
            if (vendor == "qwen" && protocol == "chat_completions" && (model == "qwen-flash" || model == "qwen3.8-flash") && (mode == "off" || mode == "on")) {
                result["enable_thinking"] = mode == "on"; return result;
            }
            if (vendor == "deepseek" && protocol == "chat_completions" && (model == "deepseek-flash" || model == "deepseek-v4-pro")) {
                result["thinking"] = SyncJson.Map("type", mode == "off" ? "disabled" : "enabled");
                if (mode == "effort") {
                    string effort = (string)selection["effort"];
                    if (effort != "low" && effort != "high" && effort != "max") throw new AiFault("invalid_configuration");
                    result["reasoning_effort"] = effort;
                }
                return result;
            }
            throw new AiFault("invalid_configuration");
        }
        internal static bool QwenThinking(AiEndpoint endpoint)
        {
            string vendor = endpoint.Provider == "custom" ? endpoint.CapabilityProvider : endpoint.Provider;
            if (vendor != "qwen" || endpoint.Protocol != "chat_completions") return false;
            string mode = (string)endpoint.Reasoning["mode"];
            return (endpoint.Model == "qwen-flash" && mode == "on") || (endpoint.Model == "qwen3.8-flash" && (mode == "default" || mode == "on"));
        }
        internal static object[] Catalog(object value, bool response)
        {
            object[] input = AiData.Array(value); if (input.Length > 10000) throw new AiFault("invalid_configuration");
            var seen = new HashSet<string>(StringComparer.Ordinal); var result = new List<object>();
            foreach (object entry in input) {
                var raw = AiData.Object(entry);
                if (!response) AiData.Keys(raw, "id", "name");
                string id = AiData.Text(AiData.Get(raw, "id"), 200, false, false);
                if (id != id.Trim()) throw new AiFault("invalid_configuration");
                string name = id;
                if (response) {
                    try { name = AiData.Text(AiData.Get(raw, "name") ?? AiData.Get(raw, "display_name"), 200, false, false).Trim(); if (name.Length == 0) name = id; }
                    catch (AiFault) { name = id; }
                }
                else name = AiData.Text(AiData.Get(raw, "name"), 200);
                if (seen.Add(id)) result.Add(SyncJson.Map("id", id, "name", name));
            }
            return result.ToArray();
        }
        internal static Dictionary<string, object> NormalizeCatalog(object value)
        {
            try {
                var raw = AiData.Object(value, "invalid_response"); object list;
                if (raw.TryGetValue("data", out list)) return SyncJson.Map("data", Catalog(list, true));
                if (!raw.TryGetValue("models", out list)) throw new AiFault("invalid_response");
                object[] models = AiData.Array(list, "invalid_response"); if (models.Length > 10000) throw new AiFault("invalid_response");
                var converted = new List<object>();
                foreach (object entry in models) {
                    var model = AiData.Object(entry, "invalid_response");
                    object id = AiData.Get(model, "slug") ?? AiData.Get(model, "id");
                    converted.Add(SyncJson.Map("id", id, "name", AiData.Get(model, "display_name")));
                }
                return SyncJson.Map("data", Catalog(converted.ToArray(), true));
            } catch { throw new AiFault("invalid_response"); }
        }
        internal static void Apply(AiEndpoint endpoint, Dictionary<string, object> body)
        {
            var expected = Parameters(endpoint.Provider, endpoint.CapabilityProvider, endpoint.Model, endpoint.Protocol, endpoint.Reasoning);
            foreach (string key in new string[] { "reasoning", "reasoning_effort", "enable_thinking", "thinking" }) {
                object actual;
                if (body.TryGetValue(key, out actual) && (!expected.ContainsKey(key) || SyncJson.Encode(actual) != SyncJson.Encode(expected[key]))) throw new AiFault("invalid_configuration");
            }
            foreach (var parameter in expected) body[parameter.Key] = parameter.Value;
        }
    }
}
