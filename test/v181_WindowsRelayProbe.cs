using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using HomeInventory.Desktop;

// Synthetic handlers only. The caller owns and removes the temporary data root.
internal static class WindowsRelayProbe
{
    private static int count;
    private static Dictionary<string, object> fixtures;
    private const string Secret = "synthetic-v181-key";
    private const string Model = "relay/claude-exact:2026";
    private static int Main(string[] args)
    {
        try {
            if (args.Length != 2 || !Directory.Exists(args[0])) return 2;
            fixtures = SyncJson.Decode(File.ReadAllText(args[1], SyncJson.Utf8));
            Run(args[0]).GetAwaiter().GetResult();
            Console.WriteLine(count + " Windows relay v1.8.1 checks passed (synthetic handlers only)."); return 0;
        } catch (Exception error) { Console.Error.WriteLine(error); return 1; }
    }
    private static void Check(bool valid, string message)
    { if (!valid) throw new InvalidOperationException(message); count++; Console.WriteLine("PASS v181 " + message); }
    private static async Task Fault(Func<Task<object>> action, string code, string message)
    {
        try { await action(); } catch (AiFault fault) { Check(fault.Code == code && fault.Message == code, message); return; }
        throw new InvalidOperationException("Expected " + code + ": " + message);
    }
    private static void Fault(Action action, string code, string message)
    {
        try { action(); } catch (AiFault fault) { Check(fault.Code == code, message); return; }
        throw new InvalidOperationException("Expected " + code + ": " + message);
    }
    private static Dictionary<string, object> Profile(string action = "replace")
    {
        var p = SyncJson.Map("id", "main", "name", "Synthetic", "provider", "custom", "protocol", "anthropic_messages", "base_url", "https://relay.invalid/api/v1", "model", Model,
            "compatibility_mode", false, "auth_type", "bearer", "model_catalog_mode", "standard", "reasoning", SyncJson.Map("mode", "default"), "key_action", action);
        if (action == "replace") p["api_key"] = Secret; return p;
    }
    private static Dictionary<string, object> Config(Dictionary<string, object> p, int version = 3)
    { return SyncJson.Map("version", version, "active_profile_id", "main", "profiles", new object[] { p }); }
    private static Dictionary<string, object> PublicProfile(object value)
    { return AiData.Object(AiData.Array(AiData.Object(value)["profiles"])[0]); }
    private static AiEndpoint Endpoint(string auth = "bearer", string mode = "standard", string protocol = "anthropic_messages")
    { return new AiEndpoint("main", "https://relay.invalid/api/v1", Model, protocol, Secret, false, "custom", null, SyncJson.Map("mode", "default"), null, auth, mode); }
    private static Dictionary<string, object> Request(bool stream = false)
    { return SyncJson.Map("path", "/messages", "body", SyncJson.Map("model", Model, "system", "Return JSON.\nSynthetic rules.", "messages", new object[] { SyncJson.Map("role", "user", "content", "你好"), SyncJson.Map("role", "assistant", "content", "Hello") }, "max_tokens", 4096, "stream", stream)); }
    private static object Complete { get { return AiData.Object(fixtures["messages"])["complete"]; } }
    private static string Frame(string type, params object[] fields)
    {
        var data = SyncJson.Map(fields); data["type"] = type;
        return "event: " + type + "\r\ndata: " + SyncJson.Encode(data) + "\r\n\r\n";
    }
    private static string Start()
    { return Frame("message_start", "message", SyncJson.Map("type", "message", "role", "assistant", "content", new object[0], "stop_reason", null)); }
    private static string End()
    { return Frame("message_delta", "delta", SyncJson.Map("stop_reason", "end_turn", "stop_sequence", null)) + Frame("message_stop"); }
    private static string Block(int index, string text)
    {
        return Frame("content_block_start", "index", index, "content_block", SyncJson.Map("type", "text", "text", "")) +
            Frame("content_block_delta", "index", index, "delta", SyncJson.Map("type", "text_delta", "text", text)) + Frame("content_block_stop", "index", index);
    }
    private static string Stream()
    {
        return ": heartbeat\r\n\r\n" + Start() +
            Frame("content_block_start", "index", 0, "content_block", SyncJson.Map("type", "thinking", "thinking", "")) +
            Frame("content_block_delta", "index", 0, "delta", SyncJson.Map("type", "thinking_delta", "thinking", "private-thinking")) +
            Frame("content_block_delta", "index", 0, "delta", SyncJson.Map("type", "signature_delta", "signature", "private-signature")) + Frame("content_block_stop", "index", 0) +
            Frame("content_block_start", "index", 1, "content_block", SyncJson.Map("type", "redacted_thinking", "data", "private-redacted")) + Frame("content_block_stop", "index", 1) +
            Frame("ping") + Block(2, "你好🌿") + Block(3, "完成") + End();
    }
    private static async Task Run(string root)
    {
        await HxLegacy(root); await CodexPresets(); await Catalogs(); Store(root); await Messages(); await Streaming(); await Bridge(root);
    }
    private static async Task HxLegacy(string root)
    {
        string data = Path.Combine(root, "hx-legacy");
        var store = new AiStore(data);
        var profile = Profile();
        profile["base_url"] = "https://ai.maok.shop/v1"; profile["provider"] = "openai";
        profile["model"] = "gpt-6.1-sol"; profile["protocol"] = "chat_completions";
        profile.Remove("auth_type"); profile.Remove("model_catalog_mode");
        store.SaveConfig(Config(profile, 2));
        var keyPath = Directory.GetFiles(Path.Combine(data, "ai"), "key-*.bin")[0];
        string keyBits = Convert.ToBase64String(File.ReadAllBytes(keyPath));
        var endpoint = new AiStore(data).Resolve("main");
        Check(endpoint.Protocol == "chat_completions" && endpoint.Key == Secret && endpoint.Model == "gpt-6.1-sol", "v1.8.0-style HX opens with the original encrypted key, protocol and model");
        var handler = new Handler { Source = "{\"choices\":[{\"finish_reason\":\"stop\",\"message\":{\"role\":\"assistant\",\"content\":\"连接正常\"}}]}" };
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(2), TimeSpan.FromSeconds(2))) {
            var request = SyncJson.Map("path", "/chat/completions", "body", SyncJson.Map("model", endpoint.Model, "messages",
                new object[] { SyncJson.Map("role", "system", "content", "合成测试"), SyncJson.Map("role", "user", "content", "你好") },
                "stream", false, "response_format", SyncJson.Map("type", "json_object")));
            var reply = await http.Generate(endpoint, "legacy_hx", request, CancellationToken.None);
            Check(handler.Url == "https://ai.maok.shop/v1/chat/completions" && handler.Auth == "Bearer " + Secret &&
                SyncJson.Encode(reply).Contains("连接正常"), "saved v1.8.0-style HX generates through the old endpoint");
        }
        profile["auth_type"] = "bearer"; profile["model_catalog_mode"] = "codex";
        profile["protocol"] = "responses"; profile["key_action"] = "keep"; profile.Remove("api_key");
        store.SaveConfig(Config(profile));
        profile["protocol"] = "chat_completions"; profile["model_catalog_mode"] = "standard";
        store.SaveConfig(Config(profile));
        Check(store.Resolve("main").Protocol == "chat_completions" && keyBits == Convert.ToBase64String(File.ReadAllBytes(keyPath)), "explicit HX protocol recovery keeps the original encrypted key");
        profile["protocol"] = "anthropic_messages";
        Fault(() => store.SaveConfig(Config(profile)), "invalid_configuration", "HX Claude cannot inherit a saved GPT key on protocol change");
        profile["base_url"] = "https://other.invalid/v1"; profile["protocol"] = "responses";
        Fault(() => store.SaveConfig(Config(profile)), "invalid_configuration", "another host cannot inherit an HX credential");
    }
    private static async Task CodexPresets()
    {
        const string model = "gpt-6.1-sol", returnedModel = "gpt-6.1-sol-synthetic";
        const string plan = "{\"version\":1,\"action\":\"ask\",\"reply\":\"连接正常\",\"document\":null}";
        foreach (string prefix in new[] { "https://ai.maok.shop/v1", "https://gptch.cloud/v1" }) {
            var handler = new Handler { RequiresCodex = true, Chunk = 3 };
            using (var http = new AiHttp(handler, TimeSpan.FromSeconds(2), TimeSpan.FromSeconds(2))) {
                var endpoint = new AiEndpoint("main", prefix, model, "responses", Secret, false, "custom", "openai",
                    SyncJson.Map("mode", "effort", "effort", "high"), null, "bearer", prefix.Contains("maok") ? "codex" : "standard");
                handler.Source = "{\"data\":[{\"id\":\"gpt-6.1-sol\"}]}";
                var models = AiData.Object(await http.Models(endpoint, CancellationToken.None));
                Check(AiData.Array(AiData.Object(models["response"])["data"]).Length == 1, "Codex fixture returns the model catalog");
                var body = SyncJson.Map("model", model, "instructions", "只输出固定 JSON。", "input", new object[] { SyncJson.Map("role", "user", "content", "合成请求") },
                    "store", false, "stream", false, "text", SyncJson.Map("format", SyncJson.Map("type", "json_object")));
                var request = SyncJson.Map("path", "/responses", "body", body);
                Func<string, Dictionary<string, object>> response = value => SyncJson.Map("model", returnedModel, "status", "completed", "output", new object[] {
                    SyncJson.Map("type", "message", "role", "assistant", "status", "completed", "content", new object[] { SyncJson.Map("type", "output_text", "text", value) }) });
                handler.Media = "text/event-stream";
                handler.Source = Frame("response.output_text.delta", "delta", plan) + Frame("response.completed", "response", response(plan));
                string partial = "";
                var intent = AiData.Object(await http.Generate(endpoint, "codex_intent", request, CancellationToken.None, "intent", value => partial += value));
                Check(partial == "" && !intent.ContainsKey("text") && AiData.Object(intent["timing"])["first_text_ms"] == null &&
                    SyncJson.Encode(intent).Contains("连接正常"), "complete Codex intent is returned without emitting partial action data or text timing");
                Check(Object.Equals(AiData.Object(intent["response"])["model"], returnedModel), "Codex intent keeps the actual returned model");
                var sent = SyncJson.Decode(handler.Body);
                Check(handler.Url == prefix + "/responses" && Object.Equals(AiData.Object(sent["reasoning"])["effort"], "high") &&
                    handler.Auth == "Bearer " + Secret && Object.Equals(body["stream"], false) && body.ContainsKey("text"), "Codex transport preserves saved endpoint, key and reasoning without mutating bridge input");
                handler.Source = Frame("response.output_text.delta", "delta", plan);
                await Fault(() => http.Generate(endpoint, "codex_cut", request, CancellationToken.None), "invalid_response", "truncated Codex intent never completes");
                body.Remove("text"); body["stream"] = true;
                handler.Source = Frame("response.output_text.delta", "delta", "合成答复") + Frame("response.completed", "response", response("合成答复"));
                var answer = AiData.Object(await http.Generate(endpoint, "codex_answer", request, CancellationToken.None, "answer", value => partial += value));
                Check((string)answer["text"] == "合成答复" && partial == "合成答复" && Object.Equals(AiData.Object(answer["response"])["model"], returnedModel), "Codex answer streams and keeps the returned model");
                handler.Media = "application/json"; handler.Source = SyncJson.Encode(response("合成答复"));
                int before = handler.Calls;
                answer = AiData.Object(await http.Generate(endpoint, "codex_json", request, CancellationToken.None, "answer"));
                Check((string)answer["text"] == "合成答复" && handler.Calls == before + 1, "complete relay JSON can answer without replaying the request");
                handler.RequiresCodex = false; body["stream"] = false;
                var nonStreaming = new AiEndpoint(endpoint.Id, endpoint.BaseUrl, endpoint.Model, endpoint.Protocol, endpoint.Key, true,
                    endpoint.Provider, endpoint.CapabilityProvider, endpoint.Reasoning, null, endpoint.AuthType, endpoint.ModelCatalogMode);
                await http.Generate(nonStreaming, "codex_compatible", request, CancellationToken.None, "answer");
                Check(Object.Equals(SyncJson.Decode(handler.Body)["stream"], false), "existing explicit nonstream preference is respected");
            }
        }
    }
    private static async Task Catalogs()
    {
        var handler = new Handler();
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(2), TimeSpan.FromSeconds(2))) {
            foreach (object entry in AiData.Array(fixtures["catalogs"])) {
                var row = AiData.Object(entry); string mode = (string)row["name"]; handler.Source = SyncJson.Encode(row["wire"]);
                var reply = AiData.Object(await http.Models(Endpoint("x_api_key", mode), CancellationToken.None));
                Check(SyncJson.Encode(AiData.Object(reply["response"])["data"]) == SyncJson.Encode(row["expected"]), mode + " shared model fixture normalizes exact IDs and duplicate labels");
                Check(handler.Url == "https://relay.invalid/api/v1/models" + (mode == "codex" ? "?client_version=0.158.0" : "") && handler.Method == "GET", mode + " model URL preserves the API prefix");
                Check(handler.Auth == "" && handler.ApiKey == Secret && handler.Version == "2023-06-01", "models use exactly the selected Messages credential");
            }
            handler.Source = "{\"data\":[{\"id\":\"exact\",\"name\":\"\",\"display_name\":\"Visible\"}]}";
            Check((string)AiData.Object(AiData.Array(AiData.Object(AiData.Object(await http.Models(Endpoint(), CancellationToken.None))["response"])["data"])[0])["name"] == "exact", "present empty name falls back to exact ID consistently across platforms");
            foreach (string source in new string[] { "{}", "{\"models\":[{\"slug\":\" bad\"}]}", "{\"data\":[{\"id\":\"\"}]}", "{\"data\":{}}" }) {
                handler.Source = source; await Fault(() => http.Models(Endpoint(), CancellationToken.None), "invalid_response", "malformed model catalog is rejected");
            }
            var tooMany = new object[10001]; for (int i = 0; i < tooMany.Length; i++) tooMany[i] = SyncJson.Map("id", "exact");
            handler.Source = SyncJson.Encode(SyncJson.Map("data", tooMany));
            await Fault(() => http.Models(Endpoint(), CancellationToken.None), "invalid_response", "catalog cap applies before duplicate removal");
            handler.Status = 404; handler.Source = "private remote body " + Secret;
            await Fault(() => http.Models(Endpoint(), CancellationToken.None), "endpoint_or_model_not_found", "model 404 is sanitized and does not guess endpoint vs model");
            await Fault(() => http.Generate(Endpoint(), "not_found", Request(), CancellationToken.None), "endpoint_or_model_not_found", "Messages 404 uses the same sanitized code");
        }
    }
    private static void Store(string root)
    {
        string data = Path.Combine(root, "v181-store"); var store = new AiStore(data);
        var legacy = Profile(); legacy.Remove("auth_type"); legacy.Remove("model_catalog_mode"); legacy.Remove("reasoning"); legacy["protocol"] = "responses";
        object saved = store.SaveConfig(Config(legacy, 1));
        Check((int)AiData.Object(saved)["version"] == 2 && !PublicProfile(saved).ContainsKey("auth_type") && !PublicProfile(saved).ContainsKey("model_catalog_mode"), "v1 public shape stays v2 without relay-only fields");
        AiEndpoint old = store.Resolve("main"); Check(old.AuthType == "bearer" && old.ModelCatalogMode == "standard", "legacy native endpoint receives default modes");
        string key = Directory.GetFiles(Path.Combine(data, "ai"), "key-*.bin")[0]; byte[] blob = File.ReadAllBytes(key);
        var migration = Profile("keep"); migration["protocol"] = "responses";
        saved = store.SaveConfig(Config(migration));
        Check((int)AiData.Object(saved)["version"] == 3 && (string)PublicProfile(saved)["auth_type"] == "bearer" && (string)PublicProfile(saved)["model_catalog_mode"] == "standard", "v3 public config exposes both modes");
        Check(Convert.ToBase64String(blob) == Convert.ToBase64String(File.ReadAllBytes(key)) && store.Resolve("main").Key == Secret, "v3 migration keeps the immutable DPAPI blob");
        store.CacheModels(store.Resolve("main"), AiModels.NormalizeCatalog(AiData.Object(AiData.Array(fixtures["catalogs"])[0])["wire"]));
        var changed = Profile("keep"); changed["auth_type"] = "x_api_key";
        Fault(() => store.SaveConfig(Config(changed)), "invalid_configuration", "auth mode changes require a new credential");
        changed["key_action"] = "replace"; changed["api_key"] = Secret;
        saved = store.SaveConfig(Config(changed));
        Check(AiData.Array(PublicProfile(saved)["model_catalog"]).Length == 0 && PublicProfile(saved)["models_fetched_at"] == null && store.Resolve("main").Key == Secret, "auth change invalidates catalog and stores the explicitly supplied key");
        store.CacheModels(store.Resolve("main"), AiModels.NormalizeCatalog(AiData.Object(AiData.Array(fixtures["catalogs"])[1])["wire"]));
        changed["model_catalog_mode"] = "codex"; changed["key_action"] = "keep"; changed.Remove("api_key"); saved = store.SaveConfig(Config(changed));
        Check(AiData.Array(PublicProfile(saved)["model_catalog"]).Length == 0 && store.Resolve("main").ModelCatalogMode == "codex", "catalog mode change invalidates old cache");
        key = Directory.GetFiles(Path.Combine(data, "ai"), "key-*.bin")[0]; blob = File.ReadAllBytes(key);
        string path = Path.Combine(data, "ai", "ai-config.json"), before = File.ReadAllText(path);
        Fault(() => store.SaveConfig(Config(legacy, 2)), "invalid_configuration", "older writer cannot discard stored v3 fields");
        foreach (string missing in new string[] { "auth_type", "model_catalog_mode" }) {
            var invalid = Profile("keep"); invalid.Remove(missing); Fault(() => store.SaveConfig(Config(invalid)), "invalid_configuration", "v3 requires explicit " + missing);
        }
        foreach (string protocol in new string[] { "responses", "chat_completions" }) {
            var invalid = Profile("keep"); invalid["protocol"] = protocol; invalid["auth_type"] = "x_api_key";
            Fault(() => store.SaveConfig(Config(invalid)), "invalid_configuration", protocol + " rejects x_api_key authentication");
        }
        var reasoning = Profile("keep"); reasoning["reasoning"] = SyncJson.Map("mode", "on");
        Fault(() => store.SaveConfig(Config(reasoning)), "invalid_configuration", "Messages rejects extra reasoning configuration");
        var invalidUrl = Profile("keep"); invalidUrl["base_url"] = "https://relay.invalid/v1/messages";
        Fault(() => store.SaveConfig(Config(invalidUrl)), "invalid_configuration", "Messages operation URL cannot become a saved API prefix");
        Check(File.ReadAllText(path) == before && Convert.ToBase64String(blob) == Convert.ToBase64String(File.ReadAllBytes(key)), "rejected saves preserve committed config and encrypted key bytes");
        var read = new AiStore(data); Check((int)AiData.Object(read.ReadConfig())["version"] == 3 && read.Resolve("main").AuthType == "x_api_key", "v3 disk read restores native modes");
    }
    private static async Task Messages()
    {
        var handler = new Handler { Source = SyncJson.Encode(Complete) };
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(2), TimeSpan.FromSeconds(2))) {
            foreach (string auth in new string[] { "bearer", "x_api_key" }) {
                var request = Request(); string original = SyncJson.Encode(request);
                var reply = AiData.Object(await http.Generate(Endpoint(auth), "intent", request, CancellationToken.None));
                Check(handler.Url == "https://relay.invalid/api/v1/messages" && handler.Method == "POST" && handler.Version == "2023-06-01", "Messages uses saved prefix and API version");
                Check(auth == "bearer" ? handler.Auth == "Bearer " + Secret && handler.ApiKey == "" : handler.Auth == "" && handler.ApiKey == Secret, auth + " sends exactly one credential header");
                Check(handler.Body == SyncJson.Encode(request["body"]) && original == SyncJson.Encode(request), "Messages sends only the validated body without mutation or JSON/reasoning extras");
                Check(!SyncJson.Encode(reply).Contains("private-thinking") && AiData.Array(AiData.Object(reply["response"])["content"]).Length == 1, "intent response never forwards thinking blocks");
                Check(AiData.Get(AiData.Object(reply["timing"]), "first_text_ms") == null, "intent does not expose answer first-text timing");
            }
            foreach (string key in new string[] { "truncated", "tool" }) {
                handler.Source = SyncJson.Encode(AiData.Object(fixtures["messages"])[key]);
                await Fault(() => http.Generate(Endpoint(), "invalid", Request(), CancellationToken.None), "invalid_response", key + " shared Messages fixture cannot complete intent");
            }
            foreach (string field in new string[] { "incomplete_details", "status", "function_call", "refusal", "tool_calls" }) {
                var incomplete = AiData.Object(AiData.Clone(Complete)); incomplete[field] = field == "tool_calls" ? (object)new object[] { SyncJson.Map("id", "unsafe") } : "incomplete";
                handler.Source = SyncJson.Encode(incomplete);
                await Fault(() => http.Generate(Endpoint(), "invalid_complete", Request(), CancellationToken.None), "invalid_response", "completed Messages rejects contradictory " + field);
            }
            handler.Source = SyncJson.Encode(Complete);
            string plainText = ""; var answer = AiData.Object(await http.Generate(Endpoint(), "plain_answer", Request(), CancellationToken.None, "answer", value => plainText += value));
            Check((string)answer["text"] == plainText && plainText.Trim().Length > 0 && !SyncJson.Encode(answer).Contains("private-thinking"), "nonstream answer validates completion and emits sanitized text once");
            foreach (string field in new string[] { "response_format", "text", "reasoning", "thinking", "tools" }) {
                var request = Request(); AiData.Object(request["body"])[field] = SyncJson.Map();
                await Fault(() => http.Generate(Endpoint(), "unsafe", request, CancellationToken.None), "invalid_configuration", "Messages rejects " + field + " before transport");
            }
            var bad = Request(); AiData.Object(bad["body"])["max_tokens"] = 2048;
            await Fault(() => http.Generate(Endpoint(), "unsafe", bad, CancellationToken.None), "invalid_configuration", "Messages token limit is fixed at 4096");
            bad = Request(); AiData.Object(AiData.Array(AiData.Object(bad["body"])["messages"])[0])["role"] = "system";
            await Fault(() => http.Generate(Endpoint(), "unsafe", bad, CancellationToken.None), "invalid_configuration", "Messages conversation roles exclude embedded system/tool roles");
            await Fault(() => http.Generate(Endpoint(), "unsafe", Request(true), CancellationToken.None), "invalid_configuration", "intent always rejects streaming");
            await Fault(() => http.Models(Endpoint("x_api_key", "standard", "responses"), CancellationToken.None), "invalid_configuration", "native endpoint validation also rejects incompatible auth");
        }
    }
    private static async Task Streaming()
    {
        var handler = new Handler { Source = Stream(), Media = "text/event-stream", Chunk = 1 };
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(2), TimeSpan.FromSeconds(2))) {
            string deltas = ""; var reply = AiData.Object(await http.Generate(Endpoint(), "answer", Request(true), CancellationToken.None, "answer", value => deltas += value));
            Check((string)reply["text"] == "你好🌿完成" && deltas == "你好🌿完成" && !SyncJson.Encode(reply).Contains("private"), "full fragmented Messages lifecycle emits only text blocks and completes once");
            string valid = Start() + Block(0, "partial") + End();
            var invalid = new string[] {
                Start() + Block(0, "partial"), Start() + Block(0, "partial") + Frame("message_stop"),
                valid.Replace("end_turn", "max_tokens"), valid.Replace("end_turn", "tool_use"), valid.Replace("end_turn", "refusal"),
                Block(0, "partial") + End(), Start() + Start() + Block(0, "partial") + End(),
                Start() + Frame("content_block_start", "index", 0, "content_block", SyncJson.Map("type", "tool_use", "input", SyncJson.Map())),
                Start() + Frame("content_block_start", "index", 1, "content_block", SyncJson.Map("type", "text", "text", "out of order")),
                Start() + Frame("content_block_delta", "index", 0, "delta", SyncJson.Map("type", "text_delta", "text", "missing start")),
                valid.Replace("text_delta", "input_json_delta"), valid.Replace("content_block_stop", "unknown_block_stop"),
                Start() + Block(0, "partial") + Frame("error", "error", SyncJson.Map("type", "overloaded_error", "message", Secret)),
                valid.Replace("event: message_delta", "event: wrong"), valid.Replace("\"text\":\"partial\"", "\"text\":\"\\ud83d\"")
            };
            foreach (string source in invalid) {
                handler.Source = source; await Fault(() => http.Generate(Endpoint(), "broken", Request(true), CancellationToken.None, "answer"), "invalid_response", "malformed, refused, tool, truncated or out-of-order Messages stream fails safely");
            }
            foreach (string source in new string[] {
                valid.Replace("event: message_delta", "event: message"),
                Start() + Block(0, "partial") + Frame("message_delta", "delta", SyncJson.Map("stop_reason", "end_turn", "incomplete_details", SyncJson.Map())) + Frame("message_stop"),
                Start() + Block(0, "partial") + Frame("message_delta", "delta", SyncJson.Map("stop_reason", "end_turn", "status", "incomplete")) + Frame("message_stop"),
                Start() + Block(0, "partial") + Frame("message_delta", "delta", SyncJson.Map("stop_reason", "end_turn"), "incomplete_details", SyncJson.Map()) + Frame("message_stop"),
                Start() + Frame("content_block_start", "index", 0, "content_block", SyncJson.Map("type", "text", "text", "partial", "function_call", SyncJson.Map())) + Frame("content_block_stop", "index", 0) + End(),
                Start() + Frame("content_block_start", "index", 0, "content_block", SyncJson.Map("type", "redacted_thinking", "data", "private")) + Frame("content_block_delta", "index", 0, "delta", SyncJson.Map("type", "thinking_delta", "thinking", "not text"))
            }) {
                handler.Source = source; await Fault(() => http.Generate(Endpoint(), "unsafe_stream", Request(true), CancellationToken.None, "answer"), "invalid_response", "Messages stream rejects contradictory completion and hidden tool/delta metadata");
            }
            using (var cancel = new CancellationTokenSource()) {
                cancel.Cancel(); int previous = handler.Calls;
                await Fault(() => http.Generate(Endpoint(), "cancelled", Request(true), cancel.Token, "answer"), "cancelled", "Messages preserves preflight cancellation");
                Check(handler.Calls == previous, "cancelled stream sends no credential");
            }
        }
        handler = new Handler { Stalled = true, Media = "text/event-stream" };
        using (var http = new AiHttp(handler, TimeSpan.FromMilliseconds(60), TimeSpan.FromMilliseconds(60))) {
            await Fault(() => http.Generate(Endpoint(), "timeout", Request(true), CancellationToken.None, "answer"), "network_error", "Messages total deadline interrupts a stalled body");
            Check(handler.StreamDisposed, "timed-out Messages stream is disposed");
            using (var cancel = new CancellationTokenSource()) {
                cancel.CancelAfter(15);
                await Fault(() => http.Generate(Endpoint(), "cancel", Request(true), cancel.Token, "answer"), "cancelled", "Messages caller cancellation remains distinct from timeout");
            }
        }
    }
    private static async Task Bridge(string root)
    {
        var handler = new Handler { Source = Stream(), Media = "text/event-stream", Chunk = 3 };
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(2), TimeSpan.FromSeconds(2)))
        using (var bridge = new AiBridge(new AiStore(Path.Combine(root, "v181-bridge")), http)) {
            Func<string, object, string> command = (action, payload) => SyncJson.Encode(SyncJson.Map("action", action, "body", payload));
            var capability = AiData.Object(AiData.Object(SyncJson.Decode(await bridge.Invoke(command("capabilities", SyncJson.Map()), () => true)))["data"]);
            object[] features = AiData.Array(capability["features"]);
            Check((int)capability["version"] == 2 && Array.IndexOf(features, "relay_v3") >= 0 && Array.IndexOf(features, "anthropic_messages") >= 0 && Array.IndexOf(features, "auth_modes") >= 0 && Array.IndexOf(features, "codex_models") >= 0, "capabilities retain bridge version 2 and advertise all relay features");
            Check((bool)SyncJson.Decode(await bridge.Invoke(command("config.save", Config(Profile())), () => true))["ok"], "bridge saves a v3 profile");
            var events = new List<object>(); var body = SyncJson.Map("profile_id", "main", "request_id", "bridge_answer", "request", Request(true), "purpose", "answer");
            var reply = SyncJson.Decode(await bridge.Invoke(command("chat.generate", body), () => true, value => events.Add(value)));
            Check((bool)reply["ok"] && Object.Equals(AiData.Object(events[events.Count - 1])["type"], "complete") && !SyncJson.Encode(events.ToArray()).Contains("private"), "bridge emits ordered complete with no thinking content");
            handler.Source = Start() + Block(0, "partial"); events.Clear();
            reply = SyncJson.Decode(await bridge.Invoke(command("chat.generate", body), () => true, value => events.Add(value)));
            Check(!(bool)reply["ok"] && Object.Equals(AiData.Object(events[events.Count - 1])["type"], "error"), "truncated Messages stream ends in bridge error, never complete");
            handler.Status = 404; events.Clear();
            reply = SyncJson.Decode(await bridge.Invoke(command("chat.generate", body), () => true, value => events.Add(value)));
            Check(Object.Equals(AiData.Object(reply["error"])["code"], "endpoint_or_model_not_found") && Object.Equals(AiData.Object(AiData.Object(events[events.Count - 1])["data"])["code"], "endpoint_or_model_not_found"), "bridge preserves sanitized 404 code in RPC and events");
        }
    }
    private sealed class Handler : HttpMessageHandler
    {
        internal string Source = "{}", Media = "application/json", Url, Method, Auth, ApiKey, Version, Body;
        internal int Status = 200, Chunk = 1024, Calls; internal bool Stalled, StreamDisposed, RequiresCodex;
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
        {
            Calls++; Url = request.RequestUri.AbsoluteUri; Method = request.Method.Method;
            Auth = request.Headers.Authorization == null ? "" : request.Headers.Authorization.ToString();
            ApiKey = Header(request, "x-api-key"); Version = Header(request, "anthropic-version"); Body = request.Content == null ? "" : await request.Content.ReadAsStringAsync();
            int status = Status;
            if (RequiresCodex && Method == "POST") {
                var body = SyncJson.Decode(Body);
                if (!Object.Equals(body["stream"], true) || !Object.Equals(body["store"], false) || body.ContainsKey("text") || Header(request, "Accept") != "text/event-stream")
                    status = 400;
            }
            var result = new HttpResponseMessage((HttpStatusCode)status) { Content = new StreamContent(new Bytes(SyncJson.Utf8.GetBytes(Source), Chunk, Stalled, () => StreamDisposed = true)) };
            result.Content.Headers.ContentType = new MediaTypeHeaderValue(Media); return result;
        }
        private static string Header(HttpRequestMessage request, string name)
        { IEnumerable<string> values; return request.Headers.TryGetValues(name, out values) ? String.Join(",", values) : ""; }
    }
    private sealed class Bytes : MemoryStream
    {
        private readonly int chunk; private readonly bool stalled; private readonly Action disposed;
        internal Bytes(byte[] bytes, int chunk, bool stalled, Action disposed) : base(bytes) { this.chunk = chunk; this.stalled = stalled; this.disposed = disposed; }
        public override Task<int> ReadAsync(byte[] buffer, int offset, int count, CancellationToken token)
        { return stalled ? new TaskCompletionSource<int>().Task : base.ReadAsync(buffer, offset, Math.Min(count, chunk), token); }
        protected override void Dispose(bool disposing) { if (disposing) disposed(); base.Dispose(disposing); }
    }
}
