using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using HomeInventory.Desktop;

// The injected transport never opens a provider connection. All local files are synthetic fixtures.
internal static class AiBridgeProbe
{
    private static int count;
    private const string Key = "synthetic-bridge-key-never-a-provider-credential";
    private static readonly Func<bool> Allowed = delegate { return true; };

    internal static int Run(string tempRoot)
    {
        count = 0;
        RunAsync(tempRoot).GetAwaiter().GetResult();
        Console.WriteLine("PASS AiBridgeProbe " + count + " checks");
        return count;
    }

    private static async Task RunAsync(string tempRoot)
    {
        await NoIo(tempRoot).ConfigureAwait(false);
        string data = Path.Combine(tempRoot, "ai-bridge-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(data, ".sync"));
        string database = Path.Combine(data, "household.sqlite"), recovery = Path.Combine(data, ".sync", "recovery.bin");
        byte[] databaseBefore = SyncJson.Utf8.GetBytes("synthetic-family-database-sentinel"), recoveryBefore = SyncJson.Utf8.GetBytes("synthetic-recovery-point-sentinel");
        File.WriteAllBytes(database, databaseBefore); File.WriteAllBytes(recovery, recoveryBefore);
        DateTime databaseWritten = File.GetLastWriteTimeUtc(database), recoveryWritten = File.GetLastWriteTimeUtc(recovery);
        var handler = new GateHandler();
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(10), TimeSpan.FromSeconds(10)))
        using (var bridge = new AiBridge(new AiStore(data), http))
        {
            var empty = Data(await Call(bridge, "config.get").ConfigureAwait(false));
            Check(((object[])empty["profiles"]).Length == 0 && empty["active_profile_id"] == null && !Directory.Exists(Path.Combine(data, "ai")),
                "reading an empty configuration does not create AI files");
            string savedJson = await Call(bridge, "config.save", Config("replace")).ConfigureAwait(false);
            var saved = Data(savedJson);
            Check((string)saved["active_profile_id"] == "main" && (bool)SyncJson.Object(((object[])saved["profiles"])[0])["has_key"] &&
                !savedJson.Contains(Key) && !savedJson.Contains("api_key") && !savedJson.Contains("secret_ref"),
                "configuration saves and returns only public profile fields");
            var restored = Data(await Call(bridge, "config.get").ConfigureAwait(false));
            Check((string)SyncJson.Object(((object[])restored["profiles"])[0])["model"] == "gpt-5.5", "configuration reads the exact saved model");

            var history = History();
            Data(await Call(bridge, "history.save", SyncJson.Map("document", history)).ConfigureAwait(false));
            var loaded = Data(await Call(bridge, "history.load").ConfigureAwait(false));
            var conversation = SyncJson.Object(((object[])loaded["conversations"])[0]);
            Check((string)SyncJson.Object(((object[])conversation["messages"])[0])["content"] == "合成消息\nsecond line" &&
                (string)SyncJson.Object(conversation["draft"])["action"] == "ask", "history round-trips text and a data-only local draft");
            var cleared = Data(await Call(bridge, "history.clear").ConfigureAwait(false));
            Check(((object[])cleared["conversations"]).Length == 0 && !File.Exists(Path.Combine(data, "ai", "history.bin")),
                "history clear removes only the encrypted local history");

            var modelResult = Data(await Call(bridge, "models.list", SyncJson.Map("profile_id", "main")).ConfigureAwait(false));
            Check(SyncJson.Object(modelResult["response"]).ContainsKey("data") && handler.LastAuthorization == "Bearer " + Key &&
                handler.LastUrl == "https://synthetic.invalid/gateway/v1/models", "models list resolves the stored profile and injects its key locally");
            var cachedProfile = SyncJson.Object(((object[])SyncJson.Object(modelResult["config"])["profiles"])[0]);
            Check(((object[])cachedProfile["model_catalog"]).Length > 0 && cachedProfile["models_fetched_at"] is string &&
                (string)cachedProfile["model"] == "gpt-5.5" && !SyncJson.Encode(modelResult["config"]).Contains(Key),
                "models reply includes the persisted public cache without changing the current model or exposing credentials");
            var generated = Data(await Call(bridge, "chat.generate", Generation("complete_request")).ConfigureAwait(false));
            Check((string)generated["request_id"] == "complete_request" && SyncJson.Object(generated["response"]).ContainsKey("data") &&
                handler.LastUrl == "https://synthetic.invalid/gateway/v1/responses", "generation returns the original request ID and raw provider JSON");

            var held = handler.BlockNext();
            Task<string> generation = Call(bridge, "chat.generate", Generation("held_request"));
            await Entered(held).ConfigureAwait(false);
            var concurrentConfig = Data(await Within(Call(bridge, "config.get"), "configuration read was blocked by generation").ConfigureAwait(false));
            Check((string)concurrentConfig["active_profile_id"] == "main" && !generation.IsCompleted,
                "configuration remains readable while generation is awaiting the network");
            var concurrentHistory = Data(await Within(Call(bridge, "history.load"), "history read was blocked by generation").ConfigureAwait(false));
            Check(((object[])concurrentHistory["conversations"]).Length == 0 && !generation.IsCompleted,
                "local history remains readable during a pending network request");
            Error(await Within(Call(bridge, "chat.generate", Generation("other_request")), "concurrent generation did not return promptly").ConfigureAwait(false), "busy",
                "a second concurrent generation reports busy");
            Error(await Within(Call(bridge, "models.list", SyncJson.Map("profile_id", "main")), "concurrent model discovery did not return promptly").ConfigureAwait(false), "busy",
                "model discovery shares the one-request network limit");
            var wrongCancel = Data(await Call(bridge, "chat.cancel", SyncJson.Map("request_id", "missing_request")).ConfigureAwait(false));
            Check(!(bool)wrongCancel["cancelled"] && !generation.IsCompleted, "cancelling an unknown request does not stop the active request");
            var cancel = Data(await Within(Call(bridge, "chat.cancel", SyncJson.Map("request_id", "held_request")), "chat.cancel was blocked").ConfigureAwait(false));
            Check((bool)cancel["cancelled"] && (string)cancel["request_id"] == "held_request", "chat.cancel finds the application request ID");
            Error(await Within(generation, "cancelled generation did not finish").ConfigureAwait(false), "cancelled", "chat.cancel ends the outstanding generation");
            Check(Volatile.Read(ref held.Cancelled) == 1, "chat.cancel reaches the injected network cancellation token");
            Data(await Call(bridge, "models.list", SyncJson.Map("profile_id", "main")).ConfigureAwait(false));
            Check(true, "a cancelled request releases the network slot");

            var reconfigured = handler.BlockNext();
            Task<string> pendingConfig = Call(bridge, "chat.generate", Generation("config_request"));
            await Entered(reconfigured).ConfigureAwait(false);
            var config = Data(await Within(Call(bridge, "config.save", Config("keep")), "config.save waited on generation").ConfigureAwait(false));
            Check((bool)SyncJson.Object(((object[])config["profiles"])[0])["has_key"], "configuration save succeeds while preserving the existing key");
            Error(await Within(pendingConfig, "config.save did not finish cancelling generation").ConfigureAwait(false), "cancelled", "config.save cancels requests using the prior configuration");
            Check(Volatile.Read(ref reconfigured.Cancelled) == 1, "configuration cancellation reaches the network token");
            var selecting = handler.BlockNext();
            Task<string> pendingSelection = Call(bridge, "chat.generate", Generation("selection_request"));
            await Entered(selecting).ConfigureAwait(false);
            var selected = Data(await Within(Call(bridge, "config.select", SyncJson.Map("profile_id", "main", "model", "gpt-5.5", "reasoning", SyncJson.Map("mode", "default"))), "config.select waited on generation").ConfigureAwait(false));
            Check((string)selected["active_profile_id"] == "main" && (bool)SyncJson.Object(((object[])selected["profiles"])[0])["has_key"], "chat model selection uses the native gate and preserves its credential");
            Error(await Within(pendingSelection, "config.select did not cancel prior generation").ConfigureAwait(false), "cancelled", "config.select cancels requests using the former model selection");
            Check(Volatile.Read(ref selecting.Cancelled) == 1, "model selection cancellation reaches the active network token");
            await CancellationCompletionRaces(bridge, handler).ConfigureAwait(false);

            int sourceAllowed = 1;
            var revoked = handler.BlockNext();
            Task<string> pendingRevocation = bridge.Invoke(Command("chat.generate", Generation("revoked_request")), delegate { return Volatile.Read(ref sourceAllowed) == 1; });
            await Entered(revoked).ConfigureAwait(false);
            Interlocked.Exchange(ref sourceAllowed, 0);
            revoked.Completion.TrySetResult(Success());
            string rejected = await Within(pendingRevocation, "revoked-source request did not finish").ConfigureAwait(false);
            Error(rejected, "unauthorized", "a response completed after source revocation exposes no model data");
            Check(!rejected.Contains("late-model-data") && !rejected.Contains("response") && !rejected.Contains(Key), "revoked-origin error contains no response or credentials");

            var disposed = handler.BlockNext();
            Task<string> pendingDisposal = Call(bridge, "chat.generate", Generation("dispose_request"));
            await Entered(disposed).ConfigureAwait(false);
            bridge.Dispose();
            Error(await Within(pendingDisposal, "disposed bridge did not cancel generation").ConfigureAwait(false), "cancelled", "disposing the bridge cancels pending generation");
            Check(Volatile.Read(ref disposed.Cancelled) == 1 && handler.Disposed, "disposing the bridge cancels the token and owns its HTTP client");
            int sentBefore = handler.Count;
            Error(await Call(bridge, "capabilities").ConfigureAwait(false), "unavailable", "disposed bridge rejects capabilities");
            Error(await Call(bridge, "config.get").ConfigureAwait(false), "unavailable", "disposed bridge rejects local operations");
            Error(await Call(bridge, "models.list", SyncJson.Map("profile_id", "main")).ConfigureAwait(false), "unavailable", "disposed bridge rejects later network operations");
            Check(handler.Count == sentBefore, "disposed operations never reach the network handler");
        }
        Check(Equal(File.ReadAllBytes(database), databaseBefore) && Equal(File.ReadAllBytes(recovery), recoveryBefore) &&
            File.GetLastWriteTimeUtc(database) == databaseWritten && File.GetLastWriteTimeUtc(recovery) == recoveryWritten,
            "all bridge operations preserve the household database and recovery point sentinels");
        Check(Directory.GetFiles(data, "*", SearchOption.TopDirectoryOnly).Length == 1 && Directory.GetFiles(Path.Combine(data, ".sync")).Length == 1,
            "AI bridge writes stay inside its dedicated AI directory");
    }

    private static async Task NoIo(string tempRoot)
    {
        string untouched = Path.Combine(tempRoot, "ai-bridge-no-io-" + Guid.NewGuid().ToString("N"));
        using (var bridge = new AiBridge(untouched))
        {
            var capabilities = Data(await Call(bridge, "capabilities").ConfigureAwait(false));
            var actions = (object[])capabilities["actions"];
            Check((int)capabilities["version"] == 2 && actions.Length == 12 && Array.IndexOf(actions, "chat.cancel") >= 0 && Array.IndexOf(actions, "config.select") >= 0 &&
                Array.IndexOf((object[])capabilities["features"], "reasoning") >= 0 && Array.IndexOf((object[])capabilities["features"], "history_v2") >= 0 &&
                Array.IndexOf((object[])capabilities["features"], "chat_selection") >= 0 && ((object[])capabilities["stream_events"]).Length == 5,
                "capabilities reports the versioned AI action contract");
            Error(await bridge.Invoke(Command("config.save", Config("replace")), delegate { return false; }).ConfigureAwait(false), "unauthorized",
                "an unauthorized source cannot save configuration");
            Error(await bridge.Invoke(Command("config.select", SyncJson.Map("profile_id", "main", "model", "gpt-5.5", "reasoning", SyncJson.Map("mode", "default"))), delegate { return false; }).ConfigureAwait(false), "unauthorized",
                "an unauthorized source cannot select a model");
            Error(await bridge.Invoke("{invalid-json-with-synthetic-diagnostic", delegate { return false; }).ConfigureAwait(false), "unauthorized",
                "source authorization happens before request parsing");
            Error(await bridge.Invoke(Command("capabilities", null), null).ConfigureAwait(false), "unauthorized", "a missing authorization callback rejects the caller");
            Error(await bridge.Invoke(Command("capabilities", null), delegate { throw new InvalidOperationException("synthetic-private-detail"); }).ConfigureAwait(false), "unauthorized",
                "authorization callback errors remain sanitized");
            Error(await Call(bridge, "not-supported").ConfigureAwait(false), "unsupported", "unknown actions return the supported error envelope");
            Check(!Directory.Exists(untouched) && !File.Exists(untouched), "capabilities and rejected callers create no directory, configuration, key or history files");
        }
        var handler = new GateHandler();
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(3), TimeSpan.FromSeconds(3)))
        using (var bridge = new AiBridge(new AiStore(untouched), http))
        {
            Data(await Call(bridge, "capabilities").ConfigureAwait(false));
            Error(await bridge.Invoke(Command("models.list", SyncJson.Map("profile_id", "main")), delegate { return false; }).ConfigureAwait(false), "unauthorized",
                "an unauthorized source cannot list provider models");
            Check(handler.Count == 0 && !Directory.Exists(untouched), "capabilities and denied network operations perform no transport or storage IO");
        }
    }

    private static async Task CancellationCompletionRaces(AiBridge bridge, GateHandler handler)
    {
        int cancellationWins = 0, completionWins = 0;
        for (int i = 0; i < 18; i++)
        {
            string id = "race_request_" + i;
            var held = handler.BlockNext();
            Task<string> generation = Call(bridge, "chat.generate", Generation(id));
            await Entered(held).ConfigureAwait(false);
            string cancelJson, generationJson;
            if (i % 3 == 0)
            {
                cancelJson = await Within(Call(bridge, "chat.cancel", SyncJson.Map("request_id", id)), "race cancellation did not finish").ConfigureAwait(false);
                Complete(held);
                generationJson = await Within(generation, "cancel-first generation did not finish").ConfigureAwait(false);
            }
            else if (i % 3 == 1)
            {
                Complete(held);
                generationJson = await Within(generation, "complete-first generation did not finish").ConfigureAwait(false);
                cancelJson = await Within(Call(bridge, "chat.cancel", SyncJson.Map("request_id", id)), "completed request cancellation did not finish").ConfigureAwait(false);
            }
            else
            {
                using (var start = new ManualResetEventSlim(false))
                {
                    var complete = Task.Run(delegate { start.Wait(); Complete(held); return true; });
                    var cancel = Task.Run(async delegate
                    {
                        start.Wait();
                        return await Call(bridge, "chat.cancel", SyncJson.Map("request_id", id)).ConfigureAwait(false);
                    });
                    start.Set();
                    cancelJson = await Within(cancel, "concurrent race cancellation did not finish").ConfigureAwait(false);
                    generationJson = await Within(generation, "concurrent race generation did not finish").ConfigureAwait(false);
                    await Within(complete, "concurrent response completion did not finish").ConfigureAwait(false);
                }
            }
            bool cancelled = (bool)Data(cancelJson)["cancelled"];
            var result = SyncJson.Decode(generationJson);
            bool ok = (bool)result["ok"];
            if (cancelled) cancellationWins++; else completionWins++;
            Check(cancelled ? !ok && Object.Equals(AiData.Get(SyncJson.Object(result["error"]), "code"), "cancelled") : ok,
                "cancel/complete race " + i + " never returns success after cancelled:true");
        }
        Check(cancellationWins > 0 && completionWins > 0, "bounded cancel/complete regression exercises both cancellation and completion outcomes");
    }

    private static void Complete(BlockedReply reply)
    {
        var response = Success();
        if (!reply.Completion.TrySetResult(response)) response.Dispose();
    }

    private static Dictionary<string, object> Config(string action)
    {
        var profile = SyncJson.Map("id", "main", "name", "Synthetic bridge profile", "provider", "custom", "protocol", "responses",
            "base_url", "https://synthetic.invalid/gateway/v1", "model", "gpt-5.5", "compatibility_mode", false, "key_action", action);
        if (action == "replace") profile["api_key"] = Key;
        return SyncJson.Map("version", 1, "active_profile_id", "main", "profiles", new object[] { profile });
    }

    private static Dictionary<string, object> Generation(string requestId)
    {
        var request = SyncJson.Map("path", "/responses", "body", SyncJson.Map("model", "gpt-5.5", "instructions", "仅输出 JSON。",
            "input", new object[] { SyncJson.Map("role", "user", "content", "合成内容") }, "store", false, "stream", false,
            "text", SyncJson.Map("format", SyncJson.Map("type", "json_object"))));
        return SyncJson.Map("profile_id", "main", "request_id", requestId, "request", request);
    }

    private static Dictionary<string, object> History()
    {
        return SyncJson.Map("version", 1, "conversations", new object[] { SyncJson.Map("id", "synthetic-conversation", "mode", "daily",
            "messages", new object[] { SyncJson.Map("id", "synthetic-message", "role", "user", "content", "合成消息\nsecond line") },
            "draft", SyncJson.Map("version", 1, "action", "ask", "reply", "请补充位置。", "document", null)) });
    }

    private static string Command(string action, Dictionary<string, object> body)
    { return SyncJson.Encode(SyncJson.Map("action", action, "body", body)); }
    private static Task<string> Call(AiBridge bridge, string action, Dictionary<string, object> body = null)
    { return bridge.Invoke(Command(action, body), Allowed); }
    private static Dictionary<string, object> Data(string json)
    {
        var envelope = SyncJson.Decode(json);
        if (!(bool)envelope["ok"]) throw new InvalidOperationException("Unexpected bridge error " + (string)SyncJson.Object(envelope["error"])["code"]);
        return SyncJson.Object(envelope["data"]);
    }
    private static void Error(string json, string expected, string message)
    {
        var envelope = SyncJson.Decode(json);
        var error = AiData.Get(envelope, "error") as Dictionary<string, object>;
        Check(envelope.Count == 2 && envelope.ContainsKey("ok") && envelope["ok"] is bool && !(bool)envelope["ok"] &&
            !envelope.ContainsKey("data") && error != null && error.Count == 1 && Object.Equals(AiData.Get(error, "code"), expected) &&
            !json.Contains(Key) && !json.Contains("synthetic-private-detail"), message);
    }
    private static async Task<T> Within<T>(Task<T> task, string message)
    {
        if (await Task.WhenAny(task, Task.Delay(3000)).ConfigureAwait(false) != task) throw new TimeoutException(message);
        return await task.ConfigureAwait(false);
    }
    private static async Task Entered(BlockedReply reply)
    { await Within(reply.Entered.Task, "AI bridge transport did not start").ConfigureAwait(false); }
    private static bool Equal(byte[] first, byte[] second)
    {
        if (first.Length != second.Length) return false;
        for (int i = 0; i < first.Length; i++) if (first[i] != second[i]) return false;
        return true;
    }
    private static void Check(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException("FAILED AI BRIDGE " + message);
        count++; Console.WriteLine("PASS AI BRIDGE " + message);
    }
    private static HttpResponseMessage Success()
    { return new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent("{\"data\":[{\"id\":\"gpt-5.5\"}],\"synthetic\":\"late-model-data\"}") }; }

    private sealed class BlockedReply
    {
        internal readonly TaskCompletionSource<bool> Entered = new TaskCompletionSource<bool>();
        internal readonly TaskCompletionSource<HttpResponseMessage> Completion = new TaskCompletionSource<HttpResponseMessage>();
        internal int Cancelled;
    }
    private sealed class GateHandler : HttpMessageHandler
    {
        private BlockedReply next;
        internal int Count;
        internal bool Disposed;
        internal string LastUrl, LastAuthorization;
        internal BlockedReply BlockNext()
        {
            var reply = new BlockedReply();
            if (Interlocked.CompareExchange(ref next, reply, null) != null) throw new InvalidOperationException("Previous blocked reply has not started");
            return reply;
        }
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
        {
            Interlocked.Increment(ref Count);
            LastUrl = request.RequestUri.AbsoluteUri;
            LastAuthorization = request.Headers.Authorization == null ? "" : request.Headers.Authorization.ToString();
            var reply = Interlocked.Exchange(ref next, null);
            if (reply == null) return Success();
            using (token.Register(delegate { Interlocked.Exchange(ref reply.Cancelled, 1); reply.Completion.TrySetCanceled(); }))
            {
                reply.Entered.TrySetResult(true);
                return await reply.Completion.Task.ConfigureAwait(false);
            }
        }
        protected override void Dispose(bool disposing) { Disposed = true; base.Dispose(disposing); }
    }
}
