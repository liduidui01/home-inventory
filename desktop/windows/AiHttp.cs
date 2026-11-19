using System;
using System.Collections.Generic;
using System.Diagnostics;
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
            string suffix = endpoint.ModelCatalogMode == "codex" ? "/models?client_version=0.158.0" : "/models";
            object response = await Send(endpoint, prefix + suffix, null, modelsTimeout, true, token).ConfigureAwait(false);
            return SyncJson.Map("response", AiModels.NormalizeCatalog(response));
        }

        internal async Task<object> Generate(AiEndpoint endpoint, string requestId,
            Dictionary<string, object> request, CancellationToken token, string purpose = "intent", Action<string> onText = null)
        {
            if (purpose != "intent" && purpose != "answer") throw new AiFault("invalid_configuration");
            string prefix = ValidateEndpoint(endpoint, true);
            if (AiData.Id(requestId) != requestId) throw new AiFault("invalid_configuration");
            string path = endpoint.Protocol == "responses" ? "/responses" : endpoint.Protocol == "anthropic_messages" ? "/messages" : "/chat/completions";
            bool codex = !endpoint.CompatibilityMode && AiData.IsCodexRelay(endpoint.Provider, endpoint.Protocol, endpoint.AuthType, prefix);
            bool live;
            byte[] body = GenerationBody(endpoint, request, path, purpose, codex, out live);
            var timing = new AiTiming(body.Length);
            Action<string> delta = delegate(string text) {
                if (text.Length == 0) return; timing.Text();
                if (onText != null) try { onText(text); } catch (AiFault) { throw; } catch { }
            };
            bool displayed = false;
            try {
                object response = await Send(endpoint, prefix + path, body, generationTimeout, false, token, timing,
                    live || codex, endpoint.Protocol, value => {
                        if (purpose == "answer" && live) { displayed = true; delta(value); }
                    }, codex).ConfigureAwait(false);
                var result = SyncJson.Map("request_id", requestId, "response", response);
                if (purpose == "answer" || endpoint.Protocol == "anthropic_messages" || codex) {
                    var raw = AiData.Object(response, "invalid_response");
                    string text = AnswerText(endpoint.Protocol, raw);
                    string model = AiData.Get(raw, "model") as string;
                    if (model != null && (model.Length > 200 || model.Trim() != model || model.IndexOf(endpoint.Key, StringComparison.Ordinal) >= 0 ||
                        Array.Exists(model.ToCharArray(), Char.IsControl))) model = null;
                    result["response"] = AnswerResponse(endpoint.Protocol, text, model);
                    if (purpose == "answer") {
                        if (!displayed) delta(text);
                        result["text"] = text;
                    }
                }
                result["timing"] = timing.Finish(); return result;
            } catch (AiFault fault) { fault.Timing = timing.Finish(); throw; }
        }

        private static string ValidateEndpoint(AiEndpoint endpoint, bool requireModel)
        {
            if (endpoint == null) throw new AiFault("invalid_configuration");
            if (endpoint.Protocol != "responses" && endpoint.Protocol != "chat_completions" && endpoint.Protocol != "anthropic_messages") throw new AiFault("invalid_configuration");
            AiData.RelayModes(endpoint.Protocol, endpoint.AuthType, endpoint.ModelCatalogMode);
            string model = AiData.Text(endpoint.Model, 200, !requireModel, false);
            if (model != model.Trim()) throw new AiFault("invalid_configuration");
            if (AiData.Secret(endpoint.Key) != endpoint.Key) throw new AiFault("invalid_configuration");
            return AiData.BaseUrl(endpoint.BaseUrl);
        }

        private static byte[] GenerationBody(AiEndpoint endpoint, Dictionary<string, object> request, string path, string purpose, bool codex, out bool live)
        {
            try
            {
                if (request == null) throw new AiFault("invalid_configuration");
                AiData.Keys(request, "path", "body");
                if (!String.Equals(AiData.Get(request, "path"), path)) throw new AiFault("invalid_configuration");
                var body = AiData.Object(AiData.Clone(AiData.Get(request, "body")));
                if (!String.Equals(AiData.Get(body, "model"), endpoint.Model) ||
                    !(AiData.Get(body, "stream") is bool) || (purpose == "intent" && (bool)body["stream"]) ||
                    (endpoint.CompatibilityMode && (bool)body["stream"]))
                    throw new AiFault("invalid_configuration");
                live = (bool)body["stream"];
                if (endpoint.Protocol == "responses")
                {
                    AiData.Keys(body, "model", "instructions", "input", "store", "stream", "text", "reasoning", "reasoning_effort", "enable_thinking", "thinking");
                    if (!(AiData.Get(body, "store") is bool) || (bool)body["store"] ||
                        !(AiData.Get(body, "instructions") is string)) throw new AiFault("invalid_configuration");
                    Conversation(AiData.Get(body, "input"), endpoint.Protocol, purpose);
                    if (purpose == "answer" || endpoint.CompatibilityMode)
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
                else if (endpoint.Protocol == "anthropic_messages")
                {
                    AiData.Keys(body, "model", "system", "messages", "max_tokens", "stream");
                    if (!(AiData.Get(body, "system") is string) || !Object.Equals(AiData.Get(body, "max_tokens"), 4096)) throw new AiFault("invalid_configuration");
                    Conversation(AiData.Get(body, "messages"), endpoint.Protocol, purpose);
                    if (AiData.Array(body["messages"]).Length == 0) throw new AiFault("invalid_configuration");
                }
                else
                {
                    AiData.Keys(body, "model", "messages", "stream", "response_format", "reasoning", "reasoning_effort", "enable_thinking", "thinking");
                    Conversation(AiData.Get(body, "messages"), endpoint.Protocol, purpose);
                    if (purpose == "answer" || endpoint.CompatibilityMode)
                    {
                        if (body.ContainsKey("response_format")) throw new AiFault("invalid_configuration");
                    }
                    else if (AiModels.QwenThinking(endpoint)) {
                        if (body.ContainsKey("response_format")) { JsonFormat(body["response_format"]); body.Remove("response_format"); }
                    }
                    else JsonFormat(AiData.Get(body, "response_format"));
                }
                AiModels.Apply(endpoint, body);
                // Codex relays accept a Responses stream. Keep structured intents buffered
                // until completion and retain their independent JSON and business validation.
                if (codex) { body["stream"] = true; body.Remove("text"); }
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

        private static void Conversation(object value, string protocol, string purpose)
        {
            var messages = AiData.Array(value);
            bool systemFirst = protocol == "chat_completions";
            if (systemFirst && messages.Length == 0) throw new AiFault("invalid_configuration");
            for (int i = 0; i < messages.Length; i++)
            {
                var message = AiData.Object(messages[i]);
                AiData.Keys(message, "role", "content");
                string role = AiData.Get(message, "role") as string;
                if (systemFirst && i == 0 ? role != "system" : role != "user" && role != "assistant")
                    throw new AiFault("invalid_configuration");
                object content = AiData.Get(message, "content");
                if (content is string) continue;
                if (role != "user" || i != messages.Length - 1 || purpose != "intent") throw new AiFault("invalid_configuration");
                var parts = AiData.Array(content);
                if (parts.Length < 2 || parts.Length > 13) throw new AiFault("invalid_configuration");
                ValidateImageMessage(parts, protocol);
            }
        }

        private static void ValidateImageMessage(object[] values, string protocol)
        {
            var text = AiData.Object(values[0]);
            AiData.Keys(text, "type", "text");
            if (!Object.Equals(AiData.Get(text, "type"), protocol == "responses" ? "input_text" : "text") ||
                !(AiData.Get(text, "text") is string)) throw new AiFault("invalid_configuration");
            for (int index = 1; index < values.Length; index++)
            {
                var part = AiData.Object(values[index]);
                string image;
                if (protocol == "responses")
                {
                    AiData.Keys(part, "type", "image_url");
                    if (!Object.Equals(AiData.Get(part, "type"), "input_image")) throw new AiFault("invalid_configuration");
                    image = AiData.Get(part, "image_url") as string;
                }
                else if (protocol == "anthropic_messages")
                {
                    AiData.Keys(part, "type", "source");
                    var source = AiData.Object(AiData.Get(part, "source"));
                    AiData.Keys(source, "type", "media_type", "data");
                    if (!Object.Equals(AiData.Get(part, "type"), "image") || !Object.Equals(AiData.Get(source, "type"), "base64") ||
                        !(AiData.Get(source, "data") is string)) throw new AiFault("invalid_configuration");
                    image = "data:" + (AiData.Get(source, "media_type") as string) + ";base64," + AiData.Get(source, "data");
                }
                else
                {
                    AiData.Keys(part, "type", "image_url");
                    if (!Object.Equals(AiData.Get(part, "type"), "image_url")) throw new AiFault("invalid_configuration");
                    var url = AiData.Object(AiData.Get(part, "image_url"));
                    AiData.Keys(url, "url");
                    image = AiData.Get(url, "url") as string;
                }
                if (image == null || image.Length > AiData.Limit ||
                    !System.Text.RegularExpressions.Regex.IsMatch(image, @"\Adata:image/(?:jpeg|png|webp);base64,[A-Za-z0-9+/]+={0,2}\z"))
                    throw new AiFault("invalid_configuration");
            }
        }

        private async Task<object> Send(AiEndpoint endpoint, string url, byte[] body, TimeSpan timeout,
            bool models, CancellationToken caller, AiTiming timing = null, bool streaming = false, string protocol = null, Action<string> onText = null, bool acceptCompleteJson = false)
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
                    if (endpoint.AuthType == "x_api_key") request.Headers.Add("x-api-key", endpoint.Key);
                    else request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", endpoint.Key);
                    if (endpoint.Protocol == "anthropic_messages") request.Headers.Add("anthropic-version", "2023-06-01");
                    request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue(streaming ? "text/event-stream" : "application/json"));
                    if (body != null)
                    {
                        if (timing != null) timing.Headers();
                        request.Content = new ByteArrayContent(body);
                        request.Content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
                        request.Content.Headers.ContentType.CharSet = "utf-8";
                    }
                    using (var response = await Cancellable(client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, token),
                        token, delegate(HttpResponseMessage abandoned) { abandoned.Dispose(); }).ConfigureAwait(false))
                    {
                        token.ThrowIfCancellationRequested();
                        int status = (int)response.StatusCode;
                        if (status == 400 || status == 415 || status == 422) throw new AiFault("provider_rejected_request");
                        if (status == 401 || status == 403) throw new AiFault("unauthorized");
                        if (status == 402) throw new AiFault("quota_exceeded");
                        if (status == 429) throw new AiFault("rate_limited");
                        if (status == 404) throw new AiFault("endpoint_or_model_not_found");
                        if (status >= 500 && status <= 599) throw new AiFault("provider_unavailable");
                        if (status < 200 || status >= 300) throw new AiFault("request_failed");
                        if (response.Content == null || response.Content.Headers.ContentLength > AiData.Limit)
                            throw new AiFault("invalid_response");
                        var contentType = response.Content.Headers.ContentType;
                        string media = contentType == null ? "" : contentType.MediaType;
                        bool isEventStream = String.Equals(media, "text/event-stream", StringComparison.OrdinalIgnoreCase);
                        if (streaming && !isEventStream && !(acceptCompleteJson && String.Equals(media, "application/json", StringComparison.OrdinalIgnoreCase)))
                            throw new AiFault("stream_unsupported");
                        using (var stream = await Cancellable(response.Content.ReadAsStreamAsync(), token,
                            delegate(Stream abandoned) { abandoned.Dispose(); }).ConfigureAwait(false))
                        {
                            if (streaming && isEventStream) return await ReadEvents(stream, protocol, token, timing, onText).ConfigureAwait(false);
                            using (var output = new MemoryStream()) {
                            byte[] buffer = new byte[16384];
                            for (;;)
                            {
                                int available = (int)Math.Min(buffer.Length, (long)AiData.Limit + 1 - output.Length);
                                int read = await Cancellable(stream.ReadAsync(buffer, 0, available, token), token, null).ConfigureAwait(false);
                                token.ThrowIfCancellationRequested();
                                if (read == 0) break;
                                if (timing != null) timing.Body(read);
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
            }
            catch (OperationCanceledException) { throw new AiFault(caller.IsCancellationRequested ? "cancelled" : "network_error"); }
            catch (AiFault) { throw; }
            catch { throw new AiFault(caller.IsCancellationRequested ? "cancelled" : "network_error"); }
        }

        private static string AnswerText(string protocol, Dictionary<string, object> raw)
        {
            try {
                if (AiData.Get(raw, "error") != null) throw new AiFault("invalid_response");
                var text = new StringBuilder();
                if (protocol == "responses") {
                    if (!Object.Equals(AiData.Get(raw, "status"), "completed") || AiData.Get(raw, "incomplete_details") != null) throw new AiFault("invalid_response");
                    foreach (object output in AiData.Array(AiData.Get(raw, "output"), "invalid_response")) {
                        var item = AiData.Object(output, "invalid_response");
                        if (Object.Equals(AiData.Get(item, "type"), "reasoning")) continue;
                        if (!Object.Equals(AiData.Get(item, "type"), "message") || !Object.Equals(AiData.Get(item, "role"), "assistant") || Refused(AiData.Get(item, "refusal")) ||
                            (item.ContainsKey("status") && !Object.Equals(item["status"], "completed"))) throw new AiFault("invalid_response");
                        foreach (object content in AiData.Array(AiData.Get(item, "content"), "invalid_response")) {
                            var part = AiData.Object(content, "invalid_response");
                            if (!Object.Equals(AiData.Get(part, "type"), "output_text") || Refused(AiData.Get(part, "refusal")) || !(AiData.Get(part, "text") is string)) throw new AiFault("invalid_response");
                            text.Append((string)part["text"]);
                        }
                    }
                } else if (protocol == "anthropic_messages") {
                    if (!Object.Equals(AiData.Get(raw, "type"), "message") || !Object.Equals(AiData.Get(raw, "role"), "assistant") ||
                        !Object.Equals(AiData.Get(raw, "stop_reason"), "end_turn") || Refused(AiData.Get(raw, "refusal")) ||
                        AiData.Get(raw, "incomplete_details") != null || HasTools(raw) ||
                        (raw.ContainsKey("status") && !Object.Equals(raw["status"], "completed"))) throw new AiFault("invalid_response");
                    foreach (object content in AiData.Array(AiData.Get(raw, "content"), "invalid_response")) {
                        var part = AiData.Object(content, "invalid_response"); string type = AiData.Get(part, "type") as string;
                        if (Refused(AiData.Get(part, "refusal")) || HasTools(part)) throw new AiFault("invalid_response");
                        if (type == "thinking" || type == "redacted_thinking") continue;
                        if (type != "text" || Refused(AiData.Get(part, "refusal")) || !(AiData.Get(part, "text") is string)) throw new AiFault("invalid_response");
                        text.Append((string)part["text"]);
                    }
                } else {
                    object[] choices = AiData.Array(AiData.Get(raw, "choices"), "invalid_response");
                    if (choices.Length != 1) throw new AiFault("invalid_response");
                    var choice = AiData.Object(choices[0], "invalid_response"); var message = AiData.Object(AiData.Get(choice, "message"), "invalid_response");
                    if ((choice.ContainsKey("index") && !Object.Equals(choice["index"], 0)) || !Object.Equals(AiData.Get(choice, "finish_reason"), "stop") || !Object.Equals(AiData.Get(message, "role"), "assistant") ||
                        !(AiData.Get(message, "content") is string) || Refused(AiData.Get(message, "refusal")) || AiData.Get(message, "function_call") != null ||
                        NonemptyTools(AiData.Get(message, "tool_calls"))) throw new AiFault("invalid_response");
                    text.Append((string)message["content"]);
                }
                string result = text.ToString(); ValidateText(result);
                if (result.Trim().Length == 0) throw new AiFault("invalid_response"); return result;
            } catch (AiFault) { throw; } catch { throw new AiFault("invalid_response"); }
        }
        private static bool Refused(object value) { return value != null && (!(value is string) || ((string)value).Length != 0); }
        private static bool NonemptyTools(object value) { return value != null && (!(value is object[]) || ((object[])value).Length != 0); }
        private static bool HasTools(Dictionary<string, object> value) { return AiData.Get(value, "function_call") != null || NonemptyTools(AiData.Get(value, "tool_calls")); }
        private static void ValidateText(string text)
        { try { if (new UTF8Encoding(false, true).GetByteCount(text) > AiData.Limit) throw new AiFault("invalid_response"); } catch { throw new AiFault("invalid_response"); } }
        private static Dictionary<string, object> AnswerResponse(string protocol, string text, string model = null)
        {
            Dictionary<string, object> response;
            if (protocol == "anthropic_messages") response = SyncJson.Map("type", "message", "role", "assistant", "stop_reason", "end_turn", "content", new object[] { SyncJson.Map("type", "text", "text", text) });
            else if (protocol == "responses") response = SyncJson.Map("status", "completed", "output", new object[] { SyncJson.Map("type", "message", "role", "assistant", "status", "completed", "content", new object[] { SyncJson.Map("type", "output_text", "text", text) }) });
            else response = SyncJson.Map("choices", new object[] { SyncJson.Map("index", 0, "finish_reason", "stop", "message", SyncJson.Map("role", "assistant", "content", text)) });
            if (!String.IsNullOrEmpty(model)) response["model"] = model;
            return response;
        }
        private static async Task<object> ReadEvents(Stream stream, string protocol, CancellationToken token, AiTiming timing, Action<string> onText)
        {
            var parser = new AiEvents(protocol, onText); var encoding = new UTF8Encoding(false, true); var decoder = encoding.GetDecoder();
            byte[] bytes = new byte[16384]; char[] chars = new char[encoding.GetMaxCharCount(bytes.Length)];
            try {
                while (!parser.Completed) {
                    int available = (int)Math.Min(bytes.Length, (long)AiData.Limit + 1 - timing.ResponseBytes);
                    int read = await Cancellable(stream.ReadAsync(bytes, 0, available, token), token, null).ConfigureAwait(false);
                    token.ThrowIfCancellationRequested();
                    if (read == 0) {
                        int final = decoder.GetChars(bytes, 0, 0, chars, 0, true); parser.Feed(chars, final);
                        throw new AiFault("invalid_response");
                    }
                    timing.Body(read); if (timing.ResponseBytes > AiData.Limit) throw new AiFault("invalid_response");
                    int count = decoder.GetChars(bytes, 0, read, chars, 0, false); parser.Feed(chars, count);
                }
                token.ThrowIfCancellationRequested();
                return AnswerResponse(protocol, parser.Text, parser.Model);
            } catch (DecoderFallbackException) { throw new AiFault("invalid_response"); }
        }
        private sealed class AiTiming
        {
            private readonly Stopwatch clock = Stopwatch.StartNew();
            private readonly long requestBytes; private long? headers, firstBody, firstText;
            internal long ResponseBytes;
            internal AiTiming(long bytes) { requestBytes = bytes; }
            internal void Headers() { headers = clock.ElapsedMilliseconds; }
            internal void Body(int bytes) { if (!firstBody.HasValue) firstBody = clock.ElapsedMilliseconds; ResponseBytes += bytes; }
            internal void Text() { if (!firstText.HasValue) firstText = clock.ElapsedMilliseconds; }
            internal object Finish()
            { clock.Stop(); return SyncJson.Map("total_ms", clock.ElapsedMilliseconds, "headers_ms", headers, "first_body_ms", firstBody, "first_text_ms", firstText, "request_bytes", requestBytes, "response_bytes", ResponseBytes); }
        }
        private sealed class AiEvents
        {
            private readonly string protocol; private readonly Action<string> delta;
            private readonly StringBuilder line = new StringBuilder(), data = new StringBuilder(), text = new StringBuilder();
            private bool carriageReturn, initial = true, stopped, hasData; private string eventName;
            private bool messageStarted, messageEnded, blockOpen; private int nextBlock; private string blockType;
            internal bool Completed; internal string Text { get { return text.ToString(); } }
            internal string Model { get; private set; }
            internal AiEvents(string protocol, Action<string> delta) { this.protocol = protocol; this.delta = delta; }
            internal void Feed(char[] chars, int count)
            {
                for (int i = 0; i < count && !Completed; i++) {
                    char c = chars[i]; if (initial) { initial = false; if (c == '\ufeff') continue; }
                    if (c == '\r') { Line(); carriageReturn = true; }
                    else if (c == '\n') { if (!carriageReturn) Line(); carriageReturn = false; }
                    else { carriageReturn = false; line.Append(c); }
                }
            }
            private void Line()
            {
                string value = line.ToString(); line.Clear();
                if (value.Length == 0) {
                    if (hasData) Dispatch(data.ToString(), eventName);
                    data.Clear(); hasData = false; eventName = null; return;
                }
                if (value[0] == ':') return;
                int split = value.IndexOf(':'); string field = split < 0 ? value : value.Substring(0, split);
                string content = split < 0 ? "" : value.Substring(split + 1); if (content.StartsWith(" ", StringComparison.Ordinal)) content = content.Substring(1);
                if (field == "event") eventName = content;
                else if (field == "data") { if (hasData) data.Append('\n'); data.Append(content); hasData = true; }
            }
            private void Append(string value)
            { ValidateText(value); text.Append(value); if (value.Length > 0 && delta != null) delta(value); }
            private void Dispatch(string value, string name)
            {
                if (protocol == "chat_completions" && value.Trim() == "[DONE]") {
                    if (!stopped || text.ToString().Trim().Length == 0) throw new AiFault("invalid_response"); Completed = true; return;
                }
                var raw = JsonSyntax.Decode(value);
                if (AiData.Get(raw, "error") != null) throw new AiFault("invalid_response");
                if (protocol == "chat_completions") { Chat(raw); return; }
                string type = AiData.Get(raw, "type") as string;
                if (type == null || (!String.IsNullOrEmpty(name) && name != type && (protocol == "anthropic_messages" || name != "message"))) throw new AiFault("invalid_response");
                if (protocol == "anthropic_messages") { Messages(raw, type); return; }
                if (type == "response.output_text.delta") {
                    if (!(AiData.Get(raw, "delta") is string)) throw new AiFault("invalid_response"); Append((string)raw["delta"]); return;
                }
                if (type == "response.completed") {
                    var completed = AiData.Object(AiData.Get(raw, "response"), "invalid_response");
                    string final = AnswerText(protocol, completed);
                    if (text.Length == 0) Append(final); else if (text.ToString() != final) throw new AiFault("invalid_response");
                    Model = AiData.Get(completed, "model") as string;
                    Completed = true; return;
                }
                if (type == "response.output_item.added" || type == "response.output_item.done") {
                    var item = AiData.Object(AiData.Get(raw, "item"), "invalid_response");
                    if (Object.Equals(AiData.Get(item, "type"), "reasoning")) return;
                    if (!Object.Equals(AiData.Get(item, "type"), "message") || !Object.Equals(AiData.Get(item, "role"), "assistant") || Refused(AiData.Get(item, "refusal"))) throw new AiFault("invalid_response");
                    if (item.ContainsKey("content")) foreach (object content in AiData.Array(item["content"], "invalid_response")) {
                        var part = AiData.Object(content, "invalid_response");
                        if (!Object.Equals(AiData.Get(part, "type"), "output_text") || Refused(AiData.Get(part, "refusal"))) throw new AiFault("invalid_response");
                    }
                    return;
                }
                if (type == "response.content_part.added" || type == "response.content_part.done") {
                    var part = AiData.Object(AiData.Get(raw, "part"), "invalid_response");
                    if (!Object.Equals(AiData.Get(part, "type"), "output_text") || Refused(AiData.Get(part, "refusal"))) throw new AiFault("invalid_response"); return;
                }
                switch (type) {
                    case "response.created": case "response.in_progress": case "response.queued":
                    case "response.output_text.done": case "response.output_text.annotation.added":
                    case "response.reasoning_summary_part.added": case "response.reasoning_summary_part.done":
                    case "response.reasoning_summary_text.delta": case "response.reasoning_summary_text.done":
                    case "response.reasoning_text.delta": case "response.reasoning_text.done": return;
                    default: throw new AiFault("invalid_response");
                }
            }
            private void Messages(Dictionary<string, object> raw, string type)
            {
                if (Refused(AiData.Get(raw, "refusal")) || HasTools(raw) || AiData.Get(raw, "incomplete_details") != null) throw new AiFault("invalid_response");
                if (type == "ping") return;
                if (type == "message_start") {
                    var message = AiData.Object(AiData.Get(raw, "message"), "invalid_response");
                    if (messageStarted || !Object.Equals(AiData.Get(message, "type"), "message") || !Object.Equals(AiData.Get(message, "role"), "assistant") ||
                        AiData.Get(message, "stop_reason") != null || Refused(AiData.Get(message, "refusal")) ||
                        AiData.Get(message, "incomplete_details") != null || HasTools(message) ||
                        (message.ContainsKey("status") && !Object.Equals(message["status"], "in_progress")) ||
                        AiData.Array(AiData.Get(message, "content"), "invalid_response").Length != 0) throw new AiFault("invalid_response");
                    messageStarted = true; return;
                }
                if (!messageStarted) throw new AiFault("invalid_response");
                if (type == "message_stop") {
                    if (!messageEnded || blockOpen || text.ToString().Trim().Length == 0) throw new AiFault("invalid_response");
                    Completed = true; return;
                }
                if (messageEnded) throw new AiFault("invalid_response");
                if (type == "message_delta") {
                    var change = AiData.Object(AiData.Get(raw, "delta"), "invalid_response");
                    if (blockOpen || !Object.Equals(AiData.Get(change, "stop_reason"), "end_turn") || Refused(AiData.Get(change, "refusal")) ||
                        AiData.Get(change, "incomplete_details") != null || HasTools(change) ||
                        (change.ContainsKey("status") && !Object.Equals(change["status"], "completed"))) throw new AiFault("invalid_response");
                    messageEnded = true; return;
                }
                if (!(AiData.Get(raw, "index") is int) || (int)raw["index"] != nextBlock) throw new AiFault("invalid_response");
                if (type == "content_block_start") {
                    var part = AiData.Object(AiData.Get(raw, "content_block"), "invalid_response");
                    blockType = AiData.Get(part, "type") as string;
                    if (blockOpen || (blockType != "text" && blockType != "thinking" && blockType != "redacted_thinking") || Refused(AiData.Get(part, "refusal")) || HasTools(part)) throw new AiFault("invalid_response");
                    blockOpen = true;
                    if (blockType == "text") { if (!(AiData.Get(part, "text") is string)) throw new AiFault("invalid_response"); Append((string)part["text"]); }
                    return;
                }
                if (!blockOpen) throw new AiFault("invalid_response");
                if (type == "content_block_stop") { blockOpen = false; nextBlock++; return; }
                if (type == "content_block_delta") {
                    var change = AiData.Object(AiData.Get(raw, "delta"), "invalid_response"); string kind = AiData.Get(change, "type") as string;
                    if (Refused(AiData.Get(change, "refusal")) || HasTools(change)) throw new AiFault("invalid_response");
                    if (blockType == "text") {
                        if (kind != "text_delta" || !(AiData.Get(change, "text") is string) || Refused(AiData.Get(change, "refusal"))) throw new AiFault("invalid_response");
                        Append((string)change["text"]); return;
                    }
                    if (blockType == "thinking" && ((kind == "thinking_delta" && AiData.Get(change, "thinking") is string) || (kind == "signature_delta" && AiData.Get(change, "signature") is string))) return;
                }
                throw new AiFault("invalid_response");
            }
            private void Chat(Dictionary<string, object> raw)
            {
                object[] choices = AiData.Array(AiData.Get(raw, "choices"), "invalid_response"); if (choices.Length == 0) return;
                if (choices.Length != 1) throw new AiFault("invalid_response"); var choice = AiData.Object(choices[0], "invalid_response");
                if (!Object.Equals(AiData.Get(choice, "index"), 0)) throw new AiFault("invalid_response");
                var part = AiData.Object(AiData.Get(choice, "delta"), "invalid_response");
                if ((AiData.Get(part, "role") != null && !Object.Equals(part["role"], "assistant")) || Refused(AiData.Get(part, "refusal")) ||
                    AiData.Get(part, "function_call") != null || NonemptyTools(AiData.Get(part, "tool_calls"))) throw new AiFault("invalid_response");
                object content = AiData.Get(part, "content"); if (content != null && !(content is string)) throw new AiFault("invalid_response");
                if (stopped && content is string && ((string)content).Length > 0) throw new AiFault("invalid_response");
                if (content is string) Append((string)content);
                object reason = AiData.Get(choice, "finish_reason");
                if (reason != null) { if (!Object.Equals(reason, "stop") || stopped) throw new AiFault("invalid_response"); stopped = true; }
            }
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
                        string key = String(); if (result.ContainsKey(key)) throw new AiFault("invalid_response"); White(); Need(':'); White(); result[key] = Value(depth + 1);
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
