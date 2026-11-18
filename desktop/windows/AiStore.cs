using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.RegularExpressions;

namespace HomeInventory.Desktop
{
    // Only this directory is owned by the AI bridge. Construction is deliberately
    // side-effect free so a capabilities query cannot create files or read keys.
    internal sealed class AiStore
    {
        private const int HistoryLimit = 5 * 1024 * 1024;
        private static readonly object Gate = new object();
        private readonly string directory, configPath, historyPath;
        private readonly Func<Stream> openInitialKeys;

        internal AiStore(string dataDirectory, Func<Stream> openInitialKeys = null)
        {
            directory = Path.Combine(Path.GetFullPath(dataDirectory), "ai");
            configPath = Path.Combine(directory, "ai-config.json");
            historyPath = Path.Combine(directory, "history.bin");
            this.openInitialKeys = openInitialKeys ?? (() => Assembly.GetExecutingAssembly().GetManifestResourceStream("HomeInventory.PrivateAiDefaults"));
        }

        internal object ReadConfig()
        {
            lock (Gate) { return ReadInitialConfig(); }
        }

        private object ReadInitialConfig()
        {
            var config = ReadStoredConfig();
            var marker = Path.Combine(directory, "ai-defaults-v1.applied");
            try
            {
                if (Exists(marker)) return PublicConfig(config);
                using (var stream = openInitialKeys())
                {
                    if (stream == null) return PublicConfig(config);
                    if (stream.Length > 20000) throw new AiFault("storage_error");
                    using (var reader = new StreamReader(stream, SyncJson.Utf8))
                    {
                        var keys = AiData.Decode(reader.ReadToEnd(), "storage_error");
                        AiData.Keys(keys, "hx_api_key", "cherry_api_key");
                        var profiles = new List<object>();
                        foreach (object value in AiData.Array(config["profiles"]))
                        {
                            var profile = AiData.Object(value);
                            profile.Remove("secret_ref");
                            profile["key_action"] = "keep";
                            profiles.Add(profile);
                        }
                        var cherry = AddInitialProfile(profiles, "builtin_cherry", "Cherry", "https://gptch.cloud/v1", "deepseek-v4.1-flash", null, AiData.Secret(AiData.Get(keys, "cherry_api_key")));
                        AddInitialProfile(profiles, "builtin_hx", "HX", "https://ai.maok.shop/v1", "gpt-6.1-sol", "openai", AiData.Secret(AiData.Get(keys, "hx_api_key")));
                        var active = config["active_profile_id"] ?? cherry;
                        var result = SaveConfig(SyncJson.Map("version", 3, "active_profile_id", active, "profiles", profiles.ToArray()));
                        AiData.AtomicWrite(marker, new byte[] { 1 });
                        return result;
                    }
                }
            }
            catch (Exception) { throw new AiFault("storage_error"); }
        }

        private static string AddInitialProfile(List<object> profiles, string id, string name, string url, string model, string vendor, string key)
        {
            foreach (object value in profiles)
            {
                var profile = AiData.Object(value);
                if (Equals(profile["id"], id) || (Equals(profile["base_url"], url) && Equals(profile["protocol"], "chat_completions") && Equals(profile["auth_type"], "bearer")))
                    return (string)profile["id"];
            }
            if (profiles.Count == 50) return null;
            profiles.Add(SyncJson.Map("id", id, "name", name, "provider", "custom", "base_url", url,
                "protocol", "chat_completions", "model", model, "compatibility_mode", false, "capability_provider", vendor,
                "reasoning", vendor == "openai" ? SyncJson.Map("mode", "effort", "effort", "low") : SyncJson.Map("mode", "default"),
                "auth_type", "bearer", "model_catalog_mode", "standard", "key_action", "replace", "api_key", key));
            return id;
        }

        internal object SaveConfig(Dictionary<string, object> body)
        {
            lock (Gate)
            {
                var old = ReadStoredConfig();
                var previous = new Dictionary<string, Dictionary<string, object>>(StringComparer.Ordinal);
                foreach (object value in AiData.Array(old["profiles"]))
                {
                    var profile = AiData.Object(value);
                    previous.Add((string)profile["id"], profile);
                }
                body = AiData.Object(body);
                AiData.Keys(body, "version", "active_profile_id", "profiles"); int version = AiData.ConfigVersion(body);
                if ((int)old["version"] == 3 && version < 3) throw new AiFault("invalid_configuration");
                object[] input = AiData.Array(AiData.Get(body, "profiles"));
                if (input.Length > 50) throw new AiFault("invalid_configuration");
                var profiles = new List<object>();
                var replacements = new Dictionary<string, string>(StringComparer.Ordinal);
                var ids = new HashSet<string>(StringComparer.Ordinal);
                foreach (object value in input)
                {
                    var raw = AiData.Object(value);
                    if (version == 1) AiData.Keys(raw, "id", "name", "provider", "protocol", "base_url", "model", "compatibility_mode", "key_action", "api_key");
                    else if (version == 2) AiData.Keys(raw, "id", "name", "provider", "protocol", "base_url", "model", "compatibility_mode", "key_action", "api_key", "reasoning", "capability_provider", "model_catalog", "models_fetched_at");
                    else {
                        AiData.Keys(raw, "id", "name", "provider", "protocol", "base_url", "model", "compatibility_mode", "key_action", "api_key", "reasoning", "capability_provider", "model_catalog", "models_fetched_at", "auth_type", "model_catalog_mode");
                        if (!raw.ContainsKey("auth_type") || !raw.ContainsKey("model_catalog_mode")) throw new AiFault("invalid_configuration");
                    }
                    if (version < 3 && Object.Equals(AiData.Get(raw, "protocol"), "anthropic_messages")) throw new AiFault("invalid_configuration");
                    var normalized = AiData.Object(AiData.Clone(raw));
                    Dictionary<string, object> before;
                    string rawId = AiData.Id(AiData.Get(raw, "id"));
                    if (version == 1 && previous.TryGetValue(rawId, out before)) {
                        bool sameAddress = Object.Equals(before["base_url"], AiData.BaseUrl(AiData.Get(raw, "base_url")));
                        bool sameSource = sameAddress && Object.Equals(before["provider"], AiData.Get(raw, "provider")) && Object.Equals(before["protocol"], AiData.Get(raw, "protocol"));
                        bool sameSelection = Object.Equals(before["model"], AiData.Get(raw, "model")) &&
                            Object.Equals(before["provider"], AiData.Get(raw, "provider")) && Object.Equals(before["protocol"], AiData.Get(raw, "protocol"));
                        if (sameSelection) { normalized["reasoning"] = before["reasoning"]; normalized["capability_provider"] = before["capability_provider"]; }
                        if (sameSource) { normalized["model_catalog"] = before["model_catalog"]; normalized["models_fetched_at"] = before["models_fetched_at"]; }
                    }
                    var profile = AiData.Profile(normalized);
                    if (previous.TryGetValue(rawId, out before) && (!Object.Equals(before["base_url"], profile["base_url"]) ||
                        !Object.Equals(before["provider"], profile["provider"]) || !Object.Equals(before["protocol"], profile["protocol"]) ||
                        !Object.Equals(before["auth_type"], profile["auth_type"]) || !Object.Equals(before["model_catalog_mode"], profile["model_catalog_mode"]))) {
                        profile["model_catalog"] = new object[0]; profile["models_fetched_at"] = null;
                    }
                    string id = (string)profile["id"], action = AiData.Text(AiData.Get(raw, "key_action"), 10);
                    if (!ids.Add(id) || (action != "keep" && action != "replace" && action != "clear")) throw new AiFault("invalid_configuration");
                    if (action != "replace" && raw.ContainsKey("api_key")) throw new AiFault("invalid_configuration");
                    Dictionary<string, object> prior;
                    string reference = previous.TryGetValue(id, out prior) ? (string)prior["secret_ref"] : null;
                    if (reference != null && action == "keep" && !AiData.CanKeepKey(prior, profile))
                        throw new AiFault("invalid_configuration");
                    profile["secret_ref"] = action == "keep" ? reference : null;
                    if (action == "replace") replacements.Add(id, AiData.Secret(AiData.Get(raw, "api_key")));
                    profiles.Add(profile);
                }
                object active = Active(body, ids);
                var next = SyncJson.Map("version", version == 3 ? 3 : 2, "active_profile_id", active, "profiles", profiles.ToArray());
                var created = new List<string>();
                bool committed = false;
                try
                {
                    foreach (object value in profiles)
                    {
                        var profile = AiData.Object(value);
                        string secret;
                        if (replacements.TryGetValue((string)profile["id"], out secret))
                            profile["secret_ref"] = WriteNewSecret(secret, created);
                    }
                    // Prepare everything that can fail before the commit point.
                    object result = PublicConfig(next);
                    byte[] encoded = StoredBytes(next);
                    if (encoded.Length > AiData.Limit) throw new AiFault("invalid_configuration");
                    AiData.AtomicWrite(configPath, encoded);
                    committed = true;
                    var retained = References(next);
                    foreach (string reference in References(old))
                        if (!retained.Contains(reference)) TryDelete(KeyPath(reference));
                    return result;
                }
                catch (AiFault) { throw; }
                catch { throw new AiFault("storage_error"); }
                finally
                {
                    // A failed new blob/config write can only remove blobs created
                    // by this attempt, never any immutable blob from the old config.
                    if (!committed) foreach (string reference in created) TryDelete(KeyPath(reference));
                }
            }
        }

        internal AiEndpoint Resolve(string profileId)
        {
            lock (Gate)
            {
                profileId = AiData.Id(profileId);
                var config = ReadStoredConfig();
                foreach (object value in AiData.Array(config["profiles"]))
                {
                    var profile = AiData.Object(value);
                    if ((string)profile["id"] != profileId) continue;
                    string reference = (string)profile["secret_ref"];
                    if (reference == null) throw new AiFault("unauthorized");
                    byte[] plain = null;
                    try
                    {
                        byte[] encrypted = ReadBytes(KeyPath(reference), 64 * 1024);
                        plain = ProtectedData.Unprotect(encrypted, null, DataProtectionScope.CurrentUser);
                        string secret = SyncJson.Utf8.GetString(plain);
                        if (AiData.Secret(secret) != secret) throw new AiFault("storage_error");
                        return new AiEndpoint(profileId, (string)profile["base_url"], (string)profile["model"],
                            (string)profile["protocol"], secret, (bool)profile["compatibility_mode"], (string)profile["provider"],
                            (string)profile["capability_provider"], AiData.Object(profile["reasoning"]), SyncJson.Encode(profile),
                            (string)profile["auth_type"], (string)profile["model_catalog_mode"]);
                    }
                    catch { throw new AiFault("storage_error"); }
                    finally { if (plain != null) Array.Clear(plain, 0, plain.Length); }
                }
                throw new AiFault("invalid_configuration");
            }
        }

        internal object SelectConfig(Dictionary<string, object> body)
        {
            lock (Gate) {
                AiData.Keys(body, "profile_id", "model", "reasoning");
                string id = AiData.Id(AiData.Get(body, "profile_id")), model = AiData.Text(AiData.Get(body, "model"), 200, false, false);
                if (!Object.Equals(AiData.Get(body, "profile_id"), id) || model != model.Trim() || !body.ContainsKey("reasoning")) throw new AiFault("invalid_configuration");
                var config = ReadStoredConfig(); bool found = false;
                foreach (object value in AiData.Array(config["profiles"])) {
                    var profile = AiData.Object(value); if (!Object.Equals(profile["id"], id)) continue;
                    var candidate = AiData.Object(AiData.Clone(profile)); candidate["model"] = model; candidate["reasoning"] = body["reasoning"];
                    var validated = AiData.Profile(candidate);
                    profile["model"] = model; profile["reasoning"] = validated["reasoning"]; found = true; break;
                }
                if (!found) throw new AiFault("invalid_configuration");
                config["active_profile_id"] = id;
                object result = PublicConfig(config); byte[] bytes = StoredBytes(config);
                if (bytes.Length > AiData.Limit) throw new AiFault("invalid_configuration");
                try { AiData.AtomicWrite(configPath, bytes); return result; }
                catch { throw new AiFault("storage_error"); }
            }
        }

        internal object CacheModels(AiEndpoint endpoint, object response)
        {
            object[] catalog;
            try { catalog = AiModels.Catalog(AiData.Get(AiData.Object(response), "data"), true); }
            catch { throw new AiFault("invalid_response"); }
            lock (Gate) {
                var config = ReadStoredConfig();
                foreach (object value in AiData.Array(config["profiles"])) {
                    var profile = AiData.Object(value);
                    if (!Object.Equals(profile["id"], endpoint.Id)) continue;
                    if (endpoint.Snapshot == null || SyncJson.Encode(profile) != endpoint.Snapshot) throw new AiFault("cancelled");
                    profile["model_catalog"] = catalog;
                    profile["models_fetched_at"] = DateTime.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'", System.Globalization.CultureInfo.InvariantCulture);
                    try {
                        byte[] bytes = StoredBytes(config);
                        if (bytes.Length > AiData.Limit) throw new AiFault("storage_error");
                        AiData.AtomicWrite(configPath, bytes);
                        return PublicConfig(config);
                    } catch (AiFault) { throw; } catch { throw new AiFault("storage_error"); }
                }
                throw new AiFault("cancelled");
            }
        }

        internal object AssistantState(Dictionary<string, object> body)
        {
            lock (Gate) {
                string path = Path.Combine(directory, "assistant.bin"); byte[] plain = null;
                try {
                    if (body != null) {
                        AiData.Keys(body, "document"); var document = AiData.Object(AiData.Get(body, "document"));
                        plain = SyncJson.Utf8.GetBytes(SyncJson.Encode(document));
                        if (plain.Length > 1024 * 1024) throw new AiFault("invalid_configuration");
                        AiData.AtomicWrite(path, ProtectedData.Protect(plain, null, DataProtectionScope.CurrentUser)); return document;
                    }
                    if (!Exists(path)) return SyncJson.Map();
                    plain = ProtectedData.Unprotect(ReadBytes(path, 1024 * 1024 + 65536), null, DataProtectionScope.CurrentUser);
                    if (plain.Length > 1024 * 1024) throw new AiFault("storage_error");
                    return AiData.Decode(SyncJson.Utf8.GetString(plain), "storage_error");
                } catch (AiFault) { throw; } catch { throw new AiFault("storage_error"); }
                finally { if (plain != null) Array.Clear(plain, 0, plain.Length); }
            }
        }

        internal object LoadHistory()
        {
            lock (Gate)
            {
                byte[] plain = null;
                try
                {
                    if (!Exists(historyPath)) return EmptyHistory();
                    plain = ProtectedData.Unprotect(ReadBytes(historyPath, HistoryLimit + 64 * 1024), null, DataProtectionScope.CurrentUser);
                    if (plain.Length > HistoryLimit) throw new AiFault("storage_error");
                    return History(AiData.Decode(SyncJson.Utf8.GetString(plain), "storage_error"));
                }
                catch { throw new AiFault("storage_error"); }
                finally { if (plain != null) Array.Clear(plain, 0, plain.Length); }
            }
        }

        internal object SaveHistory(Dictionary<string, object> body)
        {
            lock (Gate)
            {
                body = AiData.Object(body); AiData.Keys(body, "document");
                // Authenticate and validate the prior file before replacing it.
                // A corrupt history needs an explicit clear, never an implicit reset.
                var previous = AiData.Object(LoadHistory());
                var incoming = AiData.Object(AiData.Get(body, "document"));
                if ((int)previous["version"] >= 3 && Convert.ToInt32(AiData.Get(incoming, "version")) < (int)previous["version"]) throw new AiFault("invalid_configuration");
                object document = History(incoming);
                byte[] plain = SyncJson.Utf8.GetBytes(SyncJson.Encode(document));
                if (plain.Length > HistoryLimit) throw new AiFault("invalid_configuration");
                try
                {
                    AiData.AtomicWrite(historyPath, ProtectedData.Protect(plain, null, DataProtectionScope.CurrentUser));
                    return document;
                }
                catch { throw new AiFault("storage_error"); }
                finally { Array.Clear(plain, 0, plain.Length); }
            }
        }

        internal object ClearHistory()
        {
            lock (Gate)
            {
                try { if (Exists(historyPath)) File.Delete(historyPath); return EmptyHistory(); }
                catch { throw new AiFault("storage_error"); }
            }
        }

        private Dictionary<string, object> ReadStoredConfig()
        {
            try
            {
                if (!Exists(configPath)) return SyncJson.Map("version", 2, "active_profile_id", null, "profiles", new object[0]);
                var raw = AiData.Decode(SyncJson.Utf8.GetString(ReadBytes(configPath, AiData.Limit)), "storage_error");
                AiData.Keys(raw, "version", "active_profile_id", "profiles"); int version = AiData.ConfigVersion(raw);
                object[] input = AiData.Array(AiData.Get(raw, "profiles"));
                if (input.Length > 50) throw new AiFault("storage_error");
                var profiles = new List<object>(); var ids = new HashSet<string>(StringComparer.Ordinal);
                foreach (object value in input)
                {
                    var item = AiData.Object(value);
                    if (version == 1) AiData.Keys(item, "id", "name", "provider", "protocol", "base_url", "model", "compatibility_mode", "secret_ref");
                    else if (version == 2) {
                        AiData.Keys(item, "id", "name", "provider", "protocol", "base_url", "model", "compatibility_mode", "secret_ref", "reasoning", "capability_provider", "model_catalog", "models_fetched_at");
                        foreach (string field in new string[] { "reasoning", "capability_provider", "model_catalog", "models_fetched_at" }) if (!item.ContainsKey(field)) throw new AiFault("storage_error");
                    }
                    else {
                        AiData.Keys(item, "id", "name", "provider", "protocol", "base_url", "model", "compatibility_mode", "secret_ref", "reasoning", "capability_provider", "model_catalog", "models_fetched_at", "auth_type", "model_catalog_mode");
                        foreach (string field in new string[] { "reasoning", "capability_provider", "model_catalog", "models_fetched_at", "auth_type", "model_catalog_mode" }) if (!item.ContainsKey(field)) throw new AiFault("storage_error");
                    }
                    if (version < 3 && Object.Equals(AiData.Get(item, "protocol"), "anthropic_messages")) throw new AiFault("storage_error");
                    var profile = AiData.Profile(item);
                    if (!ids.Add((string)profile["id"])) throw new AiFault("storage_error");
                    if (!item.ContainsKey("secret_ref")) throw new AiFault("storage_error");
                    object reference = AiData.Get(item, "secret_ref");
                    if (reference != null && (!(reference is string) || !Regex.IsMatch((string)reference, "^[a-f0-9]{32}$"))) throw new AiFault("storage_error");
                    profile["secret_ref"] = reference; profiles.Add(profile);
                }
                return SyncJson.Map("version", version == 3 ? 3 : 2, "active_profile_id", Active(raw, ids), "profiles", profiles.ToArray());
            }
            catch { throw new AiFault("storage_error"); }
        }

        private static object Active(Dictionary<string, object> value, HashSet<string> ids)
        {
            object active;
            if (!value.TryGetValue("active_profile_id", out active)) throw new AiFault("invalid_configuration");
            if (ids.Count == 0)
            { if (active != null) throw new AiFault("invalid_configuration"); return null; }
            string id = AiData.Id(active);
            if (!ids.Contains(id)) throw new AiFault("invalid_configuration");
            return id;
        }

        private static object PublicConfig(Dictionary<string, object> config)
        {
            var profiles = new List<object>();
            foreach (object value in AiData.Array(config["profiles"]))
            {
                var profile = AiData.Profile(AiData.Object(value));
                if ((int)config["version"] < 3) { profile.Remove("auth_type"); profile.Remove("model_catalog_mode"); }
                profile["has_key"] = AiData.Get(AiData.Object(value), "secret_ref") != null;
                profiles.Add(profile);
            }
            return SyncJson.Map("version", config["version"], "active_profile_id", config["active_profile_id"], "profiles", profiles.ToArray());
        }

        private static byte[] StoredBytes(Dictionary<string, object> config)
        {
            var stored = AiData.Object(AiData.Clone(config));
            if ((int)stored["version"] < 3) foreach (object value in AiData.Array(stored["profiles"])) {
                var profile = AiData.Object(value); profile.Remove("auth_type"); profile.Remove("model_catalog_mode");
            }
            return SyncJson.Utf8.GetBytes(SyncJson.Encode(stored));
        }

        private string WriteNewSecret(string secret, List<string> created)
        {
            Directory.CreateDirectory(directory);
            string reference = SyncJson.Random(16), path = KeyPath(reference);
            byte[] plain = SyncJson.Utf8.GetBytes(secret);
            try
            {
                byte[] encrypted = ProtectedData.Protect(plain, null, DataProtectionScope.CurrentUser);
                // CreateNew is essential: even a random-name collision cannot
                // overwrite a key referenced by the committed configuration.
                using (var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    created.Add(reference);
                    stream.Write(encrypted, 0, encrypted.Length); stream.Flush(true);
                }
                return reference;
            }
            finally { Array.Clear(plain, 0, plain.Length); }
        }

        private string KeyPath(string reference) { return Path.Combine(directory, "key-" + reference + ".bin"); }
        private static HashSet<string> References(Dictionary<string, object> config)
        {
            var result = new HashSet<string>(StringComparer.Ordinal);
            foreach (object value in AiData.Array(config["profiles"]))
            {
                string reference = (string)AiData.Object(value)["secret_ref"];
                if (reference != null) result.Add(reference);
            }
            return result;
        }
        private static bool Exists(string path)
        {
            // File.Exists hides access failures and directories. GetAttributes
            // distinguishes truly absent state from corrupt/inaccessible state.
            try
            {
                if ((File.GetAttributes(path) & FileAttributes.Directory) != 0) throw new IOException();
                return true;
            }
            catch (FileNotFoundException) { return false; }
            catch (DirectoryNotFoundException)
            {
                if (File.Exists(Path.GetDirectoryName(path))) throw new IOException();
                return false;
            }
        }
        private static byte[] ReadBytes(string path, int maximum)
        {
            using (var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (stream.Length > maximum) throw new IOException();
                byte[] bytes = new byte[(int)stream.Length]; int offset = 0;
                while (offset < bytes.Length)
                {
                    int read = stream.Read(bytes, offset, bytes.Length - offset);
                    if (read == 0) throw new EndOfStreamException();
                    offset += read;
                }
                return bytes;
            }
        }
        private static void TryDelete(string path) { try { File.Delete(path); } catch { } }
        private static Dictionary<string, object> EmptyHistory() { return SyncJson.Map("version", 2, "conversations", new object[0]); }

        // All history remains data only, never an action receipt:
        // v3 additionally admits organize/organize_draft and a full import document.
        // conversations: id/mode/messages + optional title/updated_at/draft;
        // messages: id/role + optional content/created_at/action_id/generation;
        // v2 additionally permits validated, informational execution metadata.
        // draft: AiDraft (ask/add_items/setup_draft) containing household-import
        // metadata/items only. Optional reminders/lists must be empty. Every
        // nested object has a whitelist; custom_values accepts scalars only and
        // rejects credential/permission/image key names. Text permits controls.
        private static Dictionary<string, object> History(Dictionary<string, object> raw)
        {
            AiData.Keys(raw, "version", "conversations"); object rawVersion = AiData.Get(raw, "version"); if (!(rawVersion is int) || (int)rawVersion < 1 || (int)rawVersion > 4) throw new AiFault("invalid_configuration"); int version = (int)rawVersion;
            object[] input = AiData.Array(AiData.Get(raw, "conversations"));
            if (input.Length > 100) throw new AiFault("invalid_configuration");
            var conversations = new List<object>(); var conversationIds = new HashSet<string>(StringComparer.Ordinal);
            foreach (object value in input)
            {
                var item = AiData.Object(value);
                AiData.Keys(item, "id", "mode", "messages", "title", "updated_at", "draft");
                string mode = HText(AiData.Get(item, "mode"), true);
                if (mode != "daily" && mode != "setup" && !(version >= 3 && mode == "organize")) throw new AiFault("invalid_configuration");
                var conversation = SyncJson.Map("id", HText(AiData.Get(item, "id"), true), "mode", mode);
                if (!conversationIds.Add((string)conversation["id"])) throw new AiFault("invalid_configuration");
                CopyText(item, conversation, "title", "updated_at");
                var messages = new List<object>(); var messageIds = new HashSet<string>(StringComparer.Ordinal);
                foreach (object entry in AiData.Array(AiData.Get(item, "messages")))
                {
                    var message = AiData.Object(entry);
                    if (version == 1) AiData.Keys(message, "id", "role", "content", "created_at", "action_id", "generation");
                    else AiData.Keys(message, "id", "role", "content", "created_at", "action_id", "generation", "execution");
                    string role = HText(AiData.Get(message, "role"), true);
                    if (role != "user" && role != "assistant") throw new AiFault("invalid_configuration");
                    var output = SyncJson.Map("id", HText(AiData.Get(message, "id"), true), "role", role);
                    if (!messageIds.Add((string)output["id"])) throw new AiFault("invalid_configuration");
                    CopyText(message, output, "content", "created_at", "action_id", "generation");
                    if (message.ContainsKey("execution")) output["execution"] = Execution(AiData.Object(message["execution"]));
                    messages.Add(output);
                }
                conversation["messages"] = messages.ToArray();
                if (item.ContainsKey("draft")) conversation["draft"] = item["draft"] == null ? null : Draft(AiData.Object(item["draft"]), mode);
                conversations.Add(conversation);
            }
            var result = SyncJson.Map("version", version >= 3 ? version : 2, "conversations", conversations.ToArray());
            if (SyncJson.Utf8.GetByteCount(SyncJson.Encode(result)) > HistoryLimit) throw new AiFault("invalid_configuration");
            return result;
        }

        private static object Execution(Dictionary<string, object> raw)
        {
            AiData.Keys(raw, "profile_id", "model", "reasoning");
            string id = AiData.Id(AiData.Get(raw, "profile_id")), model = AiData.Text(AiData.Get(raw, "model"), 200, false, false);
            if (!Object.Equals(AiData.Get(raw, "profile_id"), id) || model != model.Trim()) throw new AiFault("invalid_configuration");
            var reasoning = AiModels.Reasoning(AiData.Get(raw, "reasoning"));
            if ((string)reasoning["mode"] == "effort") {
                string effort = (string)reasoning["effort"];
                if (effort != "low" && effort != "medium" && effort != "high" && effort != "xhigh" && effort != "max") throw new AiFault("invalid_configuration");
            }
            return SyncJson.Map("profile_id", id, "model", model, "reasoning", reasoning);
        }

        private static object Draft(Dictionary<string, object> raw, string mode)
        {
            if (mode == "organize" && Object.Equals(AiData.Get(raw, "action"), "organize_draft")) AiData.Keys(raw, "version", "action", "reply", "document", "excluded");
            else AiData.Keys(raw, "version", "action", "reply", "document");
            AiData.Version(raw);
            string action = HText(AiData.Get(raw, "action"), true), reply = HText(AiData.Get(raw, "reply"), false);
            if (!raw.ContainsKey("document")) throw new AiFault("invalid_configuration");
            if (action == "ask")
            {
                if (reply.Trim().Length == 0 || raw["document"] != null) throw new AiFault("invalid_configuration");
                return SyncJson.Map("version", 1, "action", action, "reply", reply, "document", null);
            }
            if (action != (mode == "daily" ? "add_items" : mode == "organize" ? "organize_draft" : "setup_draft") || reply.Length != 0) throw new AiFault("invalid_configuration");
            var document = ImportDocument(AiData.Object(raw["document"]), mode == "organize");
            if (mode == "daily" && AiData.Array(document["items"]).Length == 0) throw new AiFault("invalid_configuration");
            var result = SyncJson.Map("version", 1, "action", action, "reply", reply, "document", document);
            if (raw.ContainsKey("excluded")) {
                var excluded = new List<object>();
                foreach (object value in AiData.Array(raw["excluded"])) {
                    if (excluded.Count >= 20000) throw new AiFault("invalid_configuration");
                    var entry = AiData.Object(value); AiData.Keys(entry, "name", "reason");
                    excluded.Add(SyncJson.Map("name", HText(AiData.Get(entry, "name"), true), "reason", HText(AiData.Get(entry, "reason"), true)));
                }
                result["excluded"] = excluded.ToArray();
            }
            return result;
        }

        private static Dictionary<string, object> ImportDocument(Dictionary<string, object> raw, bool full)
        {
            AiData.Keys(raw, "format", "version", "metadata", "items", "reminders", "lists"); AiData.Version(raw);
            if (HText(AiData.Get(raw, "format"), true) != "household-import") throw new AiFault("invalid_configuration");
            object[] metadata = raw.ContainsKey("metadata") ? AiData.Array(raw["metadata"]) : new object[0];
            object[] items = raw.ContainsKey("items") ? AiData.Array(raw["items"]) : new object[0];
            object[] reminders = raw.ContainsKey("reminders") ? AiData.Array(raw["reminders"]) : new object[0];
            object[] lists = raw.ContainsKey("lists") ? AiData.Array(raw["lists"]) : new object[0];
            if (!full && (reminders.Length != 0 || lists.Length != 0)) throw new AiFault("invalid_configuration");
            int count = metadata.Length + items.Length + reminders.Length + lists.Length;
            if (count == 0 || count > 20000) throw new AiFault("invalid_configuration");
            var outputMetadata = new List<object>(); var outputItems = new List<object>();
            foreach (object entry in metadata)
            {
                var item = AiData.Object(entry); AiData.Keys(item, "kind", "value", "fields", "custom_fields");
                string kind = HText(AiData.Get(item, "kind"), true);
                if (kind != "location" && kind != "category" && kind != "state" && kind != "tag" && kind != "brand") throw new AiFault("invalid_configuration");
                var output = SyncJson.Map("kind", kind, "value", HText(AiData.Get(item, "value"), true));
                if (item.ContainsKey("fields")) output["fields"] = TextArray(item["fields"]);
                if (item.ContainsKey("custom_fields"))
                {
                    var fields = new List<object>();
                    foreach (object value in AiData.Array(item["custom_fields"]))
                    {
                        var field = AiData.Object(value); AiData.Keys(field, "key", "label", "type");
                        string type = HText(AiData.Get(field, "type"), true), key = HText(AiData.Get(field, "key"), true);
                        if (type != "text" && type != "number" && type != "date") throw new AiFault("invalid_configuration");
                        SafeCustomKey(key);
                        fields.Add(SyncJson.Map("key", key, "label", HText(AiData.Get(field, "label"), true), "type", type));
                    }
                    output["custom_fields"] = fields.ToArray();
                }
                outputMetadata.Add(output);
            }
            foreach (object entry in items)
            {
                var item = AiData.Object(entry);
                AiData.Keys(item, "key", "name", "quantity", "location", "category", "state", "brand", "unit", "min_quantity", "reminder_days", "reminder_time", "due_date", "purchased_date", "shelf_life_days", "price", "season", "tags", "custom_values", "note");
                object quantity = AiData.Get(item, "quantity"); Number(quantity);
                if (Convert.ToDouble(quantity) < 0) throw new AiFault("invalid_configuration");
                var output = SyncJson.Map("name", HText(AiData.Get(item, "name"), true), "quantity", quantity);
                foreach (string key in new string[] { "key", "location", "category", "state", "brand", "unit", "reminder_time", "due_date", "purchased_date", "season", "note" })
                    if (item.ContainsKey(key)) output[key] = item[key] == null ? null : HText(item[key], false);
                foreach (string key in new string[] { "min_quantity", "reminder_days", "shelf_life_days", "price" })
                    if (item.ContainsKey(key)) { if (item[key] != null) Number(item[key]); output[key] = item[key]; }
                if (item.ContainsKey("tags")) output["tags"] = TextArray(item["tags"]);
                if (item.ContainsKey("custom_values"))
                {
                    var custom = new Dictionary<string, object>();
                    foreach (var pair in AiData.Object(item["custom_values"]))
                    {
                        SafeCustomKey(pair.Key);
                        if (pair.Value is string) custom.Add(pair.Key, HText(pair.Value, false));
                        else { if (pair.Value != null) Number(pair.Value); custom.Add(pair.Key, pair.Value); }
                    }
                    output["custom_values"] = custom;
                }
                outputItems.Add(output);
            }
            var result = SyncJson.Map("format", "household-import", "version", 1, "metadata", outputMetadata.ToArray(), "items", outputItems.ToArray());
            if (full) {
                var outputReminders = new List<object>();
                foreach (object entry in reminders) {
                    var reminder = AiData.Object(entry);
                    AiData.Keys(reminder, "name", "due_date", "reminder_days", "reminder_time", "period_unit", "period_interval", "note");
                    var output = SyncJson.Map("name", HText(AiData.Get(reminder, "name"), true), "due_date", HText(AiData.Get(reminder, "due_date"), true));
                    CopyImportScalars(reminder, output, "reminder_time", "period_unit", "note", "reminder_days", "period_interval");
                    outputReminders.Add(output);
                }
                var outputLists = new List<object>();
                foreach (object entry in lists) {
                    var list = AiData.Object(entry); AiData.Keys(list, "name", "note", "kind", "scene", "entries");
                    var output = SyncJson.Map("name", HText(AiData.Get(list, "name"), true));
                    CopyImportScalars(list, output, "note", "kind", "scene");
                    var entries = new List<object>();
                    foreach (object value in list.ContainsKey("entries") ? AiData.Array(list["entries"]) : new object[0]) {
                        if (++count > 20000) throw new AiFault("invalid_configuration");
                        var item = AiData.Object(value); AiData.Keys(item, "title", "quantity", "checked", "slot", "item_key");
                        var itemOutput = SyncJson.Map("title", HText(AiData.Get(item, "title"), true));
                        CopyImportScalars(item, itemOutput, "slot", "item_key", "quantity");
                        if (item.ContainsKey("checked")) {
                            if (item["checked"] is bool) itemOutput["checked"] = item["checked"];
                            else CopyImportScalars(item, itemOutput, "checked");
                        }
                        entries.Add(itemOutput);
                    }
                    output["entries"] = entries.ToArray(); outputLists.Add(output);
                }
                result["reminders"] = outputReminders.ToArray(); result["lists"] = outputLists.ToArray();
            }
            return result;
        }
        // Optional primitive errors belong to the household preview, where the
        // user sees warnings. Nested structures and unlisted fields stay denied.
        private static void CopyImportScalars(Dictionary<string, object> source, Dictionary<string, object> target, params string[] keys)
        { foreach (string key in keys) if (source.ContainsKey(key)) { if (source[key] is string) HText(source[key], false); else if (source[key] != null) Number(source[key]); target[key] = source[key]; } }
        private static void SafeCustomKey(string key)
        {
            string normalized = Regex.Replace(key.ToLowerInvariant(), "[^a-z0-9]", "");
            foreach (string denied in new string[] {
                "apikey", "authorization", "credentials", "credential", "password", "secret", "secretref", "keyaction",
                "auth", "authentication", "token", "accesstoken", "refreshtoken", "clientsecret", "headers",
                "permissions", "permission", "roles", "role", "members", "memberid", "devices", "deviceid", "invitationtoken",
                "photo", "photos", "photohash", "photodata", "photobase64", "photoid", "photourl",
                "image", "images", "imageurl", "imagedata", "imagebase64", "mime", "mimetype"
            }) if (normalized == denied) throw new AiFault("invalid_configuration");
            if (key.Length == 0) throw new AiFault("invalid_configuration");
        }
        private static void Number(object value)
        {
            if (!(value is int) && !(value is long) && !(value is decimal) && !(value is double) && !(value is float)) throw new AiFault("invalid_configuration");
            double number = Convert.ToDouble(value);
            if (Double.IsNaN(number) || Double.IsInfinity(number)) throw new AiFault("invalid_configuration");
        }
        private static string HText(object value, bool required)
        {
            string text = value as string;
            if (text == null || text.Length > HistoryLimit || (required && text.Trim().Length == 0)) throw new AiFault("invalid_configuration");
            return text;
        }
        private static object[] TextArray(object raw)
        {
            var output = new List<object>();
            foreach (object value in AiData.Array(raw)) output.Add(HText(value, false));
            return output.ToArray();
        }
        private static void CopyText(Dictionary<string, object> source, Dictionary<string, object> target, params string[] keys)
        { foreach (string key in keys) if (source.ContainsKey(key)) target[key] = HText(source[key], false); }
    }
}
