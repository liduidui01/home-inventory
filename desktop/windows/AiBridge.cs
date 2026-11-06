using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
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
        internal Task<string> Invoke(string json, Func<bool> allowed)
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
                            result = SyncJson.Map("version", 1, "actions", new string[] { "capabilities", "config.get", "config.save", "models.list", "chat.generate", "chat.cancel", "history.load", "history.save", "history.clear" }); break;
                        case "config.get":
                            AiData.Keys(body); Check(allowed); result = Store().ReadConfig(); break;
                        case "config.save":
                            lock (requestGate) { Check(allowed); CancelAll(); result = Store().SaveConfig(body); } break;
                        case "history.load":
                            AiData.Keys(body); Check(allowed); result = Store().LoadHistory(); break;
                        case "history.save":
                            Check(allowed); result = Store().SaveHistory(body); break;
                        case "history.clear":
                            AiData.Keys(body); Check(allowed); result = Store().ClearHistory(); break;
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
                            result = await Network(action, body, allowed); break;
                        default: throw new AiFault("unsupported");
                    }
                    Check(allowed);
                    return SyncJson.Encode(SyncJson.Map("ok", true, "data", result));
                }
                catch (AiFault error) { return Failure(error.Code); }
                catch { return Failure("request_failed"); }
            });
        }
        private async Task<object> Network(string action, Dictionary<string, object> body, Func<bool> allowed)
        {
            bool generation = action == "chat.generate";
            AiData.Keys(body, generation ? new string[] { "profile_id", "request_id", "request" } : new string[] { "profile_id" });
            string id = generation ? AiData.Id(AiData.Get(body, "request_id")) : "models_" + SyncJson.Random(12);
            string profileId = AiData.Id(AiData.Get(body, "profile_id"));
            if (!await network.WaitAsync(0)) throw new AiFault("busy");
            using (var cancellation = new CancellationTokenSource())
            {
                try
                {
                    AiEndpoint endpoint;
                    lock (requestGate)
                    {
                        Check(allowed);
                        if (!requests.TryAdd(id, cancellation)) throw new AiFault("busy");
                        endpoint = Store().Resolve(profileId);
                    }
                    Check(allowed);
                    cancellation.Token.ThrowIfCancellationRequested();
                    object result = generation
                        ? await Http().Generate(endpoint, id, AiData.Object(AiData.Get(body, "request")), cancellation.Token)
                        : await Http().Models(endpoint, cancellation.Token);
                    // Completing and cancelling are serialized: cancelled:true
                    // can never race with a later successful result.
                    lock (requestGate)
                    {
                        cancellation.Token.ThrowIfCancellationRequested();
                        CancellationTokenSource removed; requests.TryRemove(id, out removed);
                        return result;
                    }
                }
                catch (OperationCanceledException) { throw new AiFault("cancelled"); }
                finally { lock (requestGate) { CancellationTokenSource removed; requests.TryRemove(id, out removed); } network.Release(); }
            }
        }
        internal void CancelAll()
        {
            lock (requestGate)
                foreach (var cancellation in requests.Values) try { cancellation.Cancel(); } catch (ObjectDisposedException) { }
        }
        private static string Failure(string code)
        {
            switch (code)
            {
                case "unavailable": case "unsupported": case "invalid_configuration": case "invalid_native_response": case "invalid_response":
                case "cancelled": case "unauthorized": case "rate_limited": case "model_not_found": case "network_error": case "storage_error": case "busy": break;
                default: code = "request_failed"; break;
            }
            return SyncJson.Encode(SyncJson.Map("ok", false, "error", SyncJson.Map("code", code)));
        }
        public void Dispose()
        {
            if (disposed) return; disposed = true; CancelAll();
            lock (services) { if (http != null) http.Dispose(); }
        }
    }
}
