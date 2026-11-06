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
            config(profile(),profile()),config(profile()).put("active_profile_id","missing"),config(profile()).put("version",2),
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
        override fun write(path:File,bytes:ByteArray){if(path.name==failWrite)throw IOException();delegate.write(path,bytes)}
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
