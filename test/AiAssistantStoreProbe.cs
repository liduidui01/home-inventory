using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Threading.Tasks;
using HomeInventory.Desktop;

// History and sparse model selection use only an owned Windows temporary directory.
internal static class AiAssistantStoreProbe
{
    private static int count;
    internal static int Run(string root)
    { count = 0; Selection(root); History(root); State(root); return count; }
    private static void Check(bool value, string label)
    { if (!value) throw new Exception("FAILED ASSISTANT " + label); count++; Console.WriteLine("PASS ASSISTANT " + label); }
    private static void Fault(string code, Action action, string label)
    { try { action(); } catch (AiFault error) { Check(error.Code == code, label); return; } throw new Exception("Expected " + code + ": " + label); }
    private static Dictionary<string, object> Profile(string id, bool key = true)
    { return SyncJson.Map("id", id, "name", "Synthetic " + id, "provider", "custom", "protocol", "responses", "base_url", "https://synthetic.invalid/" + id,
        "model", "legacy-model", "compatibility_mode", false, "key_action", key ? "replace" : "clear", "api_key", key ? "synthetic-key-" + id : null); }
    private static object[] Profiles(object config) { return AiData.Array(AiData.Object(config)["profiles"]); }
    private static Dictionary<string, object> Find(object config, string id)
    { foreach (object value in Profiles(config)) { var p = AiData.Object(value); if (Object.Equals(p["id"], id)) return p; } throw new Exception("Missing fixture profile"); }
    private static Dictionary<string, object> Select(string id, string model = "gpt-6-luna", string mode = "off")
    { return SyncJson.Map("profile_id", id, "model", model, "reasoning", SyncJson.Map("mode", mode)); }
    private static bool Equal(byte[] a, byte[] b) { return Convert.ToBase64String(a) == Convert.ToBase64String(b); }
    private static void State(string root)
    {
        string data = Path.Combine(root, "assistant-state-" + Guid.NewGuid().ToString("N")); var store = new AiStore(data);
        var journal = SyncJson.Map("version", 4, "conversations", new object[0]);
        Check((int)AiData.Object(store.SaveHistory(SyncJson.Map("document", journal)))["version"] == 4, "history v4 saves");
        Check((int)AiData.Object(store.LoadHistory())["version"] == 4, "history v4 reloads");
        Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", SyncJson.Map("version", 3, "conversations", new object[0]))), "v4 cannot downgrade");
        var state = SyncJson.Map("version", 1, "enabled", true, "summary", "PRIVATE_HOUSEHOLD_SUMMARY", "profile_override", "PRIVATE_PROFILE_REVISION", "profile_updated_at", "2026-11-15T00:00:00Z");
        store.AssistantState(SyncJson.Map("document", state));
        Check(SyncJson.Encode(store.AssistantState(null)) == SyncJson.Encode(state), "assistant state roundtrips independently");
        Check(!new System.Text.UTF8Encoding(false, false).GetString(File.ReadAllBytes(Path.Combine(data, "ai", "assistant.bin"))).Contains("PRIVATE_HOUSEHOLD_SUMMARY"), "assistant state is protected by DPAPI");
        Check(!new System.Text.UTF8Encoding(false, false).GetString(File.ReadAllBytes(Path.Combine(data, "ai", "assistant.bin"))).Contains("PRIVATE_PROFILE_REVISION"), "manual profile is protected by DPAPI");
        Check((int)AiData.Object(store.LoadHistory())["version"] == 4, "assistant state preserves history");
    }
    private static void Selection(string root)
    {
        string data = Path.Combine(root, "assistant-selection-" + Guid.NewGuid().ToString("N")); var store = new AiStore(data);
        var one = Profile("main"); one["capability_provider"] = "openai";
        var other = Profile("other"); var missingKey = Profile("no_key", false); missingKey.Remove("api_key");
        store.SaveConfig(SyncJson.Map("version", 2, "active_profile_id", "main", "profiles", new object[] { one, other, missingKey }));
        store.CacheModels(store.Resolve("main"), SyncJson.Map("data", new object[] { SyncJson.Map("id", "catalog-model", "name", "合成列表") }));
        string configPath = Path.Combine(data, "ai", "ai-config.json");
        var stored = SyncJson.Decode(File.ReadAllText(configPath, SyncJson.Utf8));
        string reference = (string)Find(stored, "main")["secret_ref"], keyPath = Path.Combine(data, "ai", "key-" + reference + ".bin");
        byte[] keyBytes = File.ReadAllBytes(keyPath); string otherBefore = SyncJson.Encode(Find(stored, "other"));
        var body = Select("main"); string inputBefore = SyncJson.Encode(body);
        using (var locked = new FileStream(keyPath, FileMode.Open, FileAccess.Read, FileShare.None)) {
            var selected = AiData.Object(store.SelectConfig(body));
            Check((string)selected["active_profile_id"] == "main" && (string)Find(selected, "main")["model"] == "gpt-6-luna", "model selection succeeds while key blob is unreadable");
        }
        stored = SyncJson.Decode(File.ReadAllText(configPath, SyncJson.Utf8));
        Check((string)Find(stored, "main")["secret_ref"] == reference && Equal(keyBytes, File.ReadAllBytes(keyPath)), "selection neither decrypts nor rewrites the DPAPI key blob");
        Check(SyncJson.Encode(body) == inputBefore && SyncJson.Encode(Find(stored, "other")) == otherBefore && AiData.Array(Find(stored, "main")["model_catalog"]).Length == 1,
            "selection preserves caller input, other profiles and model cache");
        var latest = AiData.Object(store.ReadConfig());
        foreach (object value in Profiles(latest)) { var p = AiData.Object(value); p.Remove("has_key"); p["key_action"] = "keep"; if (Object.Equals(p["id"], "other")) p["name"] = "Latest independent edit"; }
        store.SaveConfig(latest);
        store.CacheModels(store.Resolve("other"), SyncJson.Map("data", new object[] { SyncJson.Map("id", "recent-model") }));
        var selectedLatest = new AiStore(data).SelectConfig(Select("main", "gpt-5.5"));
        Check((string)Find(selectedLatest, "other")["name"] == "Latest independent edit" && AiData.Array(Find(selectedLatest, "other")["model_catalog"]).Length == 1,
            "sparse selection reloads and preserves latest independent edits and cache");
        var noKey = AiData.Object(store.SelectConfig(Select("no_key", "unknown-model", "default")));
        Check(!(bool)Find(noKey, "no_key")["has_key"] && (string)noKey["active_profile_id"] == "no_key", "saved connection without a key may be selected");
        Fault("unauthorized", () => store.Resolve("no_key"), "sending after keyless selection still requires a credential");
        byte[] baseline = File.ReadAllBytes(configPath);
        foreach (var invalid in new Dictionary<string, object>[] { Select("missing"), Select(" main "), Select("main", ""), Select("main", " gpt-6-luna"), Select("main", "unknown-model", "off"), Select("main", "gpt-6-astra", "off"), Select("main", "gpt-6-luna", "on") })
            Fault("invalid_configuration", () => store.SelectConfig(invalid), "invalid model selection cannot change configuration");
        foreach (string field in new string[] { "api_key", "provider", "base_url", "model_catalog", "secret_ref", "permissions" }) {
            var invalid = Select("main"); invalid[field] = "not-allowed";
            Fault("invalid_configuration", () => store.SelectConfig(invalid), "selection rejects unrelated or privileged fields");
        }
        Check(Equal(baseline, File.ReadAllBytes(configPath)), "all rejected selections preserve complete config bytes");
        using (var locked = new FileStream(configPath, FileMode.Open, FileAccess.Read, FileShare.Read))
            Fault("storage_error", () => store.SelectConfig(Select("main")), "failed atomic model selection reports storage_error");
        Check(Equal(baseline, File.ReadAllBytes(configPath)) && Equal(keyBytes, File.ReadAllBytes(keyPath)), "failed selection retains old config and key bytes");
        Task.WaitAll(Task.Run(() => store.SelectConfig(Select("main", "gpt-6-luna"))), Task.Run(() => new AiStore(data).SelectConfig(Select("other", "second-selection", "default"))));
        var concurrent = store.ReadConfig();
        Check((string)Find(concurrent, "main")["model"] == "gpt-6-luna" && (string)Find(concurrent, "other")["model"] == "second-selection" &&
            (string)Find(concurrent, "other")["name"] == "Latest independent edit", "concurrent sparse selections preserve both profile changes");
    }
    private static Dictionary<string, object> Legacy()
    {
        var pending = SyncJson.Map("id", "local-message", "role", "user", "content", "旧的未明登记\n不应重放", "action_id", "pending-original", "generation", "old-generation");
        var daily = SyncJson.Map("id", "daily-old", "mode", "daily", "title", "旧登记", "updated_at", "2026-11-06T00:00:00Z", "messages", new object[] { pending }, "draft", SyncJson.Map("version", 1, "action", "ask", "reply", "请补充数量", "document", null));
        var setup = SyncJson.Map("id", "setup-old", "mode", "setup", "messages", new object[] { SyncJson.Map("id", "local-message", "role", "assistant", "content", "旧的房间草稿", "generation", "old-generation") },
            "draft", SyncJson.Map("version", 1, "action", "setup_draft", "reply", "", "document", SyncJson.Map("format", "household-import", "version", 1, "metadata", new object[] { SyncJson.Map("kind", "location", "value", "合成房间 / 两层架") }, "items", new object[0])));
        return SyncJson.Map("version", 1, "conversations", new object[] { daily, setup });
    }
    private static Dictionary<string, object> Message(Dictionary<string, object> document)
    { return AiData.Object(AiData.Array(AiData.Object(AiData.Array(document["conversations"])[0])["messages"])[0]); }
    private static Dictionary<string, object> WithExecution(object reasoning)
    { var document = Legacy(); document["version"] = 2; Message(document)["execution"] = SyncJson.Map("profile_id", "removed-connection", "model", "retired-model", "reasoning", reasoning); return document; }
    private static void History(string root)
    {
        string data = Path.Combine(root, "assistant-history-" + Guid.NewGuid().ToString("N")); string dir = Path.Combine(data, "ai"); Directory.CreateDirectory(dir);
        var store = new AiStore(data); string path = Path.Combine(dir, "history.bin");
        var config = Profile("unchanged"); store.SaveConfig(SyncJson.Map("version", 1, "active_profile_id", "unchanged", "profiles", new object[] { config }));
        string configPath = Path.Combine(dir, "ai-config.json"); byte[] configBefore = File.ReadAllBytes(configPath);
        string household = Path.Combine(data, "household.db"); File.WriteAllText(household, "synthetic-authority-sentinel");
        var legacy = Legacy(); byte[] cipher = ProtectedData.Protect(SyncJson.Utf8.GetBytes(SyncJson.Encode(legacy)), null, DataProtectionScope.CurrentUser); File.WriteAllBytes(path, cipher);
        var loaded = AiData.Object(store.LoadHistory()); var expected = AiData.Object(AiData.Clone(legacy)); expected["version"] = 2;
        Check((int)loaded["version"] == 2 && SyncJson.Encode(loaded) == SyncJson.Encode(expected) && Equal(cipher, File.ReadAllBytes(path)), "legacy daily/setup drafts, pending action and generation migrate in memory without rewriting ciphertext");
        Check(!Message(loaded).ContainsKey("execution"), "legacy history does not invent model execution metadata");
        var saved = AiData.Object(store.SaveHistory(SyncJson.Map("document", legacy)));
        byte[] migrated = File.ReadAllBytes(path); var plain = SyncJson.Decode(SyncJson.Utf8.GetString(ProtectedData.Unprotect(migrated, null, DataProtectionScope.CurrentUser)));
        Check((int)plain["version"] == 2 && SyncJson.Encode(saved) == SyncJson.Encode(loaded) && !Equal(cipher, migrated), "successful save atomically migrates encrypted history to v2");
        foreach (string choice in new string[] { "default", "off", "on", "low", "medium", "high", "xhigh", "max" }) {
            var reasoning = choice == "default" || choice == "off" || choice == "on" ? SyncJson.Map("mode", choice) : SyncJson.Map("mode", "effort", "effort", choice);
            var document = WithExecution(reasoning); store.SaveHistory(SyncJson.Map("document", document));
            Check(SyncJson.Encode(store.LoadHistory()) == SyncJson.Encode(document), "execution metadata preserves historical model and reasoning " + choice + " without requiring a live profile");
        }
        var operation = SyncJson.Map("version", 2, "generation", new string('a', 32), "operation", "update_items", "updates", new object[] { SyncJson.Map("id", 7, "changes", SyncJson.Map("quantity", 3)) });
        var operationIntent = SyncJson.Map("version", 2, "action", "update_items", "reply", "", "payload", SyncJson.Map("target", SyncJson.Map("name", "合成充电线", "location", "书房 / 抽屉"), "changes", SyncJson.Map("quantity", 3)));
        var operationHistory = Legacy(); operationHistory["version"] = 2;
        var operationConversation = AiData.Object(AiData.Array(operationHistory["conversations"])[0]);
        operationConversation["messages"] = new object[] {
            SyncJson.Map("id", "operationdraft_local", "role", "assistant", "content", SyncJson.Encode(SyncJson.Map("version", 1, "intent", operationIntent, "plan", operation)), "generation", new string('a', 32)),
            SyncJson.Map("id", "result_operation", "role", "assistant", "content", SyncJson.Encode(operation), "action_id", "mutation-original", "generation", new string('a', 32))
        };
        store.SaveHistory(SyncJson.Map("document", operationHistory));
        Check(SyncJson.Encode(store.LoadHistory()) == SyncJson.Encode(operationHistory), "v2 mutation draft and pending original request survive the unchanged encrypted text history format");
        Check(File.ReadAllText(household) == "synthetic-authority-sentinel", "persisting a mutation plan does not execute it or change household SQLite data");
        byte[] before = File.ReadAllBytes(path);
        var invalidLegacy = Legacy(); Message(invalidLegacy)["execution"] = SyncJson.Map("profile_id", "removed", "model", "retired", "reasoning", SyncJson.Map("mode", "off"));
        Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", invalidLegacy)), "v1 message cannot smuggle v2 execution");
        var spaced = WithExecution(SyncJson.Map("mode", "default")); AiData.Object(Message(spaced)["execution"])["profile_id"] = " removed-connection ";
        Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", spaced)), "execution profile id must match its raw strict ID without trimming");
        foreach (int version in new int[] { 1, 2 }) {
            var duplicate = Legacy(); duplicate["version"] = version; var conversations = AiData.Array(duplicate["conversations"]); AiData.Object(conversations[1])["id"] = AiData.Object(conversations[0])["id"];
            Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", duplicate)), "duplicate conversation IDs are rejected");
            duplicate = Legacy(); duplicate["version"] = version; AiData.Object(AiData.Array(duplicate["conversations"])[0])["messages"] = new object[] { Message(duplicate), Message(duplicate) };
            Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", duplicate)), "duplicate message IDs within a conversation are rejected");
        }
        foreach (string field in new string[] { "api_key", "base_url", "permissions", "member_id", "command" }) {
            var document = WithExecution(SyncJson.Map("mode", "default")); AiData.Object(Message(document)["execution"])[field] = "never-authority";
            Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", document)), "execution rejects secrets, authority and command fields");
        }
        foreach (object reasoning in new object[] { null, SyncJson.Map("mode", "effort", "effort", "none"), SyncJson.Map("mode", "effort", "effort", "ultra"), SyncJson.Map("mode", "off", "effort", "low") }) {
            var document = WithExecution(reasoning);
            Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", document)), "invalid historical reasoning shape or enum is rejected");
        }
        var unknown = Legacy(); unknown["version"] = 5; Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", unknown)), "unknown history version cannot replace the file");
        Check(Equal(before, File.ReadAllBytes(path)), "all invalid history inputs preserve existing ciphertext");
        using (var locked = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            Fault("storage_error", () => store.SaveHistory(SyncJson.Map("document", Legacy())), "failed encrypted history replacement reports storage_error");
        Check(Equal(before, File.ReadAllBytes(path)), "failed history migration preserves original bytes");
        File.WriteAllBytes(path, new byte[] { 1, 2, 3 }); Fault("storage_error", () => store.LoadHistory(), "corrupt encrypted v2 history never resets to empty");
        Fault("storage_error", () => store.SaveHistory(SyncJson.Map("document", Legacy())), "save cannot implicitly replace corrupt encrypted history");
        Check(Equal(File.ReadAllBytes(path), new byte[] { 1, 2, 3 }), "corrupt history remains available for recovery");
        byte[] invalidCipher = ProtectedData.Protect(SyncJson.Utf8.GetBytes(SyncJson.Encode(unknown)), null, DataProtectionScope.CurrentUser); File.WriteAllBytes(path, invalidCipher);
        Fault("storage_error", () => store.SaveHistory(SyncJson.Map("document", Legacy())), "valid DPAPI with an unsupported old document also blocks replacement");
        Check(Equal(invalidCipher, File.ReadAllBytes(path)), "invalid prior document keeps its original ciphertext until explicit clear"); File.WriteAllBytes(path, before);
        Check(Equal(configBefore, File.ReadAllBytes(configPath)) && File.ReadAllText(household) == "synthetic-authority-sentinel", "execution history never selects a model, changes credentials or grants household authority");
        Check((int)AiData.Object(store.ClearHistory())["version"] == 2 && !File.Exists(path), "explicit clear returns empty v2 and removes only history");
        OrganizerHistory(store, path, configPath, configBefore, household);
    }
    private static Dictionary<string, object> Organizer()
    {
        var document = SyncJson.Map("format", "household-import", "version", 1,
            "items", new object[] { SyncJson.Map("key", "synthetic-cable", "name", "合成充电线", "quantity", 2) },
            "reminders", new object[] { SyncJson.Map("name", "检查合成滤芯", "due_date", "2027-01-01", "reminder_days", 3, "reminder_time", "10:30", "period_unit", "month", "period_interval", 2, "note", "合成备注") },
            "lists", new object[] { SyncJson.Map("name", "合成出门清单", "kind", "outing", "scene", "travel", "entries", new object[] { SyncJson.Map("title", "合成充电线", "quantity", 1, "checked", false, "item_key", "synthetic-cable") }),
                SyncJson.Map("name", "合成穿搭", "kind", "outfit", "scene", null, "entries", new object[] { SyncJson.Map("title", "合成外套", "slot", "outerwear") }) });
        return SyncJson.Map("version", 3, "conversations", new object[] { SyncJson.Map("id", "organizer", "mode", "organize", "messages", new object[] { SyncJson.Map("id", "progress-message", "role", "assistant", "content", "已整理，等待预览确认。") },
            "draft", SyncJson.Map("version", 1, "action", "organize_draft", "reply", "", "document", document, "excluded", new object[] { SyncJson.Map("name", "无数量物品", "reason", "没有可靠数量") })) });
    }
    private static Dictionary<string, object> OrganizerDraft(Dictionary<string, object> history)
    { return AiData.Object(AiData.Object(AiData.Array(history["conversations"])[0])["draft"]); }
    private static Dictionary<string, object> OrganizerDocument(Dictionary<string, object> history)
    { return AiData.Object(OrganizerDraft(history)["document"]); }
    private static void OrganizerHistory(AiStore store, string path, string configPath, byte[] configBefore, string household)
    {
        var input = Organizer(); string original = SyncJson.Encode(input);
        var saved = AiData.Object(store.SaveHistory(SyncJson.Map("document", input)));
        Check((int)saved["version"] == 3 && AiData.Array(OrganizerDocument(saved)["metadata"]).Length == 0, "v3 organizer normalizes missing optional sections without mutating caller");
        Check(SyncJson.Encode(input) == original && SyncJson.Encode(store.LoadHistory()) == SyncJson.Encode(saved), "full organizer draft and exclusion reasons round trip encrypted v3");
        var optionalErrors = Organizer();
        var optionalReminder = AiData.Object(AiData.Array(OrganizerDocument(optionalErrors)["reminders"])[0]); optionalReminder["reminder_days"] = "tomorrow"; optionalReminder["note"] = 5;
        var optionalList = AiData.Object(AiData.Array(OrganizerDocument(optionalErrors)["lists"])[0]); optionalList["kind"] = 4;
        AiData.Object(AiData.Array(optionalList["entries"])[0])["checked"] = "not-a-checkbox";
        var preservedOptional = AiData.Object(store.SaveHistory(SyncJson.Map("document", optionalErrors)));
        Check(SyncJson.Encode(OrganizerDocument(preservedOptional)).Contains("tomorrow") && SyncJson.Encode(OrganizerDocument(preservedOptional)).Contains("not-a-checkbox"), "organizer optional primitive errors survive for visible importer preview warnings");
        var unresolved = Organizer(); var unresolvedList = AiData.Object(AiData.Array(OrganizerDocument(unresolved)["lists"])[0]);
        AiData.Object(AiData.Array(unresolvedList["entries"])[0])["item_key"] = "missing";
        Check(SyncJson.Encode(store.SaveHistory(SyncJson.Map("document", unresolved))).Contains("missing"), "local item-key references remain data for household preview validation");
        store.SaveHistory(SyncJson.Map("document", saved));
        byte[] before = File.ReadAllBytes(path);
        foreach (int version in new int[] { 1, 2 }) {
            var legacy = Legacy(); legacy["version"] = version;
            Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", legacy)), "old writer cannot overwrite stored v3 history");
        }
        var invalid = Organizer(); invalid["version"] = 2;
        Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", invalid)), "organize mode requires v3 source");
        foreach (string section in new string[] { "reminders", "lists" }) {
            foreach (string denied in new string[] { "id", "api_key", "permissions", "photo" }) {
                invalid = Organizer(); AiData.Object(AiData.Array(OrganizerDocument(invalid)[section])[0])[denied] = "forbidden";
                var rejected = invalid; Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", rejected)), "organizer sections reject database IDs and privileged fields");
            }
        }
        invalid = Organizer(); var list = AiData.Object(AiData.Array(OrganizerDocument(invalid)["lists"])[0]);
        var entry = AiData.Object(AiData.Array(list["entries"])[0]); entry["item_id"] = 7;
        Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", invalid)), "list entry rejects database reference IDs");
        invalid = Organizer(); list = AiData.Object(AiData.Array(OrganizerDocument(invalid)["lists"])[0]);
        AiData.Object(AiData.Array(list["entries"])[0])["checked"] = SyncJson.Map("api_key", "forbidden");
        Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", invalid)), "optional preview values cannot hide nested credentials or objects");
        invalid = Organizer(); AiData.Object(AiData.Array(OrganizerDraft(invalid)["excluded"])[0])["reason"] = " ";
        Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", invalid)), "excluded records require an explanation");
        invalid = Organizer(); AiData.Object(AiData.Array(invalid["conversations"])[0])["progress"] = "not-a-conversation-field";
        Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", invalid)), "progress remains message content without conversation fields");
        invalid = Organizer(); list = AiData.Object(AiData.Array(OrganizerDocument(invalid)["lists"])[0]);
        var entries = new object[20000]; for (int i = 0; i < entries.Length; i++) entries[i] = SyncJson.Map("title", "合成条目"); list["entries"] = entries;
        Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", invalid)), "organizer twenty thousand record limit includes list entries");
        Check(Equal(before, File.ReadAllBytes(path)), "all rejected organizer writes preserve existing encrypted bytes");
        var daily = Organizer(); AiData.Object(AiData.Array(daily["conversations"])[0])["mode"] = "daily"; OrganizerDraft(daily)["action"] = "add_items"; OrganizerDraft(daily).Remove("excluded");
        Fault("invalid_configuration", () => store.SaveHistory(SyncJson.Map("document", daily)), "v3 daily drafts retain metadata and items only");
        var keepV3 = Legacy(); keepV3["version"] = 3;
        Check((int)AiData.Object(store.SaveHistory(SyncJson.Map("document", keepV3)))["version"] == 3, "v3 source remains v3 when organizer conversation is removed");
        Check(Equal(configBefore, File.ReadAllBytes(configPath)) && File.ReadAllText(household) == "synthetic-authority-sentinel", "organizer history never modifies config, credentials or household data");
        store.ClearHistory();
    }

}
