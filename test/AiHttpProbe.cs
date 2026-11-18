using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using HomeInventory.Desktop;

// No provider traffic: handlers use synthetic data; the only socket is an untrusted loopback TLS server.
internal static class AiHttpProbe
{
    private static int count;
    private static readonly CancellationToken None = CancellationToken.None;
    private const string Model = "gpt-5.5/Exact:2026";

    internal static int Run(string tempRoot)
    {
        count = 0;
        RunAsync().GetAwaiter().GetResult();
        return count;
    }

    private static void Check(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException("FAILED AI HTTP " + message);
        count++; Console.WriteLine("PASS AI HTTP " + message);
    }

    private static AiEndpoint Endpoint(string protocol, bool compatible = false, string id = "one", string key = "synthetic-key-one")
    { return new AiEndpoint(id, "https://" + id + ".invalid/gateway/v1", Model, protocol, key, compatible); }

    private static Dictionary<string, object> Request(AiEndpoint endpoint)
    {
        var user = SyncJson.Map("role", "user", "content", "合成物品\n两件");
        var assistant = SyncJson.Map("role", "assistant", "content", "请补充位置。");
        Dictionary<string, object> body;
        if (endpoint.Protocol == "responses")
        {
            body = SyncJson.Map("model", endpoint.Model, "instructions", "仅返回 JSON。\n文本规则", "input", new object[] { user, assistant }, "store", false, "stream", false);
            if (!endpoint.CompatibilityMode) body["text"] = SyncJson.Map("format", SyncJson.Map("type", "json_object"));
        }
        else
        {
            body = SyncJson.Map("model", endpoint.Model, "messages", new object[] { SyncJson.Map("role", "system", "content", "仅返回 JSON。"), user, assistant }, "stream", false);
            if (!endpoint.CompatibilityMode) body["response_format"] = SyncJson.Map("type", "json_object");
        }
        return SyncJson.Map("path", endpoint.Protocol == "responses" ? "/responses" : "/chat/completions", "body", body);
    }

    private static HttpResponseMessage Response(int status = 200, string json = "{\"data\":[{\"id\":\"synthetic-model\"}]}")
    { return new HttpResponseMessage((HttpStatusCode)status) { Content = new ByteArrayContent(SyncJson.Utf8.GetBytes(json)) }; }

    private static async Task Fault(Func<Task<object>> call, string code, string message)
    {
        try { await call().ConfigureAwait(false); }
        catch (AiFault fault)
        {
            Check(fault.Code == code && fault.Message == code && fault.InnerException == null, message);
            return;
        }
        throw new InvalidOperationException("FAILED AI HTTP expected " + code + ": " + message);
    }

    private static async Task RunAsync()
    {
        await Protocols().ConfigureAwait(false);
        await ReasoningSettings().ConfigureAwait(false);
        await StatusCodes().ConfigureAwait(false);
        await InvalidResponses().ConfigureAwait(false);
        await InvalidRequests().ConfigureAwait(false);
        await CancellationAndTimeouts().ConfigureAwait(false);
        await UntrustedTls().ConfigureAwait(false);
    }

    private static async Task ReasoningSettings()
    {
        var cases = new object[] {
            SyncJson.Map("provider", "openai", "model", "gpt-6-luna", "mode", "off", "effort", "none"),
            SyncJson.Map("provider", "openai", "model", "gpt-6-sol", "mode", "effort", "effort", "max"),
            SyncJson.Map("provider", "openai", "model", "gpt-6.1-terra", "mode", "effort", "effort", "low"),
            SyncJson.Map("provider", "openai", "model", "gpt-6.1-sol", "mode", "effort", "effort", "high"),
            SyncJson.Map("provider", "openai", "model", "gpt-6-astra", "mode", "effort", "effort", "xhigh"),
            SyncJson.Map("provider", "openai", "model", "gpt-5.5", "mode", "off", "effort", "none"),
            SyncJson.Map("provider", "qwen", "model", "qwen-flash", "mode", "off"),
            SyncJson.Map("provider", "qwen", "model", "qwen3.8-flash", "mode", "on"),
            SyncJson.Map("provider", "deepseek", "model", "deepseek-flash", "mode", "off"),
            SyncJson.Map("provider", "deepseek", "model", "deepseek-v4-pro", "mode", "effort", "effort", "max")
        };
        var handler = new RecordingHandler();
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(3), TimeSpan.FromSeconds(3))) {
            foreach (object value in cases) {
                var row = AiData.Object(value); string provider = (string)row["provider"], model = (string)row["model"], mode = (string)row["mode"];
                foreach (string protocol in provider == "openai" ? new string[] { "responses", "chat_completions" } : new string[] { "chat_completions" }) {
                    var reasoning = SyncJson.Map("mode", mode); if (mode == "effort") reasoning["effort"] = row["effort"];
                    var endpoint = new AiEndpoint("reasoning", "https://synthetic.invalid/api", model, protocol, "synthetic-key", false, provider, null, reasoning, null);
                    var request = Request(endpoint); string original = SyncJson.Encode(request);
                    await http.Generate(endpoint, "r_v180", request, None).ConfigureAwait(false);
                    var sent = SyncJson.Decode(handler.Requests[handler.Requests.Count - 1].Body);
                    if (provider == "openai") {
                        object effort = protocol == "responses" ? AiData.Object(sent["reasoning"])["effort"] : sent["reasoning_effort"];
                        Check(Object.Equals(effort, row["effort"]), model + " " + protocol + " exact effort injected");
                    } else if (provider == "qwen") {
                        Check((bool)sent["enable_thinking"] == (mode == "on") && sent.ContainsKey("response_format") == (mode != "on"), model + " binary thinking and JSON policy applied");
                    } else Check((string)AiData.Object(sent["thinking"])["type"] == (mode == "off" ? "disabled" : "enabled") &&
                        (mode != "effort" || Object.Equals(sent["reasoning_effort"], row["effort"])), model + " vendor thinking parameters applied");
                    Check(SyncJson.Encode(request) == original, "native injection leaves original caller request unchanged");
                    var bad = Request(endpoint); AiData.Object(bad["body"])["reasoning_effort"] = "illegal-strength";
                    await Fault(delegate { return http.Generate(endpoint, "r_invalid", bad, None); }, "invalid_configuration", "front-end reasoning override rejected").ConfigureAwait(false);
                }
            }
            foreach (string model in new string[] { "gpt-6.1-sol", "gpt-6-astra", "gpt-5.5-alias", "unknown" }) {
                var endpoint = new AiEndpoint("invalid", "https://synthetic.invalid", model, "responses", "synthetic-key", false, "openai", null, SyncJson.Map("mode", "off"), null);
                await Fault(delegate { return http.Generate(endpoint, "r_unsupported", Request(endpoint), None); }, "invalid_configuration", "unsupported none or alias cannot bypass capability matrix").ConfigureAwait(false);
            }
            foreach (string model in new string[] { "qwen-flash", "qwen3.8-flash" }) {
                var endpoint = new AiEndpoint("custom", "https://synthetic.invalid", model, "chat_completions", "synthetic-key", false, "custom", "qwen", SyncJson.Map("mode", "off"), null);
                await http.Generate(endpoint, "r_custom", Request(endpoint), None).ConfigureAwait(false);
                Check((bool)SyncJson.Decode(handler.Requests[handler.Requests.Count - 1].Body)["enable_thinking"] == false, "explicit custom compatibility template enables verified vendor settings");
                endpoint = new AiEndpoint("custom", "https://synthetic.invalid", model, "chat_completions", "synthetic-key", false, "custom", null, SyncJson.Map("mode", "off"), null);
                await Fault(delegate { return http.Generate(endpoint, "r_custom_unknown", Request(endpoint), None); }, "invalid_configuration", "custom service without template cannot guess model capabilities").ConfigureAwait(false);
            }
        }
    }

    private static async Task Protocols()
    {
        var handler = new RecordingHandler();
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(3), TimeSpan.FromSeconds(3)))
        {
            foreach (string protocol in new string[] { "responses", "chat_completions" })
            {
                foreach (bool compatible in new bool[] { false, true })
                {
                    var endpoint = Endpoint(protocol, compatible);
                    handler.Reply = delegate { return Task.FromResult(Response(200, protocol == "responses" ?
                        "{\"status\":\"completed\",\"output\":[{\"type\":\"message\",\"role\":\"assistant\",\"content\":[{\"type\":\"output_text\",\"text\":\"合成原始文本\"}]}],\"opaque\":{\"value\":7}}" :
                        "{\"choices\":[{\"finish_reason\":\"stop\",\"message\":{\"role\":\"assistant\",\"content\":\"合成原始文本\"}}],\"opaque\":{\"value\":7}}")); };
                    var result = SyncJson.Object(await http.Generate(endpoint, "request_123", Request(endpoint), None).ConfigureAwait(false));
                    var raw = SyncJson.Object(result["response"]);
                    var sent = handler.Requests[handler.Requests.Count - 1];
                    var body = SyncJson.Decode(sent.Body);
                    string path = protocol == "responses" ? "/responses" : "/chat/completions";
                    Check((string)result["request_id"] == "request_123" && SyncJson.Number(SyncJson.Object(raw["opaque"]), "value") == 7 &&
                        raw.ContainsKey(protocol == "responses" ? "output" : "choices"), protocol + " raw JSON and request ID remain intact");
                    Check(sent.Method == "POST" && sent.Url == endpoint.BaseUrl + path && (string)body["model"] == Model &&
                        sent.Authorization == "Bearer " + endpoint.Key && sent.ContentType == "application/json; charset=utf-8" && !sent.Cookie,
                        protocol + " keeps the saved URL prefix, exact model and per-request credential");
                    Check(!(bool)body["stream"] && (protocol != "responses" || !(bool)body["store"]) &&
                        body.ContainsKey(protocol == "responses" ? "text" : "response_format") != compatible,
                        protocol + (compatible ? " explicit compatibility format" : " JSON object format"));
                }
            }
            handler.Reply = delegate { return Task.FromResult(Response()); };
            var one = Endpoint("responses", false, "one", "synthetic-key-one");
            var two = Endpoint("chat_completions", false, "two", "synthetic-key-two");
            object[] modelResults = await Task.WhenAll(http.Models(one, None), http.Models(two, None)).ConfigureAwait(false);
            int n = handler.Requests.Count;
            var first = handler.Requests[n - 2]; var second = handler.Requests[n - 1];
            Check(first.Url == one.BaseUrl + "/models" && second.Url == two.BaseUrl + "/models" && first.Method == "GET" && second.Method == "GET" &&
                first.Body == "" && second.Body == "" && first.Authorization == "Bearer synthetic-key-one" && second.Authorization == "Bearer synthetic-key-two" &&
                SyncJson.Object(modelResults[0]).ContainsKey("response"), "models use each profile's saved prefix and key without shared default headers");
            var emptyModel = new AiEndpoint("empty", one.BaseUrl, "", "responses", one.Key, false);
            await http.Models(emptyModel, None).ConfigureAwait(false);
            Check(true, "models discovery permits a saved connection with an empty model");
            handler.Reply = delegate { return Task.FromResult(Response(200, "{\"date\":\"\\/Date(0)\\/\",\"escaped\":\"\\u4e2d\\n\\\"\\\\\\/\",\"numbers\":[0,-1,1.25,1e3,1.25e-30],\"flags\":[true,false,null]}")); };
            var plainJson = SyncJson.Object(SyncJson.Object(await http.Generate(one, "plain_json", Request(one), None).ConfigureAwait(false))["response"]);
            Check((string)plainJson["date"] == "/Date(0)/" && (string)plainJson["escaped"] == "中\n\"\\/" &&
                ((object[])plainJson["numbers"]).Length == 5 && Convert.ToDouble(((object[])plainJson["numbers"])[4]) == 1.25e-30 && ((object[])plainJson["flags"])[2] == null,
                "raw JSON strings, escapes, numbers, booleans and null preserve their data types");
        }
    }

    private static async Task StatusCodes()
    {
        var handler = new RecordingHandler();
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(3), TimeSpan.FromSeconds(3)))
        {
            var endpoint = Endpoint("responses");
            int[] statuses = { 401, 403, 429, 404, 402, 400, 500, 301, 302, 303, 307, 308 };
            foreach (int status in statuses)
            {
                handler.Reply = delegate
                {
                    var response = Response(status, "{\"error\":\"synthetic-key-one Authorization private diagnostic\"}");
                    response.Headers.Location = new Uri("https://different.invalid/credential-target");
                    return Task.FromResult(response);
                };
                string code;
                switch (status) {
                    case 401: case 403: code = "unauthorized"; break;
                    case 429: code = "rate_limited"; break;
                    case 402: code = "quota_exceeded"; break;
                    case 404: code = "endpoint_or_model_not_found"; break;
                    case 400: code = "provider_rejected_request"; break;
                    case 500: code = "provider_unavailable"; break;
                    default: code = "request_failed"; break;
                }
                int before = handler.Requests.Count;
                await Fault(delegate { return http.Models(endpoint, None); }, code, "models HTTP " + status + " has a sanitized error").ConfigureAwait(false);
                if (status >= 300 && status < 400)
                    Check(handler.Requests.Count == before + 1, "HTTP " + status + " never follows a redirect with the credential");
                if (status == 404)
                    await Fault(delegate { return http.Generate(endpoint, "request_404", Request(endpoint), None); }, "endpoint_or_model_not_found", "generation HTTP 404 reports an unavailable endpoint or model without guessing").ConfigureAwait(false);
            }
            handler.Reply = delegate { throw new HttpRequestException("Authorization synthetic-key-one private TLS detail"); };
            await Fault(delegate { return http.Models(endpoint, None); }, "network_error", "network and TLS exception details never escape").ConfigureAwait(false);
        }
    }

    private static async Task InvalidResponses()
    {
        var handler = new RecordingHandler();
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(3), TimeSpan.FromSeconds(3)))
        {
            var endpoint = Endpoint("responses");
            string[] broken = { "", " \r\n\t", "[]", "null", "true", "\"text\"", "{", "{\"data\":}", "{unquoted:true}", "{'single':true}", "{\"x\":1,}", "{\"x\":01}", "{\"x\":NaN}", "{} trailing", "{\"x\":\"bad\nstring\"}" };
            foreach (string json in broken)
            {
                handler.Reply = delegate { return Task.FromResult(Response(200, json)); };
                await Fault(delegate { return http.Models(endpoint, None); }, "invalid_response", "empty, non-object or damaged JSON is rejected (case " + Array.IndexOf(broken, json) + ")").ConfigureAwait(false);
            }
            handler.Reply = delegate { return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(new byte[] { 123, 34, 120, 34, 58, 34, 195, 40, 34, 125 }) }); };
            await Fault(delegate { return http.Models(endpoint, None); }, "invalid_response", "invalid UTF-8 is rejected without replacement characters").ConfigureAwait(false);
            handler.Reply = delegate
            {
                var response = Response(); response.Content.Headers.ContentLength = (long)AiData.Limit + 1; return Task.FromResult(response);
            };
            await Fault(delegate { return http.Models(endpoint, None); }, "invalid_response", "oversized declared content length is rejected before reading").ConfigureAwait(false);
            var oversized = new RepeatedStream((long)AiData.Limit + 100000);
            handler.Reply = delegate { return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = new StreamContent(oversized) }); };
            await Fault(delegate { return http.Models(endpoint, None); }, "invalid_response", "unknown-length response streams stop at the 8 MiB limit").ConfigureAwait(false);
            Check(oversized.BytesRead == (long)AiData.Limit + 1 && oversized.Disposed, "oversized stream reads only the first excess byte and is disposed");
            string exact = "{\"padding\":\"" + new string(' ', AiData.Limit - 14) + "\"}";
            Check(SyncJson.Utf8.GetByteCount(exact) == AiData.Limit, "exact-limit synthetic response fixture is 8 MiB");
            handler.Reply = delegate { return Task.FromResult(Response(200, exact)); };
            var result = SyncJson.Object(await http.Generate(endpoint, "exact_limit", Request(endpoint), None).ConfigureAwait(false));
            Check(((string)SyncJson.Object(result["response"])["padding"]).Length == AiData.Limit - 14, "a valid object at the response limit remains accepted");
        }
    }

    private static async Task InvalidRequests()
    {
        var handler = new RecordingHandler();
        using (var http = new AiHttp(handler, TimeSpan.FromSeconds(3), TimeSpan.FromSeconds(3)))
        {
            foreach (string protocol in new string[] { "responses", "chat_completions" })
            {
                var endpoint = Endpoint(protocol);
                var changes = new List<Action<Dictionary<string, object>>>();
                changes.Add(delegate(Dictionary<string, object> r) { r["path"] = "https://other.invalid/steal"; });
                changes.Add(delegate(Dictionary<string, object> r) { r["path"] = protocol == "responses" ? "/chat/completions" : "/responses"; });
                changes.Add(delegate(Dictionary<string, object> r) { r["headers"] = SyncJson.Map("Authorization", "synthetic-overwrite"); });
                changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(r["body"])["model"] = "silently-replaced-model"; });
                changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(r["body"])["stream"] = true; });
                changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(r["body"]).Remove("stream"); });
                foreach (string field in new string[] { "tools", "tool_choice", "functions", "headers", "url", "previous_response_id", "background", "temperature", "metadata" })
                {
                    string forbidden = field;
                    changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(r["body"])[forbidden] = new object[0]; });
                }
                changes.Add(delegate(Dictionary<string, object> r)
                {
                    var body = SyncJson.Object(r["body"]);
                    body.Remove(protocol == "responses" ? "text" : "response_format");
                });
                changes.Add(delegate(Dictionary<string, object> r)
                {
                    var body = SyncJson.Object(r["body"]);
                    body[protocol == "responses" ? "text" : "response_format"] = SyncJson.Map("type", "json_schema");
                });
                foreach (string role in new string[] { "tool", "developer", "system" })
                {
                    string forbidden = role;
                    changes.Add(delegate(Dictionary<string, object> r)
                    {
                        var messages = (object[])SyncJson.Object(r["body"])[protocol == "responses" ? "input" : "messages"];
                        SyncJson.Object(messages[messages.Length - 1])["role"] = forbidden;
                    });
                }
                changes.Add(delegate(Dictionary<string, object> r)
                {
                    var messages = (object[])SyncJson.Object(r["body"])[protocol == "responses" ? "input" : "messages"];
                    SyncJson.Object(messages[messages.Length - 1])["content"] = new object[] { SyncJson.Map("type", "input_image", "image_url", "https://other.invalid/image") };
                });
                changes.Add(delegate(Dictionary<string, object> r)
                {
                    var messages = (object[])SyncJson.Object(r["body"])[protocol == "responses" ? "input" : "messages"];
                    SyncJson.Object(messages[messages.Length - 1])["tool_calls"] = new object[0];
                });
                if (protocol == "responses")
                {
                    changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(r["body"])["store"] = true; });
                    changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(r["body"]).Remove("store"); });
                    changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(r["body"])["instructions"] = SyncJson.Map("text", "nested input"); });
                    changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(SyncJson.Object(r["body"])["text"])["verbosity"] = "high"; });
                    changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(SyncJson.Object(SyncJson.Object(r["body"])["text"])["format"])["schema"] = SyncJson.Map(); });
                }
                else
                {
                    changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(((object[])SyncJson.Object(r["body"])["messages"])[0])["role"] = "user"; });
                    changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(r["body"])["messages"] = new object[0]; });
                    changes.Add(delegate(Dictionary<string, object> r) { SyncJson.Object(SyncJson.Object(r["body"])["response_format"])["schema"] = SyncJson.Map(); });
                }
                int before = handler.Requests.Count;
                for (int i = 0; i < changes.Count; i++)
                {
                    var request = Request(endpoint); changes[i](request);
                    await Fault(delegate { return http.Generate(endpoint, "invalid_request", request, None); }, "invalid_configuration", protocol + " rejects unsafe or mismatched request (case " + i + ")").ConfigureAwait(false);
                }
                var compatible = Endpoint(protocol, true);
                var withFormat = Request(endpoint);
                await Fault(delegate { return http.Generate(compatible, "invalid_request", withFormat, None); }, "invalid_configuration", protocol + " compatibility mode requires format fields to be absent").ConfigureAwait(false);
                Check(handler.Requests.Count == before, protocol + " rejected requests never reach the transport");
            }
            foreach (string url in new string[] { "http://unsafe.invalid/v1", "https://name:password@unsafe.invalid/v1", "https://unsafe.invalid/v1?api_key=synthetic", "https://unsafe.invalid/v1/responses" })
            {
                var unsafeEndpoint = new AiEndpoint("unsafe", url, Model, "responses", "synthetic-key", false);
                await Fault(delegate { return http.Models(unsafeEndpoint, None); }, "invalid_configuration", "unsafe saved endpoint is rejected before transport").ConfigureAwait(false);
            }
        }
    }

    private static async Task CancellationAndTimeouts()
    {
        var handler = new RecordingHandler();
        using (var http = new AiHttp(handler, TimeSpan.FromMilliseconds(60), TimeSpan.FromMilliseconds(60)))
        {
            var endpoint = Endpoint("responses");
            using (var cancellation = new CancellationTokenSource())
            {
                cancellation.Cancel();
                await Fault(delegate { return http.Models(endpoint, cancellation.Token); }, "cancelled", "pre-cancelled requests stop before transport").ConfigureAwait(false);
                Check(handler.Requests.Count == 0, "pre-cancelled request sends no credential");
            }
            handler.Reply = delegate(HttpRequestMessage request, CancellationToken token) { return NeverResponse(); };
            await Fault(delegate { return http.Models(endpoint, None); }, "network_error", "models total timeout applies while awaiting response headers").ConfigureAwait(false);
            await Fault(delegate { return http.Generate(endpoint, "timeout_request", Request(endpoint), None); }, "network_error", "generation has its own total timeout").ConfigureAwait(false);
            using (var cancellation = new CancellationTokenSource())
            {
                cancellation.CancelAfter(15);
                await Fault(delegate { return http.Generate(endpoint, "cancel_request", Request(endpoint), cancellation.Token); }, "cancelled", "active caller cancellation is distinct from timeout").ConfigureAwait(false);
            }
            var slow = new NeverReadStream();
            handler.Reply = delegate { return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = new StreamContent(slow) }); };
            await Fault(delegate { return http.Models(endpoint, None); }, "network_error", "the total deadline covers a body stream that ignores cancellation").ConfigureAwait(false);
            Check(slow.Disposed, "timed-out response streams are disposed");
            var cancelledBody = new NeverReadStream();
            handler.Reply = delegate { return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = new StreamContent(cancelledBody) }); };
            using (var cancellation = new CancellationTokenSource())
            {
                cancellation.CancelAfter(15);
                await Fault(delegate { return http.Models(endpoint, cancellation.Token); }, "cancelled", "caller cancellation also interrupts response body reads").ConfigureAwait(false);
            }
            Check(cancelledBody.Disposed, "cancelled response streams are disposed");
        }
    }

    private static Task<HttpResponseMessage> NeverResponse()
    { return new TaskCompletionSource<HttpResponseMessage>().Task; }

    private static async Task UntrustedTls()
    {
        byte[] pfx;
        using (var rsa = RSA.Create(2048))
        {
            var request = new CertificateRequest("CN=localhost", rsa, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
            request.CertificateExtensions.Add(new X509BasicConstraintsExtension(false, false, 0, true));
            request.CertificateExtensions.Add(new X509KeyUsageExtension(X509KeyUsageFlags.DigitalSignature | X509KeyUsageFlags.KeyEncipherment, true));
            using (var created = request.CreateSelfSigned(DateTimeOffset.UtcNow.AddDays(-1), DateTimeOffset.UtcNow.AddDays(1)))
                pfx = created.Export(X509ContentType.Pfx, "");
        }
        // Framework SChannel uses a temporary key container, deleted when this certificate is disposed.
        // The certificate is never installed into any trust store.
        using (var certificate = new X509Certificate2(pfx, "", X509KeyStorageFlags.UserKeySet))
        {
            var listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start();
            int port = ((IPEndPoint)listener.LocalEndpoint).Port;
            int accepted = 0, receivedHttp = 0;
            var server = Task.Run(delegate
            {
                try
                {
                    using (var socket = listener.AcceptTcpClient())
                    using (var tls = new SslStream(socket.GetStream(), false))
                    {
                        Interlocked.Exchange(ref accepted, 1);
                        tls.ReadTimeout = 4000; tls.WriteTimeout = 4000;
                        tls.AuthenticateAsServer(certificate, false, SslProtocols.Tls12, false);
                        byte[] input = new byte[4096];
                        if (tls.Read(input, 0, input.Length) > 0)
                        {
                            Interlocked.Exchange(ref receivedHttp, 1);
                            byte[] reply = Encoding.ASCII.GetBytes("HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}");
                            tls.Write(reply, 0, reply.Length); tls.Flush();
                        }
                    }
                }
                catch (AuthenticationException) { }
                catch (IOException) { }
                catch (SocketException) { }
            });
            var originalProtocols = ServicePointManager.SecurityProtocol;
            var originalValidation = ServicePointManager.ServerCertificateValidationCallback;
            try
            {
                using (var http = new AiHttp())
                {
                    var endpoint = new AiEndpoint("loopback", "https://localhost:" + port + "/synthetic/v1", Model, "responses", "synthetic-loopback-key", false);
                    await Fault(delegate { return http.Models(endpoint, None); }, "network_error", "production handler rejects an untrusted loopback TLS certificate").ConfigureAwait(false);
                }
                Check(accepted == 1 && receivedHttp == 0, "untrusted loopback TLS receives no HTTP Authorization or request body");
                Check(ServicePointManager.SecurityProtocol == originalProtocols && ServicePointManager.ServerCertificateValidationCallback == originalValidation,
                    "production transport preserves global TLS and certificate policy");
            }
            finally
            {
                listener.Stop();
                if (!server.Wait(5000))
                    throw new TimeoutException("AI HTTP loopback server did not stop");
                server.GetAwaiter().GetResult();
            }
        }
    }

    private sealed class Recorded
    {
        internal string Url, Method, Authorization, Body, ContentType;
        internal bool Cookie;
    }

    private sealed class RecordingHandler : HttpMessageHandler
    {
        internal readonly List<Recorded> Requests = new List<Recorded>();
        internal Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> Reply = delegate { return Task.FromResult(Response()); };
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
        {
            var captured = new Recorded { Url = request.RequestUri.AbsoluteUri, Method = request.Method.Method,
                Authorization = request.Headers.Authorization == null ? "" : request.Headers.Authorization.ToString(),
                Body = request.Content == null ? "" : await request.Content.ReadAsStringAsync().ConfigureAwait(false),
                ContentType = request.Content == null || request.Content.Headers.ContentType == null ? "" : request.Content.Headers.ContentType.ToString(),
                Cookie = request.Headers.Contains("Cookie") };
            lock (Requests) Requests.Add(captured);
            return await Reply(request, token).ConfigureAwait(false);
        }
    }

    private class NeverReadStream : Stream
    {
        internal bool Disposed;
        public override bool CanRead { get { return true; } }
        public override bool CanSeek { get { return false; } }
        public override bool CanWrite { get { return false; } }
        public override long Length { get { throw new NotSupportedException(); } }
        public override long Position { get { throw new NotSupportedException(); } set { throw new NotSupportedException(); } }
        public override void Flush() { }
        public override int Read(byte[] buffer, int offset, int count) { throw new NotSupportedException(); }
        public override Task<int> ReadAsync(byte[] buffer, int offset, int count, CancellationToken token) { return new TaskCompletionSource<int>().Task; }
        public override long Seek(long offset, SeekOrigin origin) { throw new NotSupportedException(); }
        public override void SetLength(long value) { throw new NotSupportedException(); }
        public override void Write(byte[] buffer, int offset, int count) { throw new NotSupportedException(); }
        protected override void Dispose(bool disposing) { Disposed = true; base.Dispose(disposing); }
    }

    private sealed class RepeatedStream : NeverReadStream
    {
        private readonly long length;
        internal long BytesRead;
        internal RepeatedStream(long length) { this.length = length; }
        public override Task<int> ReadAsync(byte[] buffer, int offset, int count, CancellationToken token)
        {
            token.ThrowIfCancellationRequested();
            int size = (int)Math.Min(count, length - BytesRead);
            for (int i = 0; i < size; i++) buffer[offset + i] = (byte)' ';
            BytesRead += size;
            return Task.FromResult(size);
        }
    }
}
