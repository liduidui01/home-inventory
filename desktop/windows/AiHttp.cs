using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace HomeInventory.Desktop
{
    // This transport never interprets a model response as permission to change household data.
    internal sealed class AiHttp : IDisposable
    {
        private readonly HttpClient client;
        private readonly TimeSpan modelsTimeout, generationTimeout;

        internal AiHttp() : this(DefaultHandler(), TimeSpan.FromSeconds(30), TimeSpan.FromSeconds(120)) { }

        // Test-only dependency injection; production always uses the standard HTTPS handler above.
        internal AiHttp(HttpMessageHandler handler, TimeSpan modelsTimeout, TimeSpan generationTimeout)
        {
            if (handler == null) throw new ArgumentNullException("handler");
            if (modelsTimeout <= TimeSpan.Zero || generationTimeout <= TimeSpan.Zero ||
                modelsTimeout.TotalMilliseconds > Int32.MaxValue || generationTimeout.TotalMilliseconds > Int32.MaxValue)
                throw new ArgumentOutOfRangeException("modelsTimeout");
            this.modelsTimeout = modelsTimeout;
            this.generationTimeout = generationTimeout;
            client = new HttpClient(handler, true);
            client.Timeout = Timeout.InfiniteTimeSpan;
        }

        private static HttpMessageHandler DefaultHandler()
        {
            // Keep OS trust, TLS, proxy and firewall policy untouched. Credentials never follow a redirect.
            return new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false };
        }

        internal async Task<object> Models(AiEndpoint endpoint, CancellationToken token)
        {
            string prefix = ValidateEndpoint(endpoint, false);
            object response = await Send(endpoint, prefix + "/models", null, modelsTimeout, true, token).ConfigureAwait(false);
            return SyncJson.Map("response", response);
        }

        internal async Task<object> Generate(AiEndpoint endpoint, string requestId,
            Dictionary<string, object> request, CancellationToken token)
        {
            string prefix = ValidateEndpoint(endpoint, true);
            if (AiData.Id(requestId) != requestId) throw new AiFault("invalid_configuration");
            string path = endpoint.Protocol == "responses" ? "/responses" : "/chat/completions";
            byte[] body = GenerationBody(endpoint, request, path);
            object response = await Send(endpoint, prefix + path, body, generationTimeout, false, token).ConfigureAwait(false);
            return SyncJson.Map("request_id", requestId, "response", response);
        }

        private static string ValidateEndpoint(AiEndpoint endpoint, bool requireModel)
        {
            if (endpoint == null) throw new AiFault("invalid_configuration");
            if (endpoint.Protocol != "responses" && endpoint.Protocol != "chat_completions") throw new AiFault("invalid_configuration");
            string model = AiData.Text(endpoint.Model, 200, !requireModel, false);
            if (model != model.Trim()) throw new AiFault("invalid_configuration");
            if (AiData.Secret(endpoint.Key) != endpoint.Key) throw new AiFault("invalid_configuration");
            return AiData.BaseUrl(endpoint.BaseUrl);
        }

        private static byte[] GenerationBody(AiEndpoint endpoint, Dictionary<string, object> request, string path)
        {
            try
            {
                if (request == null) throw new AiFault("invalid_configuration");
                AiData.Keys(request, "path", "body");
                if (!String.Equals(AiData.Get(request, "path"), path)) throw new AiFault("invalid_configuration");
                var body = AiData.Object(AiData.Get(request, "body"));
                if (!String.Equals(AiData.Get(body, "model"), endpoint.Model) ||
                    !(AiData.Get(body, "stream") is bool) || (bool)body["stream"])
                    throw new AiFault("invalid_configuration");
                if (endpoint.Protocol == "responses")
                {
                    AiData.Keys(body, "model", "instructions", "input", "store", "stream", "text");
                    if (!(AiData.Get(body, "store") is bool) || (bool)body["store"] ||
                        !(AiData.Get(body, "instructions") is string)) throw new AiFault("invalid_configuration");
                    Conversation(AiData.Get(body, "input"), false);
                    if (endpoint.CompatibilityMode)
                    {
                        if (body.ContainsKey("text")) throw new AiFault("invalid_configuration");
                    }
                    else
                    {
                        var text = AiData.Object(AiData.Get(body, "text"));
                        AiData.Keys(text, "format");
                        JsonFormat(AiData.Get(text, "format"));
                    }
                }
                else
                {
                    AiData.Keys(body, "model", "messages", "stream", "response_format");
                    Conversation(AiData.Get(body, "messages"), true);
                    if (endpoint.CompatibilityMode)
                    {
                        if (body.ContainsKey("response_format")) throw new AiFault("invalid_configuration");
                    }
                    else JsonFormat(AiData.Get(body, "response_format"));
                }
                byte[] bytes = SyncJson.Utf8.GetBytes(SyncJson.Encode(body));
                if (bytes.Length > AiData.Limit) throw new AiFault("invalid_configuration");
                return bytes;
            }
            catch (AiFault) { throw; }
            catch { throw new AiFault("invalid_configuration"); }
        }

        private static void JsonFormat(object value)
        {
            var format = AiData.Object(value);
            AiData.Keys(format, "type");
            if (!String.Equals(AiData.Get(format, "type"), "json_object")) throw new AiFault("invalid_configuration");
        }

        private static void Conversation(object value, bool systemFirst)
        {
            var messages = AiData.Array(value);
            if (systemFirst && messages.Length == 0) throw new AiFault("invalid_configuration");
            for (int i = 0; i < messages.Length; i++)
            {
                var message = AiData.Object(messages[i]);
                AiData.Keys(message, "role", "content");
                string role = AiData.Get(message, "role") as string;
                if (!(AiData.Get(message, "content") is string) ||
                    (systemFirst && i == 0 ? role != "system" : role != "user" && role != "assistant"))
                    throw new AiFault("invalid_configuration");
            }
        }

        private async Task<object> Send(AiEndpoint endpoint, string url, byte[] body, TimeSpan timeout,
            bool models, CancellationToken caller)
        {
            try
            {
                using (var deadline = new CancellationTokenSource(timeout))
                using (var linked = CancellationTokenSource.CreateLinkedTokenSource(caller, deadline.Token))
                using (var request = new HttpRequestMessage(body == null ? HttpMethod.Get : HttpMethod.Post, url))
                {
                    CancellationToken token = linked.Token;
                    token.ThrowIfCancellationRequested();
                    // A new message owns its own credential; no shared/default headers or cookie state.
                    request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", endpoint.Key);
                    request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
                    if (body != null)
                    {
                        request.Content = new ByteArrayContent(body);
                        request.Content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
                        request.Content.Headers.ContentType.CharSet = "utf-8";
                    }
                    using (var response = await Cancellable(client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, token),
                        token, delegate(HttpResponseMessage abandoned) { abandoned.Dispose(); }).ConfigureAwait(false))
                    {
                        token.ThrowIfCancellationRequested();
                        int status = (int)response.StatusCode;
                        if (status == 401 || status == 403) throw new AiFault("unauthorized");
                        if (status == 429) throw new AiFault("rate_limited");
                        if (status == 404) throw new AiFault(models ? "unsupported" : "model_not_found");
                        if (status < 200 || status >= 300) throw new AiFault("request_failed");
                        if (response.Content == null || response.Content.Headers.ContentLength > AiData.Limit)
                            throw new AiFault("invalid_response");
                        using (var stream = await Cancellable(response.Content.ReadAsStreamAsync(), token,
                            delegate(Stream abandoned) { abandoned.Dispose(); }).ConfigureAwait(false))
                        using (var output = new MemoryStream())
                        {
                            byte[] buffer = new byte[16384];
                            for (;;)
                            {
                                int available = (int)Math.Min(buffer.Length, (long)AiData.Limit + 1 - output.Length);
                                int read = await Cancellable(stream.ReadAsync(buffer, 0, available, token), token, null).ConfigureAwait(false);
                                token.ThrowIfCancellationRequested();
                                if (read == 0) break;
                                output.Write(buffer, 0, read);
                                if (output.Length > AiData.Limit) throw new AiFault("invalid_response");
                            }
                            try
                            {
                                string json = SyncJson.Utf8.GetString(output.ToArray());
                                var result = JsonSyntax.Decode(json);
                                token.ThrowIfCancellationRequested();
                                return result;
                            }
                            catch (OperationCanceledException) { throw; }
                            catch { throw new AiFault("invalid_response"); }
                        }
                    }
                }
            }
            catch (OperationCanceledException) { throw new AiFault(caller.IsCancellationRequested ? "cancelled" : "network_error"); }
            catch (AiFault) { throw; }
            catch { throw new AiFault(caller.IsCancellationRequested ? "cancelled" : "network_error"); }
        }

        // Some streams do not honor ReadAsync's token. Still bound the complete response by the deadline.
        private static async Task<T> Cancellable<T>(Task<T> work, CancellationToken token, Action<T> disposeAbandoned)
        {
            var cancelled = new TaskCompletionSource<bool>();
            using (token.Register(delegate { cancelled.TrySetResult(true); }))
            {
                if (await Task.WhenAny(work, cancelled.Task).ConfigureAwait(false) != work)
                {
                    ObserveAbandoned(work, disposeAbandoned);
                    throw new OperationCanceledException(token);
                }
                return await work.ConfigureAwait(false);
            }
        }

        private static void ObserveAbandoned<T>(Task<T> work, Action<T> disposeAbandoned)
        {
            work.ContinueWith(delegate(Task<T> completed)
            {
                if (completed.IsFaulted) { var observed = completed.Exception; }
                else if (completed.Status == TaskStatus.RanToCompletion && disposeAbandoned != null)
                {
                    try { disposeAbandoned(completed.Result); }
                    catch { }
                }
            }, CancellationToken.None, TaskContinuationOptions.ExecuteSynchronously, TaskScheduler.Default);
        }

        public void Dispose() { client.Dispose(); }

        // Parse only JSON, preserving strings (including /Date(...)/) instead of JavaScript extensions.
        private sealed class JsonSyntax
        {
            private readonly string source;
            private int offset;
            private JsonSyntax(string source) { this.source = source; }
            internal static Dictionary<string, object> Decode(string source)
            {
                var parser = new JsonSyntax(source);
                parser.White();
                if (parser.offset >= source.Length || source[parser.offset] != '{') throw new AiFault("invalid_response");
                var result = (Dictionary<string, object>)parser.Value(0); parser.White();
                if (parser.offset != source.Length) throw new AiFault("invalid_response");
                return result;
            }
            private void White()
            { while (offset < source.Length && (source[offset] == ' ' || source[offset] == '\t' || source[offset] == '\r' || source[offset] == '\n')) offset++; }
            private bool Take(char expected)
            { if (offset < source.Length && source[offset] == expected) { offset++; return true; } return false; }
            private void Need(char expected) { if (!Take(expected)) throw new AiFault("invalid_response"); }
            private object Value(int depth)
            {
                if (depth >= 512 || offset >= source.Length) throw new AiFault("invalid_response");
                char c = source[offset];
                if (c == '{')
                {
                    var result = new Dictionary<string, object>(StringComparer.Ordinal);
                    offset++; White(); if (Take('}')) return result;
                    for (;;)
                    {
                        string key = String(); White(); Need(':'); White(); result[key] = Value(depth + 1);
                        White(); if (Take('}')) return result; Need(','); White();
                    }
                }
                if (c == '[')
                {
                    var result = new List<object>();
                    offset++; White(); if (Take(']')) return result.ToArray();
                    for (;;) { result.Add(Value(depth + 1)); White(); if (Take(']')) return result.ToArray(); Need(','); White(); }
                }
                if (c == '"') return String();
                if (c == 't') { Literal("true"); return true; }
                if (c == 'f') { Literal("false"); return false; }
                if (c == 'n') { Literal("null"); return null; }
                int start = offset;
                Take('-');
                if (!Take('0')) Digits();
                if (Take('.')) Digits();
                if (Take('e') || Take('E')) { if (!Take('+')) Take('-'); Digits(); }
                string number = source.Substring(start, offset - start);
                int small; long large; decimal precise; double approximate;
                if (Int32.TryParse(number, NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out small)) return small;
                if (Int64.TryParse(number, NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out large)) return large;
                // Decimal's scale cap can silently turn 1.25e-30 into zero; fractional/exponent
                // values use the same finite floating-point range as the receiving JavaScript.
                if (number.IndexOf('.') < 0 && number.IndexOf('e') < 0 && number.IndexOf('E') < 0 &&
                    Decimal.TryParse(number, NumberStyles.Float, CultureInfo.InvariantCulture, out precise)) return precise;
                if (Double.TryParse(number, NumberStyles.Float, CultureInfo.InvariantCulture, out approximate) &&
                    !Double.IsNaN(approximate) && !Double.IsInfinity(approximate)) return approximate;
                throw new AiFault("invalid_response");
            }
            private void Literal(string expected)
            {
                for (int i = 0; i < expected.Length; i++) Need(expected[i]);
            }
            private void Digits()
            {
                int start = offset;
                while (offset < source.Length && source[offset] >= '0' && source[offset] <= '9') offset++;
                if (offset == start) throw new AiFault("invalid_response");
            }
            private string String()
            {
                Need('"');
                var text = new StringBuilder();
                while (offset < source.Length)
                {
                    char c = source[offset++];
                    if (c == '"') return text.ToString();
                    if (c < 32) throw new AiFault("invalid_response");
                    if (c != '\\') { text.Append(c); continue; }
                    if (offset >= source.Length) throw new AiFault("invalid_response");
                    char escape = source[offset++];
                    if (escape == 'u')
                    {
                        int code = 0;
                        for (int i = 0; i < 4; i++)
                        {
                            if (offset >= source.Length) throw new AiFault("invalid_response");
                            char hex = source[offset++];
                            int digit = hex >= '0' && hex <= '9' ? hex - '0' : hex >= 'a' && hex <= 'f' ? hex - 'a' + 10 : hex >= 'A' && hex <= 'F' ? hex - 'A' + 10 : -1;
                            if (digit < 0) throw new AiFault("invalid_response");
                            code = code * 16 + digit;
                        }
                        text.Append((char)code);
                    }
                    else if (escape == '"' || escape == '\\' || escape == '/') text.Append(escape);
                    else if (escape == 'b') text.Append('\b');
                    else if (escape == 'f') text.Append('\f');
                    else if (escape == 'n') text.Append('\n');
                    else if (escape == 'r') text.Append('\r');
                    else if (escape == 't') text.Append('\t');
                    else throw new AiFault("invalid_response");
                }
                throw new AiFault("invalid_response");
            }
        }
    }
}
