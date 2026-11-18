package app.homeinventory

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.io.IOException
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.crypto.Cipher
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/** No real AI keys or app files. Keystore itself is covered on-device separately. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
class HouseholdAiStoreTest {
    private lateinit var root:File
    private lateinit var directory:File
    private lateinit var store:AiStore
    private lateinit var cipher:TestCipher
    private lateinit var files:ControlledFiles
    private val configFile get()=File(directory,"ai-config.json")
    private val historyFile get()=File(directory,"history.bin")
    private val keyOne="synthetic-ai-store-key-one"
    private val keyTwo="synthetic-ai-store-key-two"
    private fun obj(vararg pairs:Pair<String,Any?>)=AiData.json(*pairs)
    private fun profile(action:String="replace",key:String?=keyOne)=obj("id" to "main","name" to "合成连接","provider" to "custom","protocol" to "responses","base_url" to "https://example.invalid/v1","model" to "gpt-5.5","compatibility_mode" to false,"key_action" to action).apply{if(key!=null)put("api_key",key)}
    private fun config(vararg profiles:JSONObject)=obj("version" to 1,"active_profile_id" to if(profiles.isEmpty())null else profiles.first().getString("id"),"profiles" to JSONArray(profiles.toList()))
    private fun savedProfile()=store.readConfig().getJSONArray("profiles").getJSONObject(0)
    private fun reference()=JSONObject(configFile.readText()).getJSONArray("profiles").getJSONObject(0).getString("secret_ref")
    private fun keyFile()=File(directory,"key-${reference()}.bin")
    private fun fault(code:String,block:()->Any?) {
        try{block();fail("Expected $code")}catch(e:AiFault){assertEquals(code,e.code);assertEquals(code,e.message);assertNull(e.cause)}
    }
    @Before fun create(){
        val context=ApplicationProvider.getApplicationContext<Context>()
        root=File(context.noBackupFilesDir,"ai-store-test-${UUID.randomUUID()}").apply{mkdirs()};directory=File(root,"ai")
        File(root,"household.db").writeText("synthetic-household-sentinel");File(root,"sync-recovery.json").writeText("synthetic-recovery-sentinel")
        cipher=TestCipher();files=ControlledFiles();store=AiStore(directory,cipher,files)
    }
    @After fun remove(){
        assertEquals("synthetic-household-sentinel",File(root,"household.db").readText());assertEquals("synthetic-recovery-sentinel",File(root,"sync-recovery.json").readText())
        root.deleteRecursively()
    }
    @Test fun constructionAndEmptyReadsNeitherWriteNorDecrypt(){
        assertFalse(directory.exists());assertEquals(0,store.readConfig().getJSONArray("profiles").length());assertEquals(0,store.loadHistory().getJSONArray("conversations").length())
        assertFalse(directory.exists());assertEquals(0,cipher.encryptions);assertEquals(0,cipher.decryptions)
    }
    @Test fun configurationReturnsOnlyPublicDataAndWritesEncryptedBlob(){
        val saved=store.saveConfig(config(profile()));assertTrue(saved.getJSONArray("profiles").getJSONObject(0).getBoolean("has_key"))
        assertFalse(saved.toString().contains("api_key"));assertFalse(saved.toString().contains("secret_ref"));assertFalse(saved.toString().contains(keyOne));assertFalse(configFile.readText().contains(keyOne))
        assertFalse(keyFile().readBytes().toString(Charsets.UTF_8).contains(keyOne));assertEquals(keyOne,store.resolve("main").key)
        assertEquals("https://example.invalid/v1",store.resolve("main").baseUrl);assertEquals("gpt-5.5",store.resolve("main").model)
    }
    private fun testInstall()=AiStore(directory,cipher,files){
        obj("hx_api_key" to keyOne,"cherry_api_key" to keyTwo).toString().byteInputStream()
    }
    @Test fun testInstallStartsOnCherryAndKeepsLaterEdits(){
        val seeded=testInstall()
        val initial=seeded.readConfig()
        assertEquals("builtin_cherry",initial.getString("active_profile_id"))
        assertEquals(2,initial.getJSONArray("profiles").length())
        assertEquals("deepseek-v4.1-flash",seeded.resolve("builtin_cherry").model)
        assertEquals(keyTwo,seeded.resolve("builtin_cherry").key)
        assertEquals("gpt-6.1-sol",seeded.resolve("builtin_hx").model)
        assertEquals(keyOne,seeded.resolve("builtin_hx").key)
        assertEquals("low",initial.getJSONArray("profiles").getJSONObject(1).getJSONObject("reasoning").getString("effort"))
        assertFalse(initial.toString().contains(keyOne));assertFalse(configFile.readText().contains(keyTwo))
        val cherry=initial.getJSONArray("profiles").getJSONObject(0).apply{
            remove("has_key");put("key_action","replace");put("api_key",keyOne)
        }
        seeded.saveConfig(obj("version" to 3,"active_profile_id" to "builtin_cherry","profiles" to JSONArray(listOf(cherry))))
        val reopened=testInstall()
        assertEquals(1,reopened.readConfig().getJSONArray("profiles").length())
        assertEquals(keyOne,reopened.resolve("builtin_cherry").key)
    }
    @Test fun testUpgradeAddsMissingDefaultsAndKeepsTheExistingSelection(){
        store.saveConfig(config(profile(key=keyTwo).put("base_url","https://ai.maok.shop/v1").put("protocol","chat_completions")))
        val upgraded=testInstall()
        val settings=upgraded.readConfig()
        assertEquals("main",settings.getString("active_profile_id"))
        assertEquals(2,settings.getJSONArray("profiles").length())
        assertEquals(keyTwo,upgraded.resolve("main").key)
        assertEquals("gpt-5.5",upgraded.resolve("main").model)
        assertEquals(keyTwo,upgraded.resolve("builtin_cherry").key)
    }
    @Test fun publicReadsDoNotDecryptTheSavedKey(){
        store.saveConfig(config(profile()));cipher.failDecrypt=true
        assertTrue(savedProfile().getBoolean("has_key"));fault("storage_error"){store.resolve("main")}
    }
    @Test fun keepReplaceClearAndRemoveManageImmutableReferences(){
        store.saveConfig(config(profile()));val first=keyFile();val ref=reference()
        store.saveConfig(config(profile("keep",null)));assertEquals(ref,reference());assertEquals(1,directory.listFiles()!!.count{it.name.startsWith("key-")})
        store.saveConfig(config(profile("replace",keyOne)));assertNotEquals(ref,reference());assertFalse(first.exists());val second=keyFile()
        store.saveConfig(config(profile("replace",keyTwo)));assertFalse(second.exists());assertEquals(keyTwo,store.resolve("main").key);val third=keyFile()
        store.saveConfig(config(profile("clear",null)));assertFalse(savedProfile().getBoolean("has_key"));assertFalse(third.exists());fault("unauthorized"){store.resolve("main")}
        store.saveConfig(config(profile()));val fourth=keyFile();store.saveConfig(config());assertFalse(fourth.exists());assertEquals(0,store.readConfig().getJSONArray("profiles").length())
    }
    @Test fun sharedKeyReferencesAreNotRemovedUntilLastUse(){
        store.saveConfig(config(profile(),profile().put("id","other")));val disk=JSONObject(configFile.readText());val entries=disk.getJSONArray("profiles")
        val shared=entries.getJSONObject(0).getString("secret_ref");val obsolete=File(directory,"key-${entries.getJSONObject(1).getString("secret_ref")}.bin")
        entries.getJSONObject(1).put("secret_ref",shared);configFile.writeText(disk.toString());obsolete.delete()
        store.saveConfig(config(profile("keep",null).put("id","other")));assertTrue(File(directory,"key-$shared.bin").exists());assertEquals(keyOne,store.resolve("other").key)
        store.saveConfig(config());assertFalse(File(directory,"key-$shared.bin").exists())
    }
    @Test fun validationFailuresLeavePriorConfigurationAndKeyUsable(){
        store.saveConfig(config(profile()));val before=configFile.readBytes();val blob=keyFile().readBytes()
        for(invalid in listOf(
            config(profile("keep",keyOne)),config(profile("clear",keyOne)),config(profile("replace",null)),config(profile("replace","Bearer secret")),
            config(profile().put("model"," gpt-5.5 ")),config(profile().put("base_url","http://example.invalid")),config(profile().put("has_key",true)),
            config(profile(),profile()),config(profile()).put("active_profile_id","missing"),config(profile()).put("version",3),
            config(profile("keep",null).put("base_url","https://changed.invalid/v1"))
        ))fault("invalid_configuration"){store.saveConfig(invalid)}
        assertArrayEquals(before,configFile.readBytes());assertArrayEquals(blob,keyFile().readBytes());assertEquals(keyOne,store.resolve("main").key)
    }
    @Test fun failedConfigurationCommitKeepsOldKeyAndCleansNewBlob(){
        store.saveConfig(config(profile()));val before=configFile.readBytes();val oldFile=keyFile();val blob=oldFile.readBytes()
        files.failWrite="ai-config.json";fault("storage_error"){store.saveConfig(config(profile("replace",keyTwo)))}
        assertArrayEquals(before,configFile.readBytes());assertArrayEquals(blob,oldFile.readBytes());assertEquals(keyOne,store.resolve("main").key)
        assertEquals(1,directory.listFiles()!!.count{it.name.startsWith("key-")})
    }
    @Test fun failedEncryptionOrExclusiveCreationLeavesCommittedState(){
        store.saveConfig(config(profile()));val before=configFile.readBytes()
        cipher.failEncrypt=true;fault("storage_error"){store.saveConfig(config(profile("replace",keyTwo)))};cipher.failEncrypt=false
        files.failCreate=true;fault("storage_error"){store.saveConfig(config(profile("replace",keyTwo)))}
        assertArrayEquals(before,configFile.readBytes());assertEquals(keyOne,store.resolve("main").key)
    }
    @Test fun failedOldBlobCleanupDoesNotMisreportCommittedSave(){
        store.saveConfig(config(profile()));val old=keyFile();files.failDelete=old.name
        store.saveConfig(config(profile("replace",keyTwo)));assertTrue(old.exists());assertNotEquals(old,keyFile());assertEquals(keyTwo,store.resolve("main").key)
    }
    @Test fun explicitlyClearingKeyAllowsChangedAddress(){
        store.saveConfig(config(profile()));store.saveConfig(config(profile("clear",null).put("base_url","https://different.invalid/api/")))
        assertEquals("https://different.invalid/api",savedProfile().getString("base_url"));assertFalse(savedProfile().getBoolean("has_key"))
    }
    @Test fun manuallyEditedModelAndReconstructedStoreRetainKey(){
        store.saveConfig(config(profile()));val disk=JSONObject(configFile.readText());disk.getJSONArray("profiles").getJSONObject(0).put("model","manual-model-2026");configFile.writeText(disk.toString())
        store=AiStore(directory,cipher,files);assertEquals("manual-model-2026",store.resolve("main").model);assertEquals(keyOne,store.resolve("main").key)
        store.saveConfig(config(profile("keep",null).put("model","")));assertEquals("",store.resolve("main").model)
    }
    @Test fun brokenConfigCannotBeSilentlyReadOrOverwritten(){
        store.saveConfig(config(profile()));configFile.writeText("{broken")
        fault("storage_error"){store.readConfig()};fault("storage_error"){store.saveConfig(config())};assertEquals("{broken",configFile.readText())
    }
    @Test fun invalidUtf8AndExtraJsonAreRefused(){
        directory.mkdirs();for(content in listOf(byteArrayOf(0xc3.toByte(),0x28),"{}{}".toByteArray(),"{'version':1}".toByteArray())){
            configFile.writeBytes(content);fault("storage_error"){store.readConfig()};assertArrayEquals(content,configFile.readBytes())
        }
    }
    @Test fun missingCorruptedOrSwappedKeyNeverReturnsFallback(){
        store.saveConfig(config(profile()));val file=keyFile();val blob=file.readBytes();val ref=reference()
        file.writeBytes(byteArrayOf(1,2,3));fault("storage_error"){store.resolve("main")};file.delete();fault("storage_error"){store.resolve("main")};file.writeBytes(blob)
        val plain="synthetic-wrong".toByteArray();file.writeBytes(cipher.protect(plain,"key:another-ref"));fault("storage_error"){store.resolve("main")};file.writeBytes(blob)
        assertEquals(keyOne,store.resolve("main").key);assertEquals(ref,reference());fault("invalid_configuration"){store.resolve("missing")}
    }
    @Test fun storedKeyReferencesCannotEscapePrivateDirectory(){
        store.saveConfig(config(profile()));val disk=JSONObject(configFile.readText());disk.getJSONArray("profiles").getJSONObject(0).put("secret_ref","../../outside");configFile.writeText(disk.toString())
        fault("storage_error"){store.readConfig()}
    }
    @Test fun fileBlockingDirectoryAndDirectoryReplacingConfigAreNotEmptyState(){
        directory.writeText("blocker");fault("storage_error"){store.readConfig()};directory.delete();configFile.mkdirs();fault("storage_error"){store.readConfig()}
    }
    @Test fun historyRoundTripsAsCiphertextAndKeepsNewlinesControlsAndDraft(){
        val saved=store.saveHistory(obj("document" to history()));val blob=historyFile.readBytes()
        assertFalse(blob.toString(Charsets.UTF_8).contains("synthetic-history-text"));assertTrue(cipher.unprotect(blob,"history").toString(Charsets.UTF_8).contains("synthetic-history-text"))
        store=AiStore(directory,cipher,files);assertEquals(saved.toString(),store.loadHistory().toString())
        assertEquals("synthetic-history-text\nsecond line\r\t\u0000",store.loadHistory().getJSONArray("conversations").getJSONObject(0).getJSONArray("messages").getJSONObject(0).getString("content"))
        assertEquals(1,store.loadHistory().getJSONArray("conversations").getJSONObject(0).getJSONObject("draft").getJSONObject("document").getJSONArray("items").length())
    }
    @Test fun failedHistoryWriteKeepsPreviousEncryptedBytes(){
        store.saveHistory(obj("document" to history()));val before=historyFile.readBytes();files.failWrite="history.bin"
        fault("storage_error"){store.saveHistory(obj("document" to history()))};assertArrayEquals(before,historyFile.readBytes())
        cipher.failEncrypt=true;files.failWrite=null;fault("storage_error"){store.saveHistory(obj("document" to history()))};assertArrayEquals(before,historyFile.readBytes())
    }
    @Test fun corruptHistoryIsReportedWithoutResetAndCanBeExplicitlyCleared(){
        store.saveHistory(obj("document" to history()));historyFile.writeBytes(byteArrayOf(9,8,7));fault("storage_error"){store.loadHistory()};assertArrayEquals(byteArrayOf(9,8,7),historyFile.readBytes())
        assertEquals(0,store.clearHistory().getJSONArray("conversations").length());assertFalse(historyFile.exists())
    }
    @Test fun historyRejectsCredentialsPermissionsPhotosAndNestedCustomValues(){
        store.saveHistory(obj("document" to history()));val before=historyFile.readBytes()
        for(field in listOf("api_key","Authorization","credentials","permissions","photo","image_url")){
            val document=history();document.getJSONArray("conversations").getJSONObject(0).getJSONArray("messages").getJSONObject(0).put(field,"must-not-save")
            fault("invalid_configuration"){store.saveHistory(obj("document" to document))}
            val draft=history();draftItem(draft).put("custom_values",obj(field to "must-not-save"));fault("invalid_configuration"){store.saveHistory(obj("document" to draft))}
        }
        val nested=history();draftItem(nested).put("custom_values",obj("ordinary" to obj("api_key" to "must-not-save")));fault("invalid_configuration"){store.saveHistory(obj("document" to nested))}
        val photo=history();draftItem(photo).put("photo_hash","must-not-save");fault("invalid_configuration"){store.saveHistory(obj("document" to photo))}
        assertArrayEquals(before,historyFile.readBytes())
    }
    @Test fun historyDoesNotAcceptOtherImportSectionsOrActionModes(){
        for(section in listOf("reminders","lists")){
            val document=history();document.getJSONArray("conversations").getJSONObject(0).getJSONObject("draft").getJSONObject("document").put(section,JSONArray().put(obj("name" to "bad")))
            fault("invalid_configuration"){store.saveHistory(obj("document" to document))}
        }
        val document=history();document.getJSONArray("conversations").getJSONObject(0).getJSONObject("draft").put("action","setup_draft");fault("invalid_configuration"){store.saveHistory(obj("document" to document))}
    }
    @Test fun invalidNumbersAndNamesCannotEnterDraftHistory(){
        for(value in listOf(-1,"2",JSONObject.NULL,true)){
            val document=history();draftItem(document).put("quantity",value);fault("invalid_configuration"){store.saveHistory(obj("document" to document))}
        }
        val document=history();draftItem(document).put("name"," ");fault("invalid_configuration"){store.saveHistory(obj("document" to document))}
    }
    @Test fun historyCapsConversationCountAndUtf8Bytes(){
        val document=history();val sample=document.getJSONArray("conversations").getJSONObject(0);document.put("conversations",JSONArray((0..100).map{sample}));fault("invalid_configuration"){store.saveHistory(obj("document" to document))}
        val huge=history();huge.getJSONArray("conversations").getJSONObject(0).getJSONArray("messages").getJSONObject(0).put("content","中".repeat(2*1024*1024));fault("invalid_configuration"){store.saveHistory(obj("document" to huge))}
        assertFalse(historyFile.exists())
    }
    @Test fun clearHistoryNeverChangesConfigurationOrCredentials(){
        store.saveConfig(config(profile()));store.saveHistory(obj("document" to history()));val config=configFile.readBytes();val key=keyFile().readBytes()
        files.failDelete="history.bin";fault("storage_error"){store.clearHistory()};assertTrue(historyFile.exists());files.failDelete=null
        store.clearHistory();assertEquals(0,store.loadHistory().getJSONArray("conversations").length());assertArrayEquals(config,configFile.readBytes());assertArrayEquals(key,keyFile().readBytes())
        assertTrue(directory.listFiles()!!.none{it.name.contains(".new-")})
    }
    @Test fun urlAndSecretValidationMatchSharedConfigurationRules(){
        assertEquals("https://example.invalid/prefix/v1",AiData.baseUrl(" https://example.invalid/prefix/v1/// "))
        assertEquals("https://api.deepseek.com",AiData.baseUrl("https://api.deepseek.com"))
        for(url in listOf("http://example.invalid","https://user:pass@example.invalid/v1","https://example.invalid/v1?key=synthetic","https://example.invalid/v1#fragment","https://example.invalid/v1/responses","https://example.invalid/chat/completions","https://example.invalid/models","https://example.invalid/a b","https://example.invalid/\\escape"))fault("invalid_configuration"){AiData.baseUrl(url)}
        fault("invalid_configuration"){AiData.secret("Bearer synthetic")};fault("invalid_configuration"){AiData.secret("synthetic\nkey")};assertEquals("synthetic",AiData.secret(" synthetic "))
    }
    @Test fun jsonDecoderIsStrictAndPreservesNumbersAndDateLikeStrings(){
        val decoded=AiData.decode("{\"tiny\":1.25e-30,\"date\":\"/Date(0)/\",\"n\":2,\"nil\":null}")
        assertEquals(1.25e-30,(decoded.get("tiny") as Number).toDouble(),0.0);assertEquals("/Date(0)/",decoded.getString("date"));assertTrue(decoded.isNull("nil"))
        for(text in listOf("{'a':1}","{a:1}","{\"a\":1,}","{\"a\":1,\"a\":2}","{\"a\":NaN}","[]","{}{}","{\"a\":01}","{\"a\":\"bare\nnewline\"}","{\"a\":\"bare\u0000null\"}","{\"a\":\"\\v\"}","{\"a\":${"9".repeat(400)}}","{\"a\":1e9999}"))fault("invalid_configuration"){AiData.decode(text)}
    }
    @Test fun legacyConfigMigratesInMemoryWithoutReplacingItsModelOrKey(){
        store.saveConfig(config(profile()));val disk=JSONObject(configFile.readText());val row=disk.getJSONArray("profiles").getJSONObject(0)
        listOf("reasoning","capability_provider","model_catalog","models_fetched_at").forEach{row.remove(it)};disk.put("version",1);configFile.writeText(disk.toString())
        val before=configFile.readBytes();val ref=reference();val public=store.readConfig()
        assertEquals(2,public.getInt("version"));assertEquals("default",savedProfile().getJSONObject("reasoning").getString("mode"));assertEquals("gpt-5.5",savedProfile().getString("model"))
        assertArrayEquals(before,configFile.readBytes());assertEquals(keyOne,store.resolve("main").key);assertEquals(ref,reference())
    }
    @Test fun incompleteStoredV2ConfigurationIsRefusedRatherThanReset(){
        store.saveConfig(config(profile()));val original=configFile.readText()
        for(field in listOf("reasoning","capability_provider","model_catalog","models_fetched_at")){
            val disk=JSONObject(original);disk.getJSONArray("profiles").getJSONObject(0).remove(field);val broken=disk.toString();configFile.writeText(broken)
            fault("storage_error"){store.readConfig()};fault("storage_error"){store.saveConfig(config())};assertEquals(broken,configFile.readText())
        }
    }
    @Test fun legacyWritesRejectV2FieldsAndExplicitNullReasoningIsInvalid(){
        store.saveConfig(config(profile()));val before=configFile.readBytes()
        val fields=mapOf("reasoning" to obj("mode" to "default"),"capability_provider" to JSONObject.NULL,"model_catalog" to JSONArray(),"models_fetched_at" to JSONObject.NULL)
        for((field,value) in fields)fault("invalid_configuration"){store.saveConfig(config(profile("keep",null).put(field,value)))}
        fault("invalid_configuration"){store.saveConfig(config(profile("keep",null).put("reasoning",JSONObject.NULL)).put("version",2))}
        for(row in listOf(
            profile("keep",null).put("capability_provider","openai "),
            profile("keep",null).put("capability_provider","openai").put("reasoning",obj("mode" to "off ")),
            profile("keep",null).put("capability_provider","openai").put("reasoning",obj("mode" to "effort","effort" to " high "))
        ))fault("invalid_configuration"){store.saveConfig(config(row).put("version",2))}
        assertArrayEquals(before,configFile.readBytes())
        val disk=JSONObject(configFile.readText());disk.getJSONArray("profiles").getJSONObject(0).put("reasoning",JSONObject.NULL);configFile.writeText(disk.toString())
        fault("storage_error"){store.readConfig()};assertEquals(disk.toString(),configFile.readText())
    }
    @Test fun v2ReasoningSurvivesLegacyClientSavesAndModelChangesResetIt(){
        val row=profile().put("capability_provider","openai").put("reasoning",obj("mode" to "off"))
        store.saveConfig(config(row).put("version",2));val ref=reference()
        store.saveConfig(config(profile("keep",null).put("name","旧客户端改名")))
        assertEquals("off",savedProfile().getJSONObject("reasoning").getString("mode"));assertEquals("openai",savedProfile().getString("capability_provider"));assertEquals(ref,reference())
        store.saveConfig(config(profile("keep",null).put("model","unknown-model")))
        assertEquals("default",savedProfile().getJSONObject("reasoning").getString("mode"));assertTrue(savedProfile().isNull("capability_provider"));assertEquals(keyOne,store.resolve("main").key)
    }
    @Test fun modelCachePersistsAcrossRestartWithoutChangingCredentialsOrSelection(){
        store.saveConfig(config(profile()));val endpoint=store.resolve("main");val ref=reference()
        val public=store.cacheModels(endpoint,obj("data" to JSONArray().put(obj("id" to "model-a","name" to "模型A")).put(obj("id" to "model-a")).put(obj("id" to "model-b","private" to "must-not-save"))))
        val cached=public.getJSONArray("profiles").getJSONObject(0);assertEquals(2,cached.getJSONArray("model_catalog").length());assertEquals("model-b",cached.getJSONArray("model_catalog").getJSONObject(1).getString("name"))
        assertTrue(Regex("^\\d{4}-.*\\.\\d{3}Z$").matches(cached.getString("models_fetched_at")));assertFalse(configFile.readText().contains("must-not-save"))
        store=AiStore(directory,cipher,files);assertEquals(2,savedProfile().getJSONArray("model_catalog").length());assertEquals("gpt-5.5",savedProfile().getString("model"));assertEquals(ref,reference());assertEquals(keyOne,store.resolve("main").key)
        store.saveConfig(config(profile("keep",null).put("model","manual-model")));assertEquals(2,savedProfile().getJSONArray("model_catalog").length())
    }
    @Test fun failedMalformedOrStaleModelCacheNeverOverwritesCurrentConfiguration(){
        store.saveConfig(config(profile()));val response=obj("data" to JSONArray().put(obj("id" to "model-a")))
        store.cacheModels(store.resolve("main"),response);val endpoint=store.resolve("main");val before=configFile.readBytes()
        for(bad in listOf(obj(),obj("data" to "wrong"),obj("data" to JSONArray().put(obj("id" to " bad"))),obj("data" to JSONArray().put(obj("id" to "bad\n")))))fault("invalid_response"){store.cacheModels(endpoint,bad)}
        assertArrayEquals(before,configFile.readBytes());files.failWrite="ai-config.json";fault("storage_error"){store.cacheModels(endpoint,response)};assertArrayEquals(before,configFile.readBytes());files.failWrite=null
        store.saveConfig(config(profile("keep",null).put("name","已更改配置")));val changed=configFile.readBytes();fault("cancelled"){store.cacheModels(endpoint,response)};assertArrayEquals(changed,configFile.readBytes())
    }
    @Test fun qwenReasoningAndCacheValidationUseStrictModelAndDateCapabilities(){
        assertEquals("2026-11-06T01:02:03.000Z",AiData.timestamp("2026-11-06T01:02:03Z"))
        val qwen=profile().put("provider","qwen").put("protocol","chat_completions").put("model","qwen-flash").put("reasoning",obj("mode" to "off"))
        store.saveConfig(config(qwen).put("version",2));assertEquals("qwen",store.resolve("main").provider)
        val before=configFile.readBytes()
        for(bad in listOf(
            qwenCopy(qwen).put("reasoning",obj("mode" to "effort","effort" to "low")),qwenCopy(qwen).put("model","qwen-flash-latest"),
            qwenCopy(qwen).put("protocol","responses"),qwenCopy(qwen).put("capability_provider","openai"),
            qwenCopy(qwen).put("models_fetched_at","2026-02-30T01:02:03.000Z"),qwenCopy(qwen).put("models_fetched_at","2026-11-06T01:02:03"),
            qwenCopy(qwen).put("model_catalog",JSONArray().put(obj("id" to "a","name" to "bad\nname")))
        ))fault("invalid_configuration"){store.saveConfig(config(bad).put("version",2))}
        assertArrayEquals(before,configFile.readBytes());assertEquals(keyOne,store.resolve("main").key)
        store.cacheModels(store.resolve("main"),obj("data" to JSONArray().put(obj("id" to "qwen-flash"))))
        val change=qwenCopy(qwen).put("base_url","https://different.invalid/v1").put("key_action","clear").apply{remove("api_key")}
        store.saveConfig(config(change).put("version",2));assertEquals(0,savedProfile().getJSONArray("model_catalog").length());assertTrue(savedProfile().isNull("models_fetched_at"))
    }
    @Test fun legacyHistoryLoadIsReadOnlyAndSuccessfulSaveMigratesAllPendingState(){
        val legacy=history();val daily=legacy.getJSONArray("conversations").getJSONObject(0)
        val setup=JSONObject(daily.toString()).put("id","setup_conversation").put("mode","setup")
        setup.getJSONObject("draft").put("action","setup_draft");legacy.getJSONArray("conversations").put(setup)
        directory.mkdirs();historyFile.writeBytes(cipher.protect(legacy.toString().toByteArray(),"history"));val original=historyFile.readBytes()
        val loaded=store.loadHistory();assertEquals(2,loaded.getInt("version"));assertArrayEquals(original,historyFile.readBytes())
        assertEquals(2,loaded.getJSONArray("conversations").length())
        for(index in 0..1){
            val actual=loaded.getJSONArray("conversations").getJSONObject(index);val previous=legacy.getJSONArray("conversations").getJSONObject(index)
            assertEquals(previous.getString("mode"),actual.getString("mode"));assertEquals(previous.getString("title"),actual.getString("title"))
            val message=actual.getJSONArray("messages").getJSONObject(0)
            assertEquals("action-1",message.getString("action_id"));assertEquals("generation-1",message.getString("generation"));assertFalse(message.has("execution"))
            assertEquals(previous.getJSONObject("draft").getString("action"),actual.getJSONObject("draft").getString("action"))
        }
        val saved=store.saveHistory(obj("document" to loaded));assertEquals(loaded.toString(),saved.toString());assertEquals(saved.toString(),AiStore(directory,cipher,files).loadHistory().toString())
        assertEquals(2,JSONObject(cipher.unprotect(historyFile.readBytes(),"history").toString(Charsets.UTF_8)).getInt("version"))
        assertFalse(historyFile.readBytes().contentEquals(original));assertFalse(configFile.exists())
    }
    @Test fun historyV2KeepsExecutionForRemovedProfilesWithoutCapabilityLookups(){
        val document=history().put("version",2);val messages=document.getJSONArray("conversations").getJSONObject(0).getJSONArray("messages");messages.remove(0)
        val modes=listOf("default","off","on","low","medium","high","xhigh","max")
        for((index,mode) in modes.withIndex()){
            val reasoning=if(mode in setOf("default","off","on"))obj("mode" to mode)else obj("mode" to "effort","effort" to mode)
            messages.put(obj("id" to "execution_$index","role" to if(index%2==0)"user"else "assistant","content" to "合成执行记录","execution" to obj("profile_id" to "removed_profile","model" to "former-service-model","reasoning" to reasoning)))
        }
        val saved=store.saveHistory(obj("document" to document));assertEquals(saved.toString(),AiStore(directory,cipher,files).loadHistory().toString())
        assertEquals(modes.size,saved.getJSONArray("conversations").getJSONObject(0).getJSONArray("messages").length());assertFalse(configFile.exists())
        assertFalse(historyFile.readBytes().toString(Charsets.UTF_8).contains("former-service-model"));assertEquals(0,directory.listFiles()!!.count{it.name.startsWith("key-")})
    }
    @Test fun invalidExecutionsAndV1ExtraFieldsCannotOverwriteHistory(){
        store.saveHistory(obj("document" to history()));val original=historyFile.readBytes()
        val execution=obj("profile_id" to "old_profile","model" to "historical-model","reasoning" to obj("mode" to "default"))
        val bad=listOf<Any>(JSONObject.NULL,obj(),JSONObject(execution.toString()).put("profile_id"," bad"),JSONObject(execution.toString()).put("profile_id","x".repeat(81)),
            JSONObject(execution.toString()).put("model",""),JSONObject(execution.toString()).put("model"," bad"),JSONObject(execution.toString()).put("model","x".repeat(201)),JSONObject(execution.toString()).put("model","bad\u0085"),
            JSONObject(execution.toString()).put("reasoning",JSONObject.NULL),JSONObject(execution.toString()).put("reasoning",obj("mode" to "off","effort" to "low")),JSONObject(execution.toString()).put("reasoning",obj("mode" to "effort")),
            JSONObject(execution.toString()).put("reasoning",obj("mode" to "effort","effort" to "ultra")),JSONObject(execution.toString()).put("reasoning",obj("mode" to " default ")),
            JSONObject(execution.toString()).put("api_key","must-not-save"),JSONObject(execution.toString()).put("base_url","https://example.invalid"),JSONObject(execution.toString()).put("permissions",obj("owner" to true)))
        for(value in bad){val document=history().put("version",2);document.getJSONArray("conversations").getJSONObject(0).getJSONArray("messages").getJSONObject(0).put("execution",value);fault("invalid_configuration"){store.saveHistory(obj("document" to document))}}
        val legacy=history();legacy.getJSONArray("conversations").getJSONObject(0).getJSONArray("messages").getJSONObject(0).put("execution",execution)
        fault("invalid_configuration"){store.saveHistory(obj("document" to legacy))};assertArrayEquals(original,historyFile.readBytes())
    }
    @Test fun duplicateHistoryIdsFailAtomicallyButMessageIdsAreScopedToTheirConversation(){
        store.saveHistory(obj("document" to history()));val original=historyFile.readBytes()
        for(version in listOf(1,2)){
            val duplicateConversation=history().put("version",version);val conversations=duplicateConversation.getJSONArray("conversations");conversations.put(JSONObject(conversations.getJSONObject(0).toString()))
            fault("invalid_configuration"){store.saveHistory(obj("document" to duplicateConversation))}
            val duplicateMessage=history().put("version",version);val messages=duplicateMessage.getJSONArray("conversations").getJSONObject(0).getJSONArray("messages");messages.put(JSONObject(messages.getJSONObject(0).toString()))
            fault("invalid_configuration"){store.saveHistory(obj("document" to duplicateMessage))}
        }
        assertArrayEquals(original,historyFile.readBytes())
        val separate=history().put("version",2);val conversations=separate.getJSONArray("conversations");conversations.put(JSONObject(conversations.getJSONObject(0).toString()).put("id","other_conversation"))
        assertEquals(2,store.saveHistory(obj("document" to separate)).getJSONArray("conversations").length())
    }
    @Test fun historyV4AndEncryptedAssistantStateRoundtrip(){
        val newer=history().put("version",4)
        assertEquals(4,store.saveHistory(obj("document" to newer)).getInt("version"))
        assertEquals(4,store.loadHistory().getInt("version"))
        fault("invalid_configuration"){store.saveHistory(obj("document" to history()))}
        val state=obj("version" to 1,"enabled" to true,"summary" to "PRIVATE_HOUSEHOLD_SUMMARY","profile_override" to "PRIVATE_PROFILE_REVISION","profile_updated_at" to "2026-11-15T00:00:00Z")
        store.assistantState(obj("document" to state))
        assertEquals(state.toString(),store.assistantState().toString())
        assertFalse(File(directory,"assistant.bin").readBytes().toString(Charsets.UTF_8).contains("PRIVATE_HOUSEHOLD_SUMMARY"))
        assertFalse(File(directory,"assistant.bin").readBytes().toString(Charsets.UTF_8).contains("PRIVATE_PROFILE_REVISION"))
        assertEquals(4,store.loadHistory().getInt("version"))
    }
    @Test fun corruptedExistingHistoryRequiresExplicitClearBeforeNewSave(){
        directory.mkdirs();val invalidVersion=history().put("version",5)
        for(bytes in listOf(byteArrayOf(3,4,5),cipher.protect(invalidVersion.toString().toByteArray(),"history"))){
            historyFile.writeBytes(bytes);fault("storage_error"){store.loadHistory()};fault("storage_error"){store.saveHistory(obj("document" to history()))};assertArrayEquals(bytes,historyFile.readBytes())
        }
        assertEquals(2,store.clearHistory().getInt("version"));assertFalse(historyFile.exists());assertEquals(2,store.saveHistory(obj("document" to history())).getInt("version"))
    }
    @Test fun failedLegacyMigrationKeepsTheOriginalAuthenticatedCiphertext(){
        directory.mkdirs();historyFile.writeBytes(cipher.protect(history().toString().toByteArray(),"history"));val original=historyFile.readBytes();val normalized=store.loadHistory()
        files.failWrite="history.bin";fault("storage_error"){store.saveHistory(obj("document" to normalized))};assertArrayEquals(original,historyFile.readBytes())
        files.failWrite=null;cipher.failEncrypt=true;fault("storage_error"){store.saveHistory(obj("document" to normalized))};assertArrayEquals(original,historyFile.readBytes())
        assertEquals(2,store.loadHistory().getInt("version"))
    }
    @Test fun atomicSelectionDoesNotDecryptReplaceKeysOrDiscardModelCache(){
        store.saveConfig(config(profile().put("provider","openai"),profile().put("id","other")))
        store.cacheModels(store.resolve("main"),obj("data" to JSONArray().put(obj("id" to "gpt-6-luna","name" to "合成模型"))))
        val before=store.readConfig();val keys=directory.listFiles()!!.filter{it.name.startsWith("key-")}.associate{it.name to it.readBytes()};val encryptions=cipher.encryptions;val decryptions=cipher.decryptions
        cipher.failEncrypt=true;cipher.failDecrypt=true
        val selected=store.selectConfig(obj("profile_id" to "main","model" to "gpt-6-luna","reasoning" to obj("mode" to "off")))
        assertEquals("main",selected.getString("active_profile_id"));assertEquals("gpt-6-luna",selected.getJSONArray("profiles").getJSONObject(0).getString("model"));assertEquals("off",selected.getJSONArray("profiles").getJSONObject(0).getJSONObject("reasoning").getString("mode"))
        assertEquals(before.getJSONArray("profiles").getJSONObject(1).toString(),selected.getJSONArray("profiles").getJSONObject(1).toString())
        for(field in listOf("model_catalog","models_fetched_at"))assertEquals(before.getJSONArray("profiles").getJSONObject(0).get(field).toString(),selected.getJSONArray("profiles").getJSONObject(0).get(field).toString())
        assertEquals(encryptions,cipher.encryptions);assertEquals(decryptions,cipher.decryptions)
        for((name,bytes) in keys)assertArrayEquals(bytes,File(directory,name).readBytes())
        assertEquals(keys.size,directory.listFiles()!!.count{it.name.startsWith("key-")})
    }
    @Test fun selectingAConnectionWithoutAKeySucceedsButDoesNotCreateCredentials(){
        store.saveConfig(config(profile(),profile("clear",null).put("id","without_key")))
        val before=directory.listFiles()!!.filter{it.name.startsWith("key-")}.map{it.name}.toSet()
        val selected=store.selectConfig(obj("profile_id" to "without_key","model" to "manual-model","reasoning" to obj("mode" to "default")))
        assertEquals("without_key",selected.getString("active_profile_id"));assertFalse(selected.getJSONArray("profiles").getJSONObject(1).getBoolean("has_key"));fault("unauthorized"){store.resolve("without_key")}
        assertEquals(before,directory.listFiles()!!.filter{it.name.startsWith("key-")}.map{it.name}.toSet())
    }
    @Test fun invalidOrFailedSelectionPreservesTheEntireLatestConfiguration(){
        store.saveConfig(config(profile().put("provider","openai")));val original=configFile.readBytes();val key=keyFile().readBytes()
        val valid=obj("profile_id" to "main","model" to "gpt-6-luna","reasoning" to obj("mode" to "off"))
        val invalid=listOf(JSONObject(valid.toString()).put("profile_id","missing"),JSONObject(valid.toString()).put("profile_id"," main"),JSONObject(valid.toString()).put("model",""),JSONObject(valid.toString()).put("model"," gpt-6-luna"),
            JSONObject(valid.toString()).put("reasoning",JSONObject.NULL),JSONObject(valid.toString()).put("reasoning",obj("mode" to "effort","effort" to "ultra")),JSONObject(valid.toString()).put("model","unknown-model"),
            JSONObject(valid.toString()).put("api_key","must-not-save"),JSONObject(valid.toString()).put("base_url","https://changed.invalid"),JSONObject(valid.toString()).put("provider","custom"),JSONObject(valid.toString()).apply{remove("reasoning")})
        for(body in invalid)fault("invalid_configuration"){store.selectConfig(body)}
        files.failWrite="ai-config.json";fault("storage_error"){store.selectConfig(valid)};assertArrayEquals(original,configFile.readBytes());assertArrayEquals(key,keyFile().readBytes())
    }
    @Test fun selectionReadsOtherProfileEditsCommittedWhileItWaitsForTheRepositoryLock(){
        store.saveConfig(config(profile(),profile().put("id","other")));val entered=CountDownLatch(1);val release=CountDownLatch(1);val worker=Executors.newFixedThreadPool(2)
        files.beforeWrite={path->if(path.name=="ai-config.json"){entered.countDown();check(release.await(3,TimeUnit.SECONDS))}}
        try{
            val edit=worker.submit<JSONObject>{store.saveConfig(config(profile("keep",null),profile("keep",null).put("id","other").put("name","并发修改的连接")))}
            assertTrue(entered.await(2,TimeUnit.SECONDS))
            val selected=worker.submit<JSONObject>{AiStore(directory,cipher,files).selectConfig(obj("profile_id" to "main","model" to "new-model","reasoning" to obj("mode" to "default")))}
            release.countDown();edit.get(3,TimeUnit.SECONDS)
            val actual=selected.get(3,TimeUnit.SECONDS);assertEquals("并发修改的连接",actual.getJSONArray("profiles").getJSONObject(1).getString("name"));assertEquals("new-model",actual.getJSONArray("profiles").getJSONObject(0).getString("model"))
        }finally{release.countDown();files.beforeWrite=null;worker.shutdownNow()}
    }
    @Test fun historyV3PreservesOrganizerDraftMessagesExclusionsAndBlocksOlderWrites(){
        val document=organizerHistory();val conversation=document.getJSONArray("conversations").getJSONObject(0)
        val execution=obj("profile_id" to "removed_profile","model" to "historical-organizer","reasoning" to obj("mode" to "effort","effort" to "high"))
        conversation.getJSONArray("messages").getJSONObject(0).put("execution",execution)
        conversation.getJSONObject("draft").put("excluded",JSONArray().put(obj("name" to "待确认事项","reason" to "没有日期")))
        val saved=store.saveHistory(obj("document" to document));assertEquals(3,saved.getInt("version"))
        val original=historyFile.readBytes();val reloaded=AiStore(directory,cipher,files).loadHistory();assertEquals(saved.toString(),reloaded.toString());assertArrayEquals(original,historyFile.readBytes())
        val actual=reloaded.getJSONArray("conversations").getJSONObject(0);assertEquals("organize",actual.getString("mode"));assertEquals(conversation.getString("title"),actual.getString("title"));assertEquals(conversation.getString("updated_at"),actual.getString("updated_at"));assertEquals(conversation.getJSONArray("messages").toString(),actual.getJSONArray("messages").toString())
        assertEquals("organize_draft",actual.getJSONObject("draft").getString("action"));assertEquals("没有日期",actual.getJSONObject("draft").getJSONArray("excluded").getJSONObject(0).getString("reason"))
        for(section in listOf("metadata","items","reminders","lists"))assertEquals(1,actual.getJSONObject("draft").getJSONObject("document").getJSONArray(section).length())
        assertFalse(historyFile.readBytes().toString(Charsets.UTF_8).contains("整理事项"))
        for(version in listOf(1,2)){fault("invalid_configuration"){store.saveHistory(obj("document" to history().put("version",version)))};assertArrayEquals(original,historyFile.readBytes())}
        val ask=organizerHistory();ask.getJSONArray("conversations").getJSONObject(0).put("draft",obj("version" to 1,"action" to "ask","reply" to "请补充日期","document" to null));assertEquals("ask",store.saveHistory(obj("document" to ask)).getJSONArray("conversations").getJSONObject(0).getJSONObject("draft").getString("action"))
    }
    @Test fun historyV3KeepsOldModesStrictAndRejectsUnsafeOrganizerRecordsAtomically(){
        store.saveHistory(obj("document" to organizerHistory()));val original=historyFile.readBytes()
        for(mode in listOf("daily","setup")){
            val document=organizerHistory();val conversation=document.getJSONArray("conversations").getJSONObject(0).put("mode",mode)
            conversation.getJSONObject("draft").put("action",if(mode=="daily")"add_items" else "setup_draft")
            fault("invalid_configuration"){store.saveHistory(obj("document" to document))}
        }
        for(section in listOf("metadata","items","reminders","lists")){
            val document=organizerHistory();document.getJSONArray("conversations").getJSONObject(0).getJSONObject("draft").getJSONObject("document").getJSONArray(section).getJSONObject(0).put("owner",true)
            fault("invalid_configuration"){store.saveHistory(obj("document" to document))}
        }
        for(excluded in listOf<Any>(JSONObject.NULL,obj("name" to "x"),JSONArray().put(obj("name" to "x","reason" to "")),JSONArray().put(obj("name" to "x","reason" to "y","secret" to "synthetic")))){
            val document=organizerHistory();document.getJSONArray("conversations").getJSONObject(0).getJSONObject("draft").put("excluded",excluded);fault("invalid_configuration"){store.saveHistory(obj("document" to document))}
        }
        val ask=organizerHistory();ask.getJSONArray("conversations").getJSONObject(0).put("draft",obj("version" to 1,"action" to "ask","reply" to "补充","document" to null,"excluded" to JSONArray()));fault("invalid_configuration"){store.saveHistory(obj("document" to ask))}
        val legacy=organizerHistory().put("version",2);fault("invalid_configuration"){store.saveHistory(obj("document" to legacy))};assertArrayEquals(original,historyFile.readBytes())
    }
    @Test fun historyV3NormalizesMissingOptionalArraysAndSupportsReadOnlyMigration(){
        val legacy=history();directory.mkdirs();historyFile.writeBytes(cipher.protect(legacy.toString().toByteArray(),"history"));val original=historyFile.readBytes();assertEquals(2,store.loadHistory().getInt("version"));assertArrayEquals(original,historyFile.readBytes())
        val document=organizerHistory();val draft=document.getJSONArray("conversations").getJSONObject(0).getJSONObject("draft");val onlyLists=obj("format" to "household-import","version" to 1,"lists" to JSONArray().put(obj("name" to "空清单")));draft.put("document",onlyLists)
        val saved=store.saveHistory(obj("document" to document));val normalized=saved.getJSONArray("conversations").getJSONObject(0).getJSONObject("draft").getJSONObject("document")
        for(section in listOf("metadata","items","reminders"))assertEquals(0,normalized.getJSONArray(section).length())
        assertEquals(0,normalized.getJSONArray("lists").getJSONObject(0).getJSONArray("entries").length());assertEquals(3,store.loadHistory().getInt("version"))
        assertEquals(2,store.clearHistory().getInt("version"));assertEquals(2,store.saveHistory(obj("document" to history())).getInt("version"))
    }
    private fun organizerHistory():JSONObject {
        val document=history().put("version",3);val conversation=document.getJSONArray("conversations").getJSONObject(0).put("mode","organize")
        val draft=conversation.getJSONObject("draft").put("action","organize_draft");val source=draft.getJSONObject("document")
        source.put("reminders",JSONArray().put(obj("name" to "整理事项","due_date" to "2027-01-01","period_unit" to "year","period_interval" to 1)))
        source.put("lists",JSONArray().put(obj("name" to "整理穿搭","kind" to "outfit","entries" to JSONArray().put(obj("title" to "外套","slot" to "upper","quantity" to 1,"checked" to false)))))
        return document
    }
    private fun qwenCopy(value:JSONObject)=JSONObject(value.toString())
    private fun history():JSONObject {
        val document=obj("format" to "household-import","version" to 1,"metadata" to JSONArray().put(obj("kind" to "category","value" to "食品","fields" to JSONArray(listOf("expiry","note")),"custom_fields" to JSONArray().put(obj("key" to "origin","label" to "产地","type" to "text")))),
            "items" to JSONArray().put(obj("name" to "合成橘子","quantity" to 5,"note" to "一行\n另一行","tags" to JSONArray(listOf("合成")),"custom_values" to obj("origin" to "合成产地"))),"reminders" to JSONArray(),"lists" to JSONArray())
        val draft=obj("version" to 1,"action" to "add_items","reply" to "","document" to document)
        val message=obj("id" to "message-1","role" to "user","content" to "synthetic-history-text\nsecond line\r\t\u0000","created_at" to "2026-11-05T00:00:00Z","action_id" to "action-1","generation" to "generation-1")
        return obj("version" to 1,"conversations" to JSONArray().put(obj("id" to "conversation-1","mode" to "daily","messages" to JSONArray().put(message),"title" to "合成历史","updated_at" to "2026-11-05T00:00:00Z","draft" to draft)))
    }
    private fun draftItem(document:JSONObject)=document.getJSONArray("conversations").getJSONObject(0).getJSONObject("draft").getJSONObject("document").getJSONArray("items").getJSONObject(0)
    private class ControlledFiles:AiFiles {
        private val delegate=AiAtomicFiles()
        var failWrite:String?=null;var failDelete:String?=null;var failCreate=false
        var beforeWrite:((File)->Unit)?=null
        override fun write(path:File,bytes:ByteArray){if(path.name==failWrite)throw IOException();beforeWrite?.invoke(path);delegate.write(path,bytes)}
        override fun create(path:File,bytes:ByteArray){if(failCreate)throw IOException();delegate.create(path,bytes)}
        override fun delete(path:File){if(path.name==failDelete)throw IOException();delegate.delete(path)}
    }
    private class TestCipher:AiCipher {
        private val key:SecretKey=SecretKeySpec(ByteArray(32){(it+1).toByte()},"AES")
        var encryptions=0;var decryptions=0;var failEncrypt=false;var failDecrypt=false
        override fun protect(plain:ByteArray,purpose:String):ByteArray {
            encryptions++;if(failEncrypt)throw IOException()
            val cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.ENCRYPT_MODE,key);cipher.updateAAD(purpose.toByteArray());return byteArrayOf(1)+cipher.iv+cipher.doFinal(plain)
        }
        override fun unprotect(encrypted:ByteArray,purpose:String):ByteArray {
            decryptions++;if(failDecrypt||encrypted.size<29||encrypted[0]!=1.toByte())throw IOException()
            val cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.DECRYPT_MODE,key,GCMParameterSpec(128,encrypted.copyOfRange(1,13)));cipher.updateAAD(purpose.toByteArray());return cipher.doFinal(encrypted.copyOfRange(13,encrypted.size))
        }
    }
}
