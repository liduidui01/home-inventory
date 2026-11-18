using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Threading;
using System.Threading.Tasks;
using HomeInventory.Desktop;

// Provider traffic is replaced by in-memory streams, including stalls and broken frames.
internal static class AiStreamingProbe
{
    private static int count;
    private const string Text = "合成橘子🍊，还有5个。";
    internal static int Run(string root) { count = 0; RunAsync(root).GetAwaiter().GetResult(); return count; }
    private static void Check(bool condition, string message)
    { if (!condition) throw new Exception("FAILED STREAM " + message); count++; Console.WriteLine("PASS STREAM " + message); }
    private static AiEndpoint Endpoint(string protocol, bool compatible = false)
    { return new AiEndpoint("main", "https://synthetic.invalid/v1", "synthetic-model", protocol, "synthetic-key", compatible); }
    private static Dictionary<string, object> Request(string protocol, bool stream = true)
    {
        var messages = new object[] { SyncJson.Map("role", "user", "content", "合成问题") };
        return SyncJson.Map("path", protocol == "responses" ? "/responses" : "/chat/completions", "body", protocol == "responses"
            ? SyncJson.Map("model", "synthetic-model", "instructions", "合成助手", "input", messages, "store", false, "stream", stream)
            : SyncJson.Map("model", "synthetic-model", "messages", new object[] { SyncJson.Map("role", "system", "content", "合成助手"), messages[0] }, "stream", stream));
    }
    private static Dictionary<string, object> Full(string protocol, string text)
    { return protocol == "responses" ? SyncJson.Map("status", "completed", "output", new object[] { SyncJson.Map("type", "message", "role", "assistant", "content", new object[] { SyncJson.Map("type", "output_text", "text", text) }) })
        : SyncJson.Map("choices", new object[] { SyncJson.Map("index", 0, "finish_reason", "stop", "message", SyncJson.Map("role", "assistant", "content", text, "reasoning_content", "private-reasoning-never-forward")) }); }
    private static string Chat(string text, object finish = null, object extra = null)
    { return "data: " + SyncJson.Encode(SyncJson.Map("choices", new object[] { SyncJson.Map("index", 0, "delta", extra ?? SyncJson.Map("content", text), "finish_reason", finish) })) + "\n\n"; }
    private static string Completed(string text)
    { return "event: response.completed\r\ndata: " + SyncJson.Encode(SyncJson.Map("type", "response.completed", "response", Full("responses", text))) + "\r\n\r\n"; }
    private static string Delta(string text)
    { return "data: " + SyncJson.Encode(SyncJson.Map("type", "response.output_text.delta", "delta", text)) + "\n\n"; }
    private static string Stream(string protocol, string text)
    { return protocol == "responses" ? ": heartbeat\r\n\r\ndata: {\"type\":\"response.reasoning_text.delta\",\"delta\":\"private-reasoning-never-forward\"}\n\n" + Delta(text) + Completed(text)
        : ": heartbeat\n\n" + Chat("", null, SyncJson.Map("reasoning_content", "private-reasoning-never-forward")) + Chat(text) + Chat("", "stop") + "data: {\"choices\":[],\"usage\":{\"total_tokens\":3}}\n\ndata: [DONE]\n\n"; }
    private static async Task Fault(Func<Task<object>> call, string expected, string label)
    { try { await call().ConfigureAwait(false); } catch (AiFault error) { Check(error.Code == expected && error.Message == expected, label); return; } throw new Exception("Missing fault " + label); }
    private static async Task RunAsync(string root)
    {
        foreach (string protocol in new string[] { "responses", "chat_completions" }) {
            var handler = new Handler(); using (var http = new AiHttp(handler, TimeSpan.FromSeconds(2), TimeSpan.FromSeconds(2))) {
                foreach (int chunk in new int[] { 1, 2, 7, 16384 }) {
                    string wire = Stream(protocol, Text);
                    if (protocol == "responses") wire = wire.Replace("data: {\"type\":", "data: {\n" + "data: \"type\":");
                    var source = new Bytes(SyncJson.Utf8.GetBytes(wire), chunk, true); handler.Source = source;
                    string delivered = ""; var result = AiData.Object(await http.Generate(Endpoint(protocol), "unicode", Request(protocol), CancellationToken.None, "answer", text => delivered += text).ConfigureAwait(false));
                    Check((string)result["text"] == Text && delivered == Text && source.Disposed, protocol + " Unicode split/multiline data and early completion chunk " + chunk);
                    Check(!SyncJson.Encode(result).Contains("private-reasoning"), protocol + " sanitized response excludes reasoning");
                    var timing = AiData.Object(result["timing"]);
                    Check(timing.Count == 6 && Convert.ToInt64(timing["request_bytes"]) > 0 && Convert.ToInt64(timing["response_bytes"]) > 0 &&
                        Convert.ToInt64(timing["first_text_ms"]) <= Convert.ToInt64(timing["total_ms"]) && timing["first_body_ms"] != null && timing["headers_ms"] != null,
                        protocol + " six monotonic timing fields");
                }
                handler.Source = new Bytes(SyncJson.Utf8.GetBytes("\ufeff" + Stream(protocol, Text).Replace("\r\n", "\n").Replace("\n", "\r")), 3);
                var cr = AiData.Object(await http.Generate(Endpoint(protocol), "cr_bom", Request(protocol), CancellationToken.None, "answer"));
                Check((string)cr["text"] == Text, protocol + " accepts CR-only lines and an initial UTF8 BOM");
                string compatibleFrames = protocol == "responses"
                    ? "data: {\"type\":\"response.queued\"}\n\ndata: {\"type\":\"response.output_text.annotation.added\",\"annotation\":{\"synthetic\":true}}\n\n" + Stream(protocol, Text)
                    : Chat(Text) + Chat("", "stop") + Chat("", null, SyncJson.Map("content", "", "role", null, "tool_calls", new object[0])) + "data: {\"choices\":[],\"usage\":{}}\n\ndata: [DONE]\n\n";
                handler.Source = new Bytes(SyncJson.Utf8.GetBytes(compatibleFrames), 7);
                var compatibleResult = AiData.Object(await http.Generate(Endpoint(protocol), "metadata", Request(protocol), CancellationToken.None, "answer"));
                Check((string)compatibleResult["text"] == Text, protocol + " ignores safe metadata or empty post-stop deltas without inventing text");
                handler.Media = "application/json"; handler.Source = new Bytes(SyncJson.Utf8.GetBytes(SyncJson.Encode(Full(protocol, Text))), 7);
                var plain = AiData.Object(await http.Generate(Endpoint(protocol, true), "plain", Request(protocol, false), CancellationToken.None, "answer").ConfigureAwait(false));
                Check((string)plain["text"] == Text && !SyncJson.Encode(plain).Contains("private-reasoning"), protocol + " explicit nonstream answer validates and sanitizes");
                if (protocol == "chat_completions") {
                    var legacy = Full(protocol, Text); var choice = AiData.Object(AiData.Array(legacy["choices"])[0]); choice.Remove("index");
                    AiData.Object(choice["message"])["tool_calls"] = new object[0];
                    handler.Source = new Bytes(SyncJson.Utf8.GetBytes(SyncJson.Encode(legacy)), 7);
                    var accepted = AiData.Object(await http.Generate(Endpoint(protocol, true), "legacy_answer", Request(protocol, false), CancellationToken.None, "answer"));
                    Check((string)accepted["text"] == Text, "nonstream single choice permits omitted index and an empty tools array");
                }
                await Fault(() => http.Generate(Endpoint(protocol), "wrong_media", Request(protocol), CancellationToken.None, "answer"), "stream_unsupported", protocol + " non-SSE response does not auto-retry");
                handler.Media = "text/event-stream";
                foreach (int status in new int[] { 400, 415, 422 }) {
                    handler.Status = status;
                    await Fault(() => http.Generate(Endpoint(protocol), "rejected", Request(protocol), CancellationToken.None, "answer"), "provider_rejected_request", protocol + " HTTP " + status + " does not misdiagnose model or parameter errors as unsupported streaming");
                }
                handler.Status = 200;
                await Fault(() => http.Generate(Endpoint(protocol), "intent_stream", Request(protocol), CancellationToken.None), "invalid_configuration", protocol + " intent cannot stream partial plans");
                await Fault(() => http.Generate(Endpoint(protocol, true), "compat_stream", Request(protocol), CancellationToken.None, "answer"), "invalid_configuration", protocol + " compatibility requires preselected nonstream");
                var wrong = Request(protocol); AiData.Object(wrong["body"])["model"] = "other-model";
                await Fault(() => http.Generate(Endpoint(protocol), "wrong_model", wrong, CancellationToken.None, "answer"), "invalid_configuration", protocol + " streaming preserves exact saved model guard");
                var formatted = Request(protocol); AiData.Object(formatted["body"])[protocol == "responses" ? "text" : "response_format"] = protocol == "responses"
                    ? (object)SyncJson.Map("format", SyncJson.Map("type", "json_object")) : SyncJson.Map("type", "json_object");
                await Fault(() => http.Generate(Endpoint(protocol), "wrong_format", formatted, CancellationToken.None, "answer"), "invalid_configuration", protocol + " answer cannot smuggle structured format");
                foreach (string invalid in InvalidStreams(protocol)) {
                    handler.Source = new Bytes(SyncJson.Utf8.GetBytes(invalid), 3);
                    await Fault(() => http.Generate(Endpoint(protocol), "bad_stream", Request(protocol), CancellationToken.None, "answer"), "invalid_response", protocol + " incomplete/refusal/tool/invalid frame rejected");
                }
                handler.Source = new Bytes(new byte[] { 0xc3, 0x28 }, 1);
                await Fault(() => http.Generate(Endpoint(protocol), "bad_utf8", Request(protocol), CancellationToken.None, "answer"), "invalid_response", protocol + " invalid UTF8 cannot become text");
                handler.Source = new Bytes(new byte[] { 0xf0, 0x9f }, 1);
                await Fault(() => http.Generate(Endpoint(protocol), "short_utf8", Request(protocol), CancellationToken.None, "answer"), "invalid_response", protocol + " EOF with incomplete UTF8 cannot complete");
                var oversized = new byte[AiData.Limit + 1]; for (int i = 0; i < oversized.Length; i++) oversized[i] = (byte)':';
                handler.Source = new Bytes(oversized, 16384);
                await Fault(() => http.Generate(Endpoint(protocol), "oversize", Request(protocol), CancellationToken.None, "answer"), "invalid_response", protocol + " every response byte counts toward eight MiB");
                handler.Media = "application/json";
                foreach (string broken in new string[] { "{}", SyncJson.Encode(Full(protocol, " ")), protocol == "responses" ? "{\"status\":\"incomplete\",\"output\":[]}" : "{\"choices\":[{\"finish_reason\":\"length\",\"message\":{\"role\":\"assistant\",\"content\":\"partial\"}}]}" }) {
                    handler.Source = new Bytes(SyncJson.Utf8.GetBytes(broken), 5);
                    await Fault(() => http.Generate(Endpoint(protocol, true), "bad_plain", Request(protocol, false), CancellationToken.None, "answer"), "invalid_response", protocol + " nonstream partial answer is not successful");
                }
            }
        }
        var fallbackHandler = new Handler { Source = new Bytes(SyncJson.Utf8.GetBytes(Completed(Text)), 2) };
        using (var http = new AiHttp(fallbackHandler, TimeSpan.FromSeconds(2), TimeSpan.FromSeconds(2))) {
            string text = ""; await http.Generate(Endpoint("responses"), "no_deltas", Request("responses"), CancellationToken.None, "answer", value => text += value);
            Check(text == Text, "completed Responses output supplies missing deltas once");
        }
        var heartbeat = new Handler { Source = new Heartbeats() };
        using (var http = new AiHttp(heartbeat, TimeSpan.FromMilliseconds(100), TimeSpan.FromMilliseconds(100))) {
            await Fault(() => http.Generate(Endpoint("responses"), "heartbeat", Request("responses"), CancellationToken.None, "answer"), "network_error", "heartbeats cannot extend overall deadline");
        }
        await Bridge(root).ConfigureAwait(false);
    }
    private static IEnumerable<string> InvalidStreams(string protocol)
    {
        yield return "data: {broken}\n\n";
        if (protocol == "chat_completions") {
            yield return Chat("partial"); yield return Chat("partial", "stop"); yield return "data: [DONE]\n\n";
            yield return Chat("partial", "length") + "data: [DONE]\n\n";
            yield return Chat("", null, SyncJson.Map("refusal", "denied"));
            yield return Chat("", "tool_calls", SyncJson.Map("tool_calls", new object[] { SyncJson.Map("id", "one") }));
            yield return "data: {\"choices\":[{\"index\":1,\"delta\":{\"content\":\"wrong\"},\"finish_reason\":\"stop\"}]}\n\ndata: [DONE]\n\n";
            yield return Chat("first", "stop") + Chat("late") + "data: [DONE]\n\n";
            yield return "data: {\"choices\":[{\"index\":0,\"delta\":{\"content\":\"\\ud83d\"},\"finish_reason\":null}]}\n\n";
            yield return Chat("partial", "content_filter");
            yield return Chat("", null, SyncJson.Map("function_call", SyncJson.Map("name", "not-allowed")));
        } else {
            yield return Delta("partial"); yield return Delta("first") + Completed("different");
            yield return "data: {\"type\":\"response.output_text.done\",\"text\":\"not completed\"}\n\n";
            yield return "data: {\"type\":\"response.failed\"}\n\n";
            yield return "data: {\"type\":\"response.refusal.delta\",\"delta\":\"denied\"}\n\n";
            yield return "data: {\"type\":\"response.output_item.added\",\"item\":{\"type\":\"function_call\"}}\n\n";
            yield return "event: wrong\ndata: {\"type\":\"response.output_text.delta\",\"delta\":\"wrong\"}\n\n";
            yield return "data: {\"type\":\"response.completed\",\"response\":{\"status\":\"completed\",\"output\":[{\"type\":\"function_call\"}]}}\n\n";
            yield return "data: {\"type\":\"response.incomplete\"}\n\n";
            yield return "data: {\"type\":\"response.output_text.delta\",\"delta\":\"\\ud83d\"}\n\n";
            yield return "data: {\"type\":\"response.output_text.delta\",\"type\":\"response.completed\",\"delta\":\"ambiguous\"}\n\n";
            yield return "data: {\"type\":\"response.unknown_semantic_event\",\"delta\":\"not allowed\"}\n\n";
        }
    }
    private static async Task Bridge(string root)
    {
        string data = Path.Combine(root, "stream-bridge-" + Guid.NewGuid().ToString("N"));
        var handler = new Handler();
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(3), TimeSpan.FromSeconds(3)))
        using (var bridge = new AiBridge(new AiStore(data), http)) {
            var profile = SyncJson.Map("id", "main", "name", "Synthetic", "provider", "custom", "protocol", "responses", "base_url", "https://synthetic.invalid/v1", "model", "synthetic-model", "compatibility_mode", false, "key_action", "replace", "api_key", "synthetic-key");
            await bridge.Invoke(Command("config.save", SyncJson.Map("version", 1, "active_profile_id", "main", "profiles", new object[] { profile })), () => true);
            string first = Delta("甲"), second = Delta("乙");
            var paused = new Bytes(SyncJson.Utf8.GetBytes(first + second + Completed("甲乙")), 16384, false, SyncJson.Utf8.GetByteCount(first + second));
            handler.Source = paused; var events = new List<Dictionary<string, object>>(); var secondVisible = new TaskCompletionSource<bool>();
            Action<object> listener = value => { var e = AiData.Object(value); lock (events) events.Add(e); if (Object.Equals(e["type"], "delta") && (string)AiData.Object(e["data"])["text"] == "乙") secondVisible.TrySetResult(true); };
            var pending = bridge.Invoke(Command("chat.generate", SyncJson.Map("profile_id", "main", "request_id", "timer", "purpose", "answer", "request", Request("responses"))), () => true, listener);
            Check(await Task.WhenAny(secondVisible.Task, Task.Delay(1000)) == secondVisible.Task && !pending.IsCompleted, "pending small delta flushes on timer while server stalls");
            paused.Gate.TrySetResult(true); var reply = SyncJson.Decode(await pending);
            Check((bool)reply["ok"] && (string)AiData.Object(reply["data"])["text"] == "甲乙", "ordered bridge streaming succeeds");
            ValidateEvents(events, "complete");
            var cancelled = AiData.Object(SyncJson.Decode(await bridge.Invoke(Command("chat.cancel", SyncJson.Map("request_id", "timer")), () => true))["data"]);
            Check(!(bool)cancelled["cancelled"], "terminal request cancellation returns false");
            handler.Source = new Bytes(SyncJson.Utf8.GetBytes(first + second + Completed("甲乙")), 16384, false, SyncJson.Utf8.GetByteCount(first));
            var reached = new TaskCompletionSource<bool>(); events.Clear();
            pending = bridge.Invoke(Command("chat.generate", SyncJson.Map("profile_id", "main", "request_id", "cancel", "purpose", "answer", "request", Request("responses"))), () => true,
                value => { var e = AiData.Object(value); lock (events) events.Add(e); if (Object.Equals(e["type"], "delta")) reached.TrySetResult(true); });
            Check(await Task.WhenAny(reached.Task, Task.Delay(1000)) == reached.Task, "first text arrives before full answer");
            cancelled = AiData.Object(SyncJson.Decode(await bridge.Invoke(Command("chat.cancel", SyncJson.Map("request_id", "cancel")), () => true))["data"]);
            var failed = SyncJson.Decode(await pending); Check((bool)cancelled["cancelled"] && !(bool)failed["ok"], "cancel true never becomes successful completion");
            ValidateEvents(events, "cancelled");
            handler.Source = new Bytes(SyncJson.Utf8.GetBytes(Delta("partial")), 5); events.Clear();
            failed = SyncJson.Decode(await bridge.Invoke(Command("chat.generate", SyncJson.Map("profile_id", "main", "request_id", "error", "purpose", "answer", "request", Request("responses"))), () => true, listener));
            Check(!(bool)failed["ok"], "truncated stream returns failed final RPC"); ValidateEvents(events, "error");
            string many = ""; for (int i = 0; i < 400; i++) many += Delta("x"); many += Completed(new string('x', 400));
            handler.Source = new Bytes(SyncJson.Utf8.GetBytes(many), 16384); events.Clear();
            reply = SyncJson.Decode(await bridge.Invoke(Command("chat.generate", SyncJson.Map("profile_id", "main", "request_id", "coalesce", "purpose", "answer", "request", Request("responses"))), () => true, listener));
            string joined = ""; int deltas = 0; foreach (var e in events) if (Object.Equals(e["type"], "delta")) { joined += (string)AiData.Object(e["data"])["text"]; deltas++; }
            Check((bool)reply["ok"] && joined == new string('x', 400) && deltas < 40, "rapid tiny deltas coalesce without losing text or flooding callbacks");
            ValidateEvents(events, "complete");
            handler.Media = "application/json"; handler.Source = new Bytes(SyncJson.Utf8.GetBytes("{\"synthetic\":true}"), 3); events.Clear();
            var intent = Request("responses", false); AiData.Object(intent["body"])["text"] = SyncJson.Map("format", SyncJson.Map("type", "json_object"));
            reply = SyncJson.Decode(await bridge.Invoke(Command("chat.generate", SyncJson.Map("profile_id", "main", "request_id", "intent", "request", intent)), () => true, listener));
            Check((bool)reply["ok"] && events.Count == 2 && (string)AiData.Object(events[1]["data"])["text"] == "" &&
                AiData.Object(AiData.Object(reply["data"])["timing"])["first_text_ms"] == null, "intent emits start/complete but never exposes JSON or first-text time");
            handler.Media = "text/event-stream"; handler.Source = new Bytes(SyncJson.Utf8.GetBytes(Stream("responses", Text)), 7);
            reply = SyncJson.Decode(await bridge.Invoke(Command("chat.generate", SyncJson.Map("profile_id", "main", "request_id", "throwing", "purpose", "answer", "request", Request("responses"))), () => true, value => { throw new Exception("private callback detail"); }));
            Check((bool)reply["ok"], "callback exceptions do not break transmission");
            bool cancelConfirmed = false; events.Clear();
            handler.Source = new FaultAfterCancel(delegate {
                var cancelReply = SyncJson.Decode(bridge.Invoke(Command("chat.cancel", SyncJson.Map("request_id", "cancel_fault")), () => true).GetAwaiter().GetResult());
                cancelConfirmed = (bool)AiData.Object(cancelReply["data"])["cancelled"];
            });
            failed = SyncJson.Decode(await bridge.Invoke(Command("chat.generate", SyncJson.Map("profile_id", "main", "request_id", "cancel_fault", "purpose", "answer", "request", Request("responses"))), () => true, listener));
            Check(cancelConfirmed && !(bool)failed["ok"] && Object.Equals(AiData.Object(failed["error"])["code"], "cancelled"),
                "cancel owns the gate before a concurrent invalid-response fault and wins final RPC classification");
            ValidateEvents(events, "cancelled");
            bool allowed = true; handler.Source = new Bytes(SyncJson.Utf8.GetBytes(first + second + Completed("甲乙")), 1); events.Clear();
            failed = SyncJson.Decode(await bridge.Invoke(Command("chat.generate", SyncJson.Map("profile_id", "main", "request_id", "navigation", "purpose", "answer", "request", Request("responses"))), () => allowed,
                value => { var e = AiData.Object(value); events.Add(e); if (Object.Equals(e["type"], "delta")) allowed = false; }));
            Check(!(bool)failed["ok"] && events.Count == 2, "revoked frame receives no later text or terminal payload");
        }
    }
    private static void ValidateEvents(List<Dictionary<string, object>> events, string terminal)
    { lock (events) { Check(events.Count >= 2 && Object.Equals(events[0]["type"], "start") && Object.Equals(events[events.Count - 1]["type"], terminal), "one ordered " + terminal + " terminal"); for (int i = 0; i < events.Count; i++) if (!Object.Equals(events[i]["seq"], i + 1)) throw new Exception("Event sequence skipped"); } }
    private static string Command(string action, object body) { return SyncJson.Encode(SyncJson.Map("action", action, "body", body)); }
    private sealed class Handler : HttpMessageHandler
    {
        internal Stream Source; internal string Media = "text/event-stream"; internal int Status = 200;
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
        { var response = new HttpResponseMessage((HttpStatusCode)Status) { Content = new StreamContent(Source) }; response.Content.Headers.ContentType = new MediaTypeHeaderValue(Media); return Task.FromResult(response); }
    }
    private class Bytes : Stream
    {
        private readonly byte[] bytes; private readonly int chunk, pauseAt; private readonly bool hang; private int offset;
        internal bool Disposed; internal readonly TaskCompletionSource<bool> Gate = new TaskCompletionSource<bool>();
        internal Bytes(byte[] bytes, int chunk, bool hang = false, int pauseAt = -1) { this.bytes = bytes; this.chunk = chunk; this.hang = hang; this.pauseAt = pauseAt; }
        public override bool CanRead { get { return true; } } public override bool CanSeek { get { return false; } } public override bool CanWrite { get { return false; } }
        public override long Length { get { throw new NotSupportedException(); } } public override long Position { get { return offset; } set { throw new NotSupportedException(); } }
        public override async Task<int> ReadAsync(byte[] buffer, int start, int size, CancellationToken token)
        { if (pauseAt >= 0 && offset >= pauseAt && !Gate.Task.IsCompleted) await Gate.Task.ConfigureAwait(false); if (offset == bytes.Length && hang) await Gate.Task.ConfigureAwait(false); token.ThrowIfCancellationRequested(); int n = Math.Min(size, Math.Min(chunk, bytes.Length - offset)); if (pauseAt > offset) n = Math.Min(n, pauseAt - offset); Array.Copy(bytes, offset, buffer, start, n); offset += n; return n; }
        protected override void Dispose(bool disposing) { Disposed = true; Gate.TrySetResult(true); base.Dispose(disposing); }
        public override void Flush() { } public override int Read(byte[] b, int o, int n) { throw new NotSupportedException(); } public override long Seek(long o, SeekOrigin s) { throw new NotSupportedException(); } public override void SetLength(long n) { throw new NotSupportedException(); } public override void Write(byte[] b, int o, int n) { throw new NotSupportedException(); }
    }
    private sealed class Heartbeats : Stream
    {
        public override bool CanRead { get { return true; } } public override bool CanSeek { get { return false; } } public override bool CanWrite { get { return false; } }
        public override long Length { get { throw new NotSupportedException(); } } public override long Position { get { throw new NotSupportedException(); } set { throw new NotSupportedException(); } }
        public override async Task<int> ReadAsync(byte[] b, int o, int n, CancellationToken token) { await Task.Delay(10, token).ConfigureAwait(false); b[o] = (byte)':'; b[o + 1] = b[o + 2] = 10; return 3; }
        public override void Flush() { } public override int Read(byte[] b, int o, int n) { throw new NotSupportedException(); } public override long Seek(long o, SeekOrigin s) { throw new NotSupportedException(); } public override void SetLength(long n) { throw new NotSupportedException(); } public override void Write(byte[] b, int o, int n) { throw new NotSupportedException(); }
    }
    private sealed class FaultAfterCancel : Bytes
    {
        private readonly Action cancel;
        internal FaultAfterCancel(Action cancel) : base(new byte[0], 1) { this.cancel = cancel; }
        public override Task<int> ReadAsync(byte[] buffer, int offset, int count, CancellationToken token)
        { cancel(); throw new AiFault("invalid_response"); }
    }
}
