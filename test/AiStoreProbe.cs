using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using HomeInventory.Desktop;

// Test-only, synthetic data. The caller supplies a disposable Windows test root.
// Compile with AiStore.cs, AiCommon.cs, SyncCommon.cs, System.Security and
// System.Web.Extensions; Run does not inspect a real application data directory.
internal static class AiStoreProbe
{
    private const string FirstKey = "synthetic-ai-store-key-one";
    private const string SecondKey = "synthetic-ai-store-key-two";
    private static int count;

    internal static int Run(string tempDataRoot)
    {
        count = 0;
        string data = Path.Combine(Path.GetFullPath(tempDataRoot), "ai-store-probe-" + Guid.NewGuid().ToString("N"));
        string ai = Path.Combine(data, "ai"), config = Path.Combine(ai, "ai-config.json"), history = Path.Combine(ai, "history.bin");
        var store = new AiStore(data);
        Check(!Directory.Exists(data), "store construction creates no files");
        Check(Profiles(store.ReadConfig()).Length == 0 && !Directory.Exists(data), "initial config read is empty without creating files");
        Check(Conversations(store.LoadHistory()).Length == 0 && !Directory.Exists(data), "initial history read is empty without creating files");
        VerifyInitialConnections(data);
        Directory.CreateDirectory(data);
        string household = Path.Combine(data, "household.db"), recovery = Path.Combine(data, "sync-recovery.json");
        File.WriteAllText(household, "synthetic-household-sentinel", SyncJson.Utf8);
        File.WriteAllText(recovery, "synthetic-sync-recovery-sentinel", SyncJson.Utf8);

        object saved = store.SaveConfig(Config(Profile("replace", FirstKey)));
        Check(Profiles(saved).Length == 1 && (bool)ProfileResult(saved)["has_key"], "config save returns a public configured profile");
        string reference = Reference(config), keyPath = KeyPath(ai, reference);
        Check(ProtectedSecret(keyPath) == FirstKey, "key blob uses CurrentUser DPAPI");
        Check(!Contains(File.ReadAllBytes(keyPath), SyncJson.Utf8.GetBytes(FirstKey)), "key blob contains no plaintext key bytes");
        Check(!File.ReadAllText(config, SyncJson.Utf8).Contains(FirstKey), "ordinary config contains no plaintext key");
        PublicOnly(saved); PublicOnly(store.ReadConfig());
        AiEndpoint endpoint = store.Resolve("main");
        Check(endpoint.Key == FirstKey && endpoint.BaseUrl == "https://example.invalid/v1" && endpoint.Model == "gpt-5.5" && endpoint.Protocol == "responses", "resolve uses the saved endpoint and key");
        Fault("invalid_configuration", delegate { store.Resolve("missing"); }, "unknown profile is rejected");

        store.SaveConfig(Config(Profile("keep", null)));
        Check(Reference(config) == reference && Directory.GetFiles(ai, "key-*.bin").Length == 1, "keep preserves the existing immutable key reference");
        store.SaveConfig(Config(Profile("replace", FirstKey)));
        string replacement = Reference(config);
        Check(replacement != reference && !File.Exists(keyPath) && ProtectedSecret(KeyPath(ai, replacement)) == FirstKey, "replacing with the same key creates a fresh blob and removes the old blob");
        reference = replacement;
        store.SaveConfig(Config(Profile("replace", SecondKey)));
        Check(Reference(config) != reference && !File.Exists(KeyPath(ai, reference)) && store.Resolve("main").Key == SecondKey, "replacing a key changes the immutable reference");
        reference = Reference(config);
        store.SaveConfig(Config(Profile("clear", null)));
        Check(!(bool)ProfileResult(store.ReadConfig())["has_key"] && !File.Exists(KeyPath(ai, reference)), "clear removes the key after config commit");
        Fault("unauthorized", delegate { store.Resolve("main"); }, "a profile without a key cannot resolve");
        store.SaveConfig(Config(Profile("replace", FirstKey)));
        reference = Reference(config);
        store.SaveConfig(SyncJson.Map("version", 1, "active_profile_id", null, "profiles", new object[0]));
        Check(Profiles(store.ReadConfig()).Length == 0 && !File.Exists(KeyPath(ai, reference)), "removing a profile removes its unreferenced key");

        var other = Profile("keep", null); other["id"] = "other"; other["name"] = "Synthetic second connection";
        store.SaveConfig(SyncJson.Map("version", 1, "active_profile_id", "main", "profiles", new object[] { Profile("replace", FirstKey), other }));
        reference = Reference(config);
        var shared = SyncJson.Decode(File.ReadAllText(config, SyncJson.Utf8));
        AiData.Object(AiData.Array(shared["profiles"])[1])["secret_ref"] = reference;
        File.WriteAllText(config, SyncJson.Encode(shared), SyncJson.Utf8);
        store.SaveConfig(SyncJson.Map("version", 1, "active_profile_id", "main", "profiles", new object[] { Profile("clear", null), other }));
        Check(File.Exists(KeyPath(ai, reference)) && store.Resolve("other").Key == FirstKey, "clearing one profile preserves a key still referenced by another profile");
        store.SaveConfig(SyncJson.Map("version", 1, "active_profile_id", null, "profiles", new object[0]));
        Check(!File.Exists(KeyPath(ai, reference)), "shared key is removed only after its last reference is removed");

        store.SaveConfig(Config(Profile("replace", FirstKey)));
        byte[] baseline = File.ReadAllBytes(config);
        string[] invalidUrls = { "http://example.invalid/v1", "https://user:pass@example.invalid/v1", "https://example.invalid/v1?key=value", "https://example.invalid/v1#fragment", "https://example.invalid/v1/responses", "https://example.invalid/v1/chat/completions", "https://example.invalid/v1/models", "https://example.invalid/with space" };
        foreach (string url in invalidUrls)
        {
            var profile = Profile("keep", null); profile["base_url"] = url;
            Fault("invalid_configuration", delegate { store.SaveConfig(Config(profile)); }, "invalid BaseURL rejected");
        }
        var badModel = Profile("keep", null); badModel["model"] = " gpt-5.5";
        Fault("invalid_configuration", delegate { store.SaveConfig(Config(badModel)); }, "leading model whitespace rejected");
        badModel["model"] = "gpt-5.5 ";
        Fault("invalid_configuration", delegate { store.SaveConfig(Config(badModel)); }, "trailing model whitespace rejected");
        var badActive = Config(Profile("keep", null)); badActive["active_profile_id"] = "missing";
        Fault("invalid_configuration", delegate { store.SaveConfig(badActive); }, "unknown active id rejected");
        badActive["active_profile_id"] = null;
        Fault("invalid_configuration", delegate { store.SaveConfig(badActive); }, "nonempty profile set requires an active id");
        Fault("invalid_configuration", delegate { store.SaveConfig(SyncJson.Map("version", 1, "active_profile_id", "main", "profiles", new object[0])); }, "empty profile set requires a null active id");
        Fault("invalid_configuration", delegate { store.SaveConfig(SyncJson.Map("version", 1, "active_profile_id", "main", "profiles", new object[] { Profile("keep", null), Profile("keep", null) })); }, "duplicate profile ids rejected");
        var tooMany = new object[51];
        for (int i = 0; i < tooMany.Length; i++) { var profile = Profile("clear", null); profile["id"] = "profile" + i; tooMany[i] = profile; }
        Fault("invalid_configuration", delegate { store.SaveConfig(SyncJson.Map("version", 1, "active_profile_id", "profile0", "profiles", tooMany)); }, "more than fifty profiles rejected");
        var suppliedToKeep = Profile("keep", FirstKey);
        Fault("invalid_configuration", delegate { store.SaveConfig(Config(suppliedToKeep)); }, "keep may not carry api_key");
        Fault("invalid_configuration", delegate { store.SaveConfig(Config(Profile("replace", null))); }, "replace requires a key");
        Fault("invalid_configuration", delegate { store.SaveConfig(Config(Profile("replace", "  "))); }, "replace rejects a blank key");
        var changedUrl = Profile("keep", null); changedUrl["base_url"] = "https://different.invalid/api";
        Fault("invalid_configuration", delegate { store.SaveConfig(Config(changedUrl)); }, "changed BaseURL cannot keep an old service key");
        Check(Equal(baseline, File.ReadAllBytes(config)), "validation failures preserve the complete old config");

        // FileShare.Read denies delete/replace on Windows. New-key creation
        // succeeds first, making this an actual failure at the config commit.
        reference = Reference(config); keyPath = KeyPath(ai, reference);
        byte[] oldBlob = File.ReadAllBytes(keyPath);
        int oldKeyCount = Directory.GetFiles(ai, "key-*.bin").Length;
        using (var locked = new FileStream(config, FileMode.Open, FileAccess.Read, FileShare.Read))
            Fault("storage_error", delegate { store.SaveConfig(Config(Profile("replace", SecondKey))); }, "failed config replacement reports storage_error");
        Check(Equal(baseline, File.ReadAllBytes(config)) && Equal(oldBlob, File.ReadAllBytes(keyPath)) && Directory.GetFiles(ai, "key-*.bin").Length == oldKeyCount, "failed config commit preserves old config/key and cleans only newly created blobs");
        Check(store.Resolve("main").Key == FirstKey, "old key remains usable after a failed replacement");

        // Post-commit garbage collection is best effort, not a transaction error.
        using (var locked = new FileStream(keyPath, FileMode.Open, FileAccess.Read, FileShare.Read))
            store.SaveConfig(Config(Profile("replace", SecondKey)));
        Check(File.Exists(keyPath) && Reference(config) != reference && store.Resolve("main").Key == SecondKey, "locked obsolete blob does not misreport a committed save as failed");
        File.Delete(keyPath);
        changedUrl = Profile("clear", null); changedUrl["base_url"] = "https://different.invalid/api/";
        store.SaveConfig(Config(changedUrl));
        Check(!(bool)ProfileResult(store.ReadConfig())["has_key"] && (string)ProfileResult(store.ReadConfig())["base_url"] == "https://different.invalid/api", "changed BaseURL accepts explicit clear and normalizes trailing slash");
        changedUrl["key_action"] = "replace"; changedUrl["api_key"] = FirstKey;
        store.SaveConfig(Config(changedUrl));
        var disk = SyncJson.Decode(File.ReadAllText(config, SyncJson.Utf8));
        AiData.Object(AiData.Array(disk["profiles"])[0])["model"] = "manual-model-2026";
        File.WriteAllText(config, SyncJson.Encode(disk), SyncJson.Utf8);
        store = new AiStore(data);
        Check(store.Resolve("main").Model == "manual-model-2026" && store.Resolve("main").Key == FirstKey, "new store honors manually edited model and restores the saved key");
        var emptyModel = Profile("keep", null); emptyModel["base_url"] = "https://different.invalid/api"; emptyModel["model"] = "";
        store.SaveConfig(Config(emptyModel));
        Check(store.Resolve("main").Model == "", "empty model may be saved and resolved for model discovery");

        byte[] validConfig = File.ReadAllBytes(config);
        File.WriteAllText(config, "{broken", SyncJson.Utf8);
        Fault("storage_error", delegate { store.ReadConfig(); }, "corrupt config does not silently reset to empty");
        Fault("storage_error", delegate { store.SaveConfig(Config(Profile("clear", null))); }, "save cannot silently overwrite a corrupt prior config");
        Check(File.ReadAllText(config, SyncJson.Utf8) == "{broken", "corrupt config remains available for recovery");
        File.WriteAllBytes(config, validConfig);
        reference = Reference(config); keyPath = KeyPath(ai, reference); oldBlob = File.ReadAllBytes(keyPath);
        File.WriteAllBytes(keyPath, new byte[] { 1, 2, 3 });
        Fault("storage_error", delegate { store.Resolve("main"); }, "corrupt DPAPI key reports storage_error");
        File.Delete(keyPath);
        Fault("storage_error", delegate { store.Resolve("main"); }, "missing referenced key reports storage_error");
        File.WriteAllBytes(keyPath, oldBlob);
        disk = SyncJson.Decode(File.ReadAllText(config, SyncJson.Utf8));
        AiData.Object(AiData.Array(disk["profiles"])[0])["secret_ref"] = "../../outside";
        File.WriteAllText(config, SyncJson.Encode(disk), SyncJson.Utf8);
        Fault("storage_error", delegate { store.ReadConfig(); }, "persisted key reference cannot escape the AI directory");
        File.WriteAllBytes(config, validConfig);

        string blocked = Path.Combine(data, "blocked-ai-directory");
        Directory.CreateDirectory(blocked); File.WriteAllText(Path.Combine(blocked, "ai"), "synthetic-blocker", SyncJson.Utf8);
        var blockedStore = new AiStore(blocked);
        Fault("storage_error", delegate { blockedStore.ReadConfig(); }, "a file blocking the AI directory is not an empty config");

        string directoryCase = Path.Combine(data, "directory-config");
        Directory.CreateDirectory(Path.Combine(directoryCase, "ai", "ai-config.json"));
        var directoryStore = new AiStore(directoryCase);
        Fault("storage_error", delegate { directoryStore.ReadConfig(); }, "a directory replacing the config is not an empty config");

        var document = HistoryDocument();
        object historySaved = store.SaveHistory(SyncJson.Map("document", document));
        Check(Conversations(historySaved).Length == 1 && File.Exists(history), "history saves a versioned conversation document");
        byte[] historyBlob = File.ReadAllBytes(history);
        string decrypted = SyncJson.Utf8.GetString(ProtectedData.Unprotect(historyBlob, null, DataProtectionScope.CurrentUser));
        Check(decrypted.Contains("synthetic-history-text") && !Contains(historyBlob, SyncJson.Utf8.GetBytes("synthetic-history-text")), "history is protected by CurrentUser DPAPI");
        store = new AiStore(data);
        Check(SyncJson.Encode(store.LoadHistory()) == SyncJson.Encode(historySaved), "history and pure draft restore after store reconstruction");
        var restoredMessage = AiData.Object(AiData.Array(AiData.Object(Conversations(store.LoadHistory())[0])["messages"])[0]);
        Check((string)restoredMessage["content"] == "synthetic-history-text\nsecond line\r\t\0", "history preserves newlines and control characters");
        using (var locked = new FileStream(history, FileMode.Open, FileAccess.Read, FileShare.Read))
            Fault("storage_error", delegate { store.SaveHistory(SyncJson.Map("document", HistoryDocument())); }, "failed history replacement reports storage_error");
        Check(Equal(historyBlob, File.ReadAllBytes(history)), "failed history replacement preserves the old encrypted history");

        foreach (string field in new string[] { "api_key", "Authorization", "credentials", "permissions", "photo", "image_url" })
        {
            var sensitive = HistoryDocument(); var conversation = AiData.Object(AiData.Array(sensitive["conversations"])[0]);
            AiData.Object(AiData.Array(conversation["messages"])[0])[field] = "must-not-save";
            Fault("invalid_configuration", delegate { store.SaveHistory(SyncJson.Map("document", sensitive)); }, "history rejects sensitive or extra message fields");
            sensitive = HistoryDocument(); conversation = AiData.Object(AiData.Array(sensitive["conversations"])[0]);
            var item = DraftItem(conversation);
            item["custom_values"] = SyncJson.Map(field, "must-not-save");
            Fault("invalid_configuration", delegate { store.SaveHistory(SyncJson.Map("document", sensitive)); }, "draft custom values reject credential/permission/image fields");
        }
        var nested = HistoryDocument(); DraftItem(AiData.Object(AiData.Array(nested["conversations"])[0]))["custom_values"] = SyncJson.Map("ordinary", SyncJson.Map("api_key", "must-not-save"));
        Fault("invalid_configuration", delegate { store.SaveHistory(SyncJson.Map("document", nested)); }, "draft custom values reject nested objects");
        var image = HistoryDocument(); DraftItem(AiData.Object(AiData.Array(image["conversations"])[0]))["photo_hash"] = "must-not-save";
        Fault("invalid_configuration", delegate { store.SaveHistory(SyncJson.Map("document", image)); }, "draft item rejects image fields");
        var excess = HistoryDocument(); var excessConversations = new object[101];
        for (int i = 0; i < excessConversations.Length; i++) excessConversations[i] = AiData.Array(excess["conversations"])[0];
        excess["conversations"] = excessConversations;
        Fault("invalid_configuration", delegate { store.SaveHistory(SyncJson.Map("document", excess)); }, "history caps conversations at one hundred");
        var oversized = HistoryDocument();
        AiData.Object(AiData.Array(AiData.Object(AiData.Array(oversized["conversations"])[0])["messages"])[0])["content"] = new string('\u4e2d', 2 * 1024 * 1024);
        Fault("invalid_configuration", delegate { store.SaveHistory(SyncJson.Map("document", oversized)); }, "history enforces the five MiB UTF-8 limit");
        Check(Equal(historyBlob, File.ReadAllBytes(history)), "rejected histories preserve existing ciphertext");
        File.WriteAllBytes(history, new byte[] { 9, 8, 7 });
        Fault("storage_error", delegate { store.LoadHistory(); }, "corrupt history reports storage_error without resetting");
        Check(Equal(File.ReadAllBytes(history), new byte[] { 9, 8, 7 }), "corrupt history remains available for recovery");
        File.WriteAllBytes(history, historyBlob);
        byte[] configBeforeClear = File.ReadAllBytes(config), keyBeforeClear = File.ReadAllBytes(keyPath);
        Check(Conversations(store.ClearHistory()).Length == 0 && !File.Exists(history) && Conversations(store.LoadHistory()).Length == 0, "clear removes only the local history");
        Check(Equal(configBeforeClear, File.ReadAllBytes(config)) && Equal(keyBeforeClear, File.ReadAllBytes(keyPath)), "clearing history preserves config and key bytes");
        Check(File.ReadAllText(household, SyncJson.Utf8) == "synthetic-household-sentinel" && File.ReadAllText(recovery, SyncJson.Utf8) == "synthetic-sync-recovery-sentinel", "all AI operations preserve neighboring household and sync recovery files");
        Check(Directory.GetFiles(ai, "*.new-*").Length == 0, "transactions leave no atomic-write temporary files");
        VersionTwo(tempDataRoot);
        Console.WriteLine("PASS AiStoreProbe " + count + " checks");
        return count;
    }

    private static void VerifyInitialConnections(string root)
    {
        Func<Stream> initialKeys = () => new MemoryStream(SyncJson.Utf8.GetBytes(SyncJson.Encode(
            SyncJson.Map("hx_api_key", FirstKey, "cherry_api_key", SecondKey))));
        var path = Path.Combine(root, "private-new");
        var fresh = new AiStore(path, initialKeys);
        var config = AiData.Object(fresh.ReadConfig());
        Check(Profiles(config).Length == 2 && Equals(config["active_profile_id"], "builtin_cherry"), "fresh test install starts on Cherry with two connections");
        Check(fresh.Resolve("builtin_cherry").Key == SecondKey && fresh.Resolve("builtin_cherry").Model == "deepseek-v4.1-flash", "Cherry resolves its own initial key and DeepSeek model");
        Check(fresh.Resolve("builtin_hx").Key == FirstKey && fresh.Resolve("builtin_hx").Model == "gpt-6.1-sol" &&
            Equals(AiData.Object(AiData.Object(Profiles(config)[1])["reasoning"])["effort"], "low"), "HX resolves its key and the lowest supported GPT-6.1 Sol effort");
        PublicOnly(config);
        var cherry = ProfileResult(config);
        cherry.Remove("has_key"); cherry["key_action"] = "replace"; cherry["api_key"] = FirstKey;
        fresh.SaveConfig(SyncJson.Map("version", 3, "active_profile_id", "builtin_cherry", "profiles", new object[] { cherry }));
        var reopened = new AiStore(path, initialKeys);
        Check(Profiles(reopened.ReadConfig()).Length == 1 && reopened.Resolve("builtin_cherry").Key == FirstKey,
            "reopening preserves the replacement and does not restore a deleted default");

        var upgraded = new AiStore(Path.Combine(root, "private-upgrade"), initialKeys);
        var existingHx = Profile("replace", SecondKey);
        existingHx["base_url"] = "https://ai.maok.shop/v1"; existingHx["protocol"] = "chat_completions";
        upgraded.SaveConfig(Config(existingHx));
        var afterUpgrade = AiData.Object(upgraded.ReadConfig());
        Check(Profiles(afterUpgrade).Length == 2 && Equals(afterUpgrade["active_profile_id"], "main") &&
            upgraded.Resolve("main").Key == SecondKey && upgraded.Resolve("main").Model == "gpt-5.5",
            "test upgrade adds missing Cherry and keeps the configured HX choice");
    }

    private static void VersionTwo(string root)
    {
        string data = Path.Combine(root, "ai-v180-" + Guid.NewGuid().ToString("N"));
        string config = Path.Combine(data, "ai", "ai-config.json"); var store = new AiStore(data);
        store.SaveConfig(Config(Profile("replace", FirstKey)));
        string reference = Reference(config), keyPath = KeyPath(Path.Combine(data, "ai"), reference);
        byte[] keyBytes = File.ReadAllBytes(keyPath);
        var legacy = SyncJson.Decode(File.ReadAllText(config, SyncJson.Utf8)); legacy["version"] = 1;
        var legacyProfile = AiData.Object(AiData.Array(legacy["profiles"])[0]);
        foreach (string key in new string[] { "reasoning", "capability_provider", "model_catalog", "models_fetched_at" }) legacyProfile.Remove(key);
        File.WriteAllText(config, SyncJson.Encode(legacy), SyncJson.Utf8); byte[] oldBytes = File.ReadAllBytes(config);
        var migrated = AiData.Object(store.ReadConfig()); var profile = ProfileResult(migrated);
        Check((int)migrated["version"] == 2 && (string)AiData.Object(profile["reasoning"])["mode"] == "default" &&
            AiData.Array(profile["model_catalog"]).Length == 0 && Equal(oldBytes, File.ReadAllBytes(config)), "v1 read migrates in memory without touching model, key or original config");
        profile.Remove("has_key"); profile["key_action"] = "keep"; profile["capability_provider"] = "openai"; profile["reasoning"] = SyncJson.Map("mode", "off");
        var write = SyncJson.Map("version", 2, "active_profile_id", "main", "profiles", new object[] { profile }); store.SaveConfig(write);
        Check(store.Resolve("main").Key == FirstKey && Equal(keyBytes, File.ReadAllBytes(keyPath)) && Reference(config) == reference,
            "v2 save reuses original DPAPI blob and selected model");
        store.SaveConfig(Config(Profile("keep", null)));
        profile = ProfileResult(store.ReadConfig());
        Check((string)AiData.Object(profile["reasoning"])["mode"] == "off" && (string)profile["capability_provider"] == "openai",
            "legacy v1 writer preserves matching v2 reasoning and compatibility template");
        var endpoint = store.Resolve("main");
        var models = SyncJson.Map("data", new object[] { SyncJson.Map("id", "one", "name", "合成模型"), SyncJson.Map("id", "two"), SyncJson.Map("id", "one") });
        store.CacheModels(endpoint, models); profile = ProfileResult(store.ReadConfig());
        Check(AiData.Array(profile["model_catalog"]).Length == 2 && profile["models_fetched_at"] is string && store.Resolve("main").Model == "gpt-5.5" && Reference(config) == reference,
            "model discovery persists deduplicated catalog and timestamp without replacing model or key");
        store.SaveConfig(Config(Profile("keep", null)));
        Check(AiData.Array(ProfileResult(store.ReadConfig())["model_catalog"]).Length == 2, "legacy save preserves the model catalog");
        byte[] before = File.ReadAllBytes(config);
        Fault("invalid_response", delegate { store.CacheModels(store.Resolve("main"), SyncJson.Map("data", new object[] { SyncJson.Map("id", " invalid") })); }, "malformed discovery cannot overwrite cached models");
        Check(Equal(before, File.ReadAllBytes(config)), "invalid model response leaves old config bytes intact");
        endpoint = store.Resolve("main");
        using (var locked = new FileStream(config, FileMode.Open, FileAccess.Read, FileShare.Read))
            Fault("storage_error", delegate { store.CacheModels(endpoint, models); }, "failed catalog write reports storage error");
        Check(Equal(before, File.ReadAllBytes(config)) && Equal(keyBytes, File.ReadAllBytes(keyPath)), "failed catalog write preserves config and DPAPI bytes");
        var renamed = Profile("keep", null); renamed["name"] = "Renamed synthetic connection"; store.SaveConfig(Config(renamed));
        Fault("cancelled", delegate { store.CacheModels(endpoint, models); }, "stale model discovery cannot write after the profile changed");
        var changed = Profile("keep", null); changed["model"] = "unknown-model"; store.SaveConfig(Config(changed));
        Check((string)AiData.Object(ProfileResult(store.ReadConfig())["reasoning"])["mode"] == "default", "legacy model change resets unsupported reasoning");
        var invalid = ProfileResult(store.ReadConfig()); invalid.Remove("has_key"); invalid["key_action"] = "keep";
        invalid["reasoning"] = SyncJson.Map("mode", "effort", "effort", "high");
        Fault("invalid_configuration", delegate { store.SaveConfig(SyncJson.Map("version", 2, "active_profile_id", "main", "profiles", new object[] { invalid })); }, "unknown exact model cannot opt into guessed reasoning");
        invalid["reasoning"] = SyncJson.Map("mode", "default"); invalid["models_fetched_at"] = "2026-02-30T00:00:00Z";
        Fault("invalid_configuration", delegate { store.SaveConfig(SyncJson.Map("version", 2, "active_profile_id", "main", "profiles", new object[] { invalid })); }, "invalid catalog timestamp is rejected");
        foreach (string stamp in new string[] { "2026-11-06T12:13:14Z", "2026-11-06T12:13:14.000Z" }) {
            invalid["models_fetched_at"] = stamp;
            store.SaveConfig(SyncJson.Map("version", 2, "active_profile_id", "main", "profiles", new object[] { invalid }));
            Check((string)ProfileResult(store.ReadConfig())["models_fetched_at"] == "2026-11-06T12:13:14.000Z", "valid seconds and milliseconds timestamps use the same canonical UTC output");
        }
        foreach (string stamp in new string[] { "2026-11-06T12:13:14", "2026-11-06T12:13:14+08:00", "2026-11-06T12:13:14.1Z" }) {
            invalid["models_fetched_at"] = stamp;
            Fault("invalid_configuration", delegate { store.SaveConfig(SyncJson.Map("version", 2, "active_profile_id", "main", "profiles", new object[] { invalid })); }, "noncanonical timestamp zones and precision cannot change the config");
        }
        var newAddress = Profile("clear", null); newAddress["base_url"] = "https://second.invalid/api";
        store.SaveConfig(Config(newAddress)); profile = ProfileResult(store.ReadConfig());
        Check(AiData.Array(profile["model_catalog"]).Length == 0 && profile["models_fetched_at"] == null && !(bool)profile["has_key"], "service address change clears old model catalog and key explicitly");
    }

    private static Dictionary<string, object> Profile(string action, string key)
    {
        var profile = SyncJson.Map("id", "main", "name", "Synthetic connection", "provider", "custom", "protocol", "responses", "base_url", "https://example.invalid/v1", "model", "gpt-5.5", "compatibility_mode", false, "key_action", action);
        if (key != null) profile["api_key"] = key;
        return profile;
    }
    private static Dictionary<string, object> Config(Dictionary<string, object> profile)
    { return SyncJson.Map("version", 1, "active_profile_id", "main", "profiles", new object[] { profile }); }
    private static object[] Profiles(object value) { return AiData.Array(AiData.Object(value)["profiles"]); }
    private static Dictionary<string, object> ProfileResult(object value) { return AiData.Object(Profiles(value)[0]); }
    private static object[] Conversations(object value) { return AiData.Array(AiData.Object(value)["conversations"]); }
    private static string Reference(string path) { return (string)AiData.Object(AiData.Array(SyncJson.Decode(File.ReadAllText(path, SyncJson.Utf8))["profiles"])[0])["secret_ref"]; }
    private static string KeyPath(string ai, string reference) { return Path.Combine(ai, "key-" + reference + ".bin"); }
    private static string ProtectedSecret(string path)
    { return SyncJson.Utf8.GetString(ProtectedData.Unprotect(File.ReadAllBytes(path), null, DataProtectionScope.CurrentUser)); }
    private static void PublicOnly(object value)
    {
        string json = SyncJson.Encode(value);
        Check(!json.Contains("secret_ref") && !json.Contains("key_action") && !json.Contains("api_key") && !json.Contains(FirstKey) && !json.Contains(SecondKey), "public config never exposes secret fields or key values");
    }
    private static Dictionary<string, object> HistoryDocument()
    {
        var document = SyncJson.Map("format", "household-import", "version", 1,
            "metadata", new object[] { SyncJson.Map("kind", "category", "value", "食品", "fields", new object[] { "expiry", "note" }, "custom_fields", new object[] { SyncJson.Map("key", "origin", "label", "产地", "type", "text") }) },
            "items", new object[] { SyncJson.Map("name", "合成橘子", "quantity", 5, "note", "一行\n另一行", "tags", new object[] { "合成" }, "custom_values", SyncJson.Map("origin", "合成产地")) },
            "reminders", new object[0], "lists", new object[0]);
        var draft = SyncJson.Map("version", 1, "action", "add_items", "reply", "", "document", document);
        var message = SyncJson.Map("id", "message-1", "role", "user", "content", "synthetic-history-text\nsecond line\r\t\0", "created_at", "2026-11-05T00:00:00Z", "action_id", "action-1", "generation", "generation-1");
        return SyncJson.Map("version", 1, "conversations", new object[] { SyncJson.Map("id", "conversation-1", "mode", "daily", "messages", new object[] { message }, "title", "合成历史", "updated_at", "2026-11-05T00:00:00Z", "draft", draft) });
    }
    private static Dictionary<string, object> DraftItem(Dictionary<string, object> conversation)
    { return AiData.Object(AiData.Array(AiData.Object(AiData.Object(conversation["draft"])["document"])["items"])[0]); }
    private static bool Equal(byte[] first, byte[] second)
    {
        if (first.Length != second.Length) return false;
        for (int i = 0; i < first.Length; i++) if (first[i] != second[i]) return false;
        return true;
    }
    private static bool Contains(byte[] bytes, byte[] pattern)
    {
        for (int i = 0; i <= bytes.Length - pattern.Length; i++)
        { int n = 0; while (n < pattern.Length && bytes[i + n] == pattern[n]) n++; if (n == pattern.Length) return true; }
        return false;
    }
    private static void Fault(string code, Action action, string message)
    {
        try { action(); }
        catch (AiFault error) { Check(error.Code == code, message); return; }
        throw new InvalidOperationException("FAILED " + message + ": expected " + code);
    }
    private static void Check(bool success, string message)
    {
        if (!success) throw new InvalidOperationException("FAILED " + message);
        count++; Console.WriteLine("PASS " + message);
    }
}
