using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace HomeInventory.Desktop
{
    // Not registered as a general CEF-bound object. DesktopWindow validates the
    // actual calling frame before passing a request to this service.
    internal sealed class AiBridge : IDisposable
    {
        private readonly string dataDirectory;
        private readonly object services = new object();
        private readonly object requestGate = new object();
        private readonly SemaphoreSlim network = new SemaphoreSlim(1, 1);
        private readonly ConcurrentDictionary<string, CancellationTokenSource> requests = new ConcurrentDictionary<string, CancellationTokenSource>();
        private AiStore store;
        private AiHttp http;
        private volatile bool disposed;
        internal AiBridge(string dataDirectory) { this.dataDirectory = dataDirectory; }
        internal AiBridge(AiStore store, AiHttp http) { this.store = store; this.http = http; }
        private AiStore Store()
        {
            lock (services) { if (disposed) throw new AiFault("unavailable"); return store ?? (store = new AiStore(dataDirectory)); }
        }
        private AiHttp Http()
        {
            lock (services) { if (disposed) throw new AiFault("unavailable"); return http ?? (http = new AiHttp()); }
        }
        private void Check(Func<bool> allowed)
        {
            if (disposed) throw new AiFault("unavailable");
            try { if (allowed != null && allowed()) return; } catch { }
            throw new AiFault("unauthorized");
        }
        internal Task<string> Invoke(string json, Func<bool> allowed, Action<object> onEvent = null)
        {
            return Task.Run(async delegate
            {
                try
                {
                    Check(allowed);
                    var request = AiData.Decode(json); AiData.Keys(request, "action", "body");
                    string action = AiData.Text(AiData.Get(request, "action"), 40);
                    object raw = AiData.Get(request, "body");
                    var body = raw == null ? SyncJson.Map() : AiData.Object(raw);
                    object result;
                    switch (action)
                    {
                        case "capabilities":
                            AiData.Keys(body);
                            result = SyncJson.Map("version", 2, "actions", new string[] { "capabilities", "config.get", "config.save", "config.select", "models.list", "chat.generate", "chat.cancel", "history.load", "history.save", "history.clear", "state.load", "state.save" },
                                "features", new string[] { "reasoning", "model_catalog", "streaming", "timing", "history_v2", "history_v3", "history_v4", "assistant_state", "organizer_full", "chat_selection", "relay_v3", "anthropic_messages", "auth_modes", "codex_models" },
                                "stream_events", new string[] { "start", "delta", "complete", "error", "cancelled" }); break;
                        case "config.get":
                            AiData.Keys(body); Check(allowed); result = Store().ReadConfig(); break;
                        case "config.save":
                            lock (requestGate) { Check(allowed); CancelAll(); result = Store().SaveConfig(body); } break;
                        case "config.select":
                            lock (requestGate) { Check(allowed); CancelAll(); result = Store().SelectConfig(body); } break;
                        case "history.load":
                            AiData.Keys(body); Check(allowed); result = Store().LoadHistory(); break;
                        case "history.save":
                            Check(allowed); result = Store().SaveHistory(body); break;
                        case "history.clear":
                            AiData.Keys(body); Check(allowed); result = Store().ClearHistory(); break;
                        case "state.load":
                            AiData.Keys(body); Check(allowed); result = Store().AssistantState(null); break;
                        case "state.save":
                            Check(allowed); result = Store().AssistantState(body); break;
                        case "chat.cancel":
                            AiData.Keys(body, "request_id");
                            string cancelId = AiData.Id(AiData.Get(body, "request_id"));
                            bool cancelled;
                            lock (requestGate)
                            {
                                CancellationTokenSource pending;
                                cancelled = requests.TryGetValue(cancelId, out pending);
                                if (cancelled) try { pending.Cancel(); } catch (ObjectDisposedException) { cancelled = false; }
                            }
                            result = SyncJson.Map("request_id", cancelId, "cancelled", cancelled); break;
                        case "models.list": case "chat.generate":
                            result = await Network(action, body, allowed, onEvent); break;
                        default: throw new AiFault("unsupported");
                    }
                    Check(allowed);
                    return SyncJson.Encode(SyncJson.Map("ok", true, "data", result));
                }
                catch (AiFault error) { return Failure(error.Code); }
                catch { return Failure("request_failed"); }
            });
        }
        private async Task<object> Network(string action, Dictionary<string, object> body, Func<bool> allowed, Action<object> onEvent)
        {
            bool generation = action == "chat.generate";
            AiData.Keys(body, generation ? new string[] { "profile_id", "request_id", "request", "purpose" } : new string[] { "profile_id" });
            string purpose = generation && body.ContainsKey("purpose") ? AiData.Text(body["purpose"], 10, false, false) : "intent";
            if (purpose != "intent" && purpose != "answer") throw new AiFault("invalid_configuration");
            string id = generation ? AiData.Id(AiData.Get(body, "request_id")) : "models_" + SyncJson.Random(12);
            string profileId = AiData.Id(AiData.Get(body, "profile_id"));
            if (!await network.WaitAsync(0)) throw new AiFault("busy");
            using (var cancellation = new CancellationTokenSource())
            {
                AiProgress progress = null;
                try
                {
                    AiEndpoint endpoint;
                    lock (requestGate)
                    {
                        Check(allowed);
                        if (!requests.TryAdd(id, cancellation)) throw new AiFault("busy");
                        endpoint = Store().Resolve(profileId);
                        if (generation) { progress = new AiProgress(this, id, purpose, allowed, onEvent, cancellation); progress.Start(); }
                    }
                    Check(allowed);
                    cancellation.Token.ThrowIfCancellationRequested();
                    object result = generation
                        ? await Http().Generate(endpoint, id, AiData.Object(AiData.Get(body, "request")), cancellation.Token, purpose, progress.Delta)
                        : await Http().Models(endpoint, cancellation.Token);
                    // Completing and cancelling are serialized: cancelled:true
                    // can never race with a later successful result.
                    lock (requestGate)
                    {
                        Check(allowed);
                        cancellation.Token.ThrowIfCancellationRequested();
                        if (!generation) {
                            var reply = AiData.Object(result);
                            reply["config"] = Store().CacheModels(endpoint, AiData.Get(reply, "response"));
                        }
                        if (generation) {
                            var reply = AiData.Object(result);
                            progress.Complete(purpose == "answer" ? (string)reply["text"] : "", reply["timing"]);
                        }
                        CancellationTokenSource removed; requests.TryRemove(id, out removed);
                        return result;
                    }
                }
                catch (OperationCanceledException) { if (progress != null) progress.Fail("cancelled", null); throw new AiFault("cancelled"); }
                catch (AiFault fault) {
                    string code;
                    lock (requestGate) { code = cancellation.IsCancellationRequested ? "cancelled" : fault.Code; if (progress != null) code = progress.Fail(code, fault.Timing); }
                    if (code != fault.Code) throw new AiFault(code) { Timing = fault.Timing }; throw;
                }
                catch {
                    string code;
                    lock (requestGate) { code = cancellation.IsCancellationRequested ? "cancelled" : "request_failed"; if (progress != null) code = progress.Fail(code, null); }
                    throw new AiFault(code);
                }
                finally { if (progress != null) progress.Dispose(); lock (requestGate) { CancellationTokenSource removed; requests.TryRemove(id, out removed); } network.Release(); }
            }
        }
        private sealed class AiProgress : IDisposable
        {
            private readonly AiBridge owner; private readonly string id, purpose; private readonly Func<bool> allowed;
            private readonly Action<object> callback; private readonly CancellationTokenSource cancellation;
            private readonly StringBuilder pending = new StringBuilder(); private Timer timer;
            private bool started, terminal, first = true; private int sequence;
            internal AiProgress(AiBridge owner, string id, string purpose, Func<bool> allowed, Action<object> callback, CancellationTokenSource cancellation)
            { this.owner = owner; this.id = id; this.purpose = purpose; this.allowed = allowed; this.callback = callback; this.cancellation = cancellation; }
            internal void Start()
            {
                owner.Check(allowed); started = true; Emit("start", SyncJson.Map("purpose", purpose));
                if (callback != null) timer = new Timer(Tick, null, 50, 50);
            }
            internal void Delta(string text)
            {
                lock (owner.requestGate) {
                    if (terminal) return; owner.Check(allowed); cancellation.Token.ThrowIfCancellationRequested();
                    if (purpose != "answer" || callback == null || text.Length == 0) return;
                    pending.Append(text); if (first || pending.Length >= 1024) Flush();
                }
            }
            private void Tick(object state)
            {
                lock (owner.requestGate) {
                    if (terminal || pending.Length == 0) return;
                    try { owner.Check(allowed); cancellation.Token.ThrowIfCancellationRequested(); Flush(); }
                    catch { try { cancellation.Cancel(); } catch (ObjectDisposedException) { } }
                }
            }
            private void Flush()
            { if (pending.Length > 0) { string text = pending.ToString(); pending.Clear(); first = false; Emit("delta", SyncJson.Map("text", text)); } }
            private void Emit(string type, object data)
            {
                var value = SyncJson.Map("request_id", id, "seq", ++sequence, "type", type, "data", data);
                if (callback != null) try { callback(value); } catch { }
            }
            internal void Complete(string text, object timing)
            {
                if (terminal) return; owner.Check(allowed); cancellation.Token.ThrowIfCancellationRequested(); Flush();
                terminal = true; CancellationTokenSource removed; owner.requests.TryRemove(id, out removed);
                if (timer != null) timer.Dispose(); Emit("complete", SyncJson.Map("text", text, "timing", timing));
            }
            internal string Fail(string code, object timing)
            {
                lock (owner.requestGate) {
                    code = cancellation.IsCancellationRequested ? "cancelled" : SafeCode(code);
                    if (!started || terminal) return code;
                    bool valid; try { owner.Check(allowed); valid = true; } catch { valid = false; }
                    if (valid && !cancellation.IsCancellationRequested && code != "cancelled") Flush(); else pending.Clear();
                    terminal = true; CancellationTokenSource removed; owner.requests.TryRemove(id, out removed);
                    if (timer != null) timer.Dispose();
                    var detail = SyncJson.Map("code", SafeCode(code)); if (timing != null) detail["timing"] = timing;
                    if (valid) Emit(code == "cancelled" ? "cancelled" : "error", detail);
                    return code;
                }
            }
            public void Dispose() { lock (owner.requestGate) { terminal = true; if (timer != null) timer.Dispose(); } }
        }
        internal void CancelAll()
        {
            lock (requestGate)
                foreach (var cancellation in requests.Values) try { cancellation.Cancel(); } catch (ObjectDisposedException) { }
        }
        private static string SafeCode(string code)
        {
            switch (code)
            {
                case "unavailable": case "unsupported": case "invalid_configuration": case "invalid_native_response": case "invalid_response":
                case "cancelled": case "unauthorized": case "rate_limited": case "model_not_found": case "endpoint_or_model_not_found": case "network_error": case "storage_error": case "busy": case "stream_unsupported": break;
                case "provider_rejected_request": case "quota_exceeded": case "provider_unavailable": break;
                default: code = "request_failed"; break;
            }
            return code;
        }
        private static string Failure(string code) { return SyncJson.Encode(SyncJson.Map("ok", false, "error", SyncJson.Map("code", SafeCode(code)))); }
        public void Dispose()
        {
            if (disposed) return; disposed = true; CancelAll();
            lock (services) { if (http != null) http.Dispose(); }
        }
    }
}
