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
import org.robolectric.annotation.SQLiteMode
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** Public offline routes, synthetic databases and native SQLite constraints only. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdAiActionsTest {
    private lateinit var context:Context
    private lateinit var store:HouseholdStore
    private lateinit var name:String
    private val names=mutableListOf<String>()
    private fun obj(vararg pairs:Pair<String,Any?>)=HouseholdStore.json(*pairs)
    private fun clone(value:JSONObject)=JSONObject(value.toString())
    private fun canonical(value:Any?)=HouseholdImport.canonical(value)
    private fun call(path:String,method:String="GET",body:JSONObject=obj(),status:Int=200,target:HouseholdStore=store):JSONObject {
        val response=target.request(path,method,body)
        assertEquals(response.toString(),status,response.getInt("status"))
        return JSONObject(response.getString("content"))
    }
    private fun generation(target:HouseholdStore=store)=call("/ai/context",target=target).getString("generation")
    private fun document(vararg names:String,location:String="",metadata:JSONArray=JSONArray()):JSONObject=obj(
        "format" to "household-import","version" to 1,"metadata" to metadata,
        "items" to JSONArray(names.map{obj("name" to it,"quantity" to 2,"unit" to "个","category" to "食品","location" to location)}))
    private fun prepared(id:String,document:JSONObject=document("合成橘子"),mode:String="daily"):JSONObject {
        val body=obj("generation" to generation(),"mode" to mode,"document" to document)
        val preview=call("/ai/actions/preview","POST",body)
        assertTrue(preview.toString(),preview.getBoolean("can_commit"))
        return body.put("request_id",id).put("preview_hash",preview.getString("hash"))
    }
    private fun commit(id:String,document:JSONObject=document("合成橘子"),mode:String="daily")=call("/ai/actions/commit","POST",prepared(id,document,mode))
    private fun action(id:String,gen:String=generation(),status:Int=200)=call("/ai/actions/$id?generation=$gen",status=status)
    private fun undo(id:String,gen:String=generation(),status:Int=200)=call("/ai/actions/$id/undo","POST",obj("generation" to gen),status)
    private fun error(code:String,value:JSONObject){assertEquals(value.toString(),code,value.getString("code"))}
    private fun data()=canonical(store.backup().getJSONObject("data"))
    private fun dump():String {
        val result=JSONObject()
        store.query("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").objects().forEach{row->
            val table=row.getString("name");result.put(table,JSONArray(store.query("SELECT * FROM \"$table\"").objects().sortedBy{canonical(it)}))
        }
        return canonical(result)
    }
    private fun fresh(){
        if(::store.isInitialized)store.close()
        name="ai-actions-test-${HouseholdStore.randomId()}.db";names.add(name);store=HouseholdStore(context,name)
    }
    private fun fails(block:()->Unit){var failed=false;try{block()}catch(_:Exception){failed=true};assertTrue("Expected a transactional failure",failed)}
    @Before fun create(){context=ApplicationProvider.getApplicationContext();fresh()}
    @After fun close(){if(::store.isInitialized)store.close();names.forEach{n->listOf(n,"$n-journal","$n-wal","$n-shm").forEach{File(context.filesDir,it).delete()}}}

    @Test fun actualReceiptUsesPersistedValuesAndGenerationStaysStable(){
        val gen=generation();assertTrue(Regex("^[a-f0-9]{32}$").matches(gen))
        val doc=document("橘子",location="冰箱 / 冷藏");doc.getJSONArray("items").getJSONObject(0).put("quantity",5)
        val before=data();val body=prepared("orange",doc)
        assertEquals(before,data())
        val receipt=call("/ai/actions/commit","POST",body);val item=store.state().getJSONArray("items").getJSONObject(0)
        assertEquals("committed",receipt.getString("status"));assertEquals(gen,receipt.getString("generation"))
        assertEquals(item.getLong("id"),receipt.getJSONArray("item_ids").getLong(0))
        assertEquals("橘子",receipt.getJSONArray("items").getJSONObject(0).getString("name"))
        assertEquals(5.0,item.getDouble("quantity"),0.0);assertEquals(5.0,receipt.getJSONObject("summary").getDouble("total_quantity"),0.0)
        assertNull(item.value("purchased_date"));assertNull(item.value("due_date"));assertTrue(receipt.getBoolean("can_undo"))
        call("/items","POST",obj("name" to "无关人工物品"),201);assertEquals(gen,generation())
        assertEquals(1,store.query("SELECT * FROM item_history WHERE item_id=?",item.getLong("id")).length())
    }

    @Test fun replayAndProcessRecreationDoNotDuplicateOrChangeObjectTypes(){
        val body=prepared("lost_response");val first=call("/ai/actions/commit","POST",body);val before=data()
        assertEquals(canonical(first),canonical(call("/ai/actions/commit","POST",clone(body))))
        assertEquals(before,data());assertTrue(first.getJSONArray("items").getJSONObject(0).get("custom_values") is JSONObject)
        store.close();store=HouseholdStore(context,name)
        val persisted=action("lost_response",body.getString("generation"))
        assertEquals(canonical(first),canonical(persisted));assertTrue(persisted.getJSONArray("items").getJSONObject(0).get("custom_values") is JSONObject)
        assertEquals(1,store.state().getJSONArray("items").length())
        val changed=clone(body);changed.getJSONObject("document").getJSONArray("items").getJSONObject(0).put("quantity",3)
        error("AI_REQUEST_CONFLICT",call("/ai/actions/commit","POST",changed,409));assertEquals(before,data())
    }

    @Test fun identicalPurchasesUseIndependentIdsAndOnlyNewestUndo(){
        val first=commit("first");val firstBody=prepared("first")
        val second=commit("second");val secondId=second.getJSONArray("item_ids").getLong(0)
        assertNotEquals(first.getJSONArray("item_ids").getLong(0),secondId);assertEquals(2,store.state().getJSONArray("items").length())
        assertFalse(call("/ai/actions/commit","POST",firstBody).getBoolean("can_undo"))
        error("AI_NOT_LATEST",undo("first",status=409))
        assertEquals("undone",undo("second").getString("status"));assertEquals(1,store.state().getJSONArray("items").length())
        assertEquals("undone",undo("second").getString("status"));assertFalse(action("first").getBoolean("can_undo"))
        val third=commit("third");assertTrue(third.getBoolean("can_undo"))
        assertEquals("undone",undo("second").getString("status"));assertTrue(action("third").getBoolean("can_undo"))
    }

    @Test fun undoneRequestReplayDoesNotRecreateItemsOrStealThePoint(){
        val old=prepared("old");call("/ai/actions/commit","POST",old);undo("old")
        commit("new");val before=data()
        assertEquals("undone",call("/ai/actions/commit","POST",old).getString("status"));assertEquals(before,data());assertTrue(action("new").getBoolean("can_undo"))
    }

    @Test fun undoKeepsUnrelatedManualWorkAndExistingMetadataConfiguration(){
        val configured=call("/metadata","POST",obj("kind" to "category","value" to "合成分类","fields" to JSONArray(listOf("purchase")),"custom_fields" to JSONArray().put(obj("key" to "size","label" to "尺寸","type" to "text"))),201).getLong("id")
        val doc=document("合成衣物",location="合成位置",metadata=JSONArray().put(obj("kind" to "category","value" to "合成分类","fields" to JSONArray(listOf("expiry")))))
        doc.getJSONArray("items").getJSONObject(0).put("category","合成分类").put("brand","合成品牌").put("state","合成状态").put("tags",JSONArray(listOf("合成标签")))
        val receipt=commit("owned",doc)
        assertEquals(setOf("location","brand","state","tag"),receipt.getJSONArray("metadata").objects().map{it.getString("kind")}.toSet())
        assertEquals(4,receipt.getJSONObject("summary").getInt("metadata"));assertFalse(receipt.getJSONArray("metadata_ids").values().any{(it as Number).toLong()==configured})
        val manual=call("/items","POST",obj("name" to "手工保留","category" to "食品"),201).getLong("id")
        undo("owned");assertEquals(manual,store.state().getJSONArray("items").getJSONObject(0).getLong("id"))
        assertEquals("[\"purchase\"]",store.one("SELECT fields_json FROM metadata WHERE id=?",configured)!!.getString("fields_json"))
    }

    @Test fun setupCanCreateOnlyLocationsAndAlreadyPresentSetupIsNotANewBatch(){
        val metadata=JSONArray(listOf("单间","单间 / 架子","单间 / 架子 / 第1层").map{obj("kind" to "location","value" to it)})
        val doc=document(metadata=metadata);val receipt=commit("setup",doc,"setup")
        assertEquals(0,receipt.getJSONArray("item_ids").length());assertEquals(3,receipt.getJSONArray("metadata_ids").length())
        val repeat=call("/ai/actions/preview","POST",obj("generation" to generation(),"mode" to "setup","document" to doc))
        assertFalse(repeat.getBoolean("can_commit"));assertTrue(action("setup").getBoolean("can_undo"))
        undo("setup");assertEquals(0,store.query("SELECT * FROM metadata WHERE kind='location'").length())
    }

    @Test fun fileContentDeduplicationAndAiRequestDeduplicationAreIndependent(){
        val doc=document("同内容购买")
        val preview=call("/household-import/preview","POST",obj("document" to doc))
        call("/household-import/commit","POST",obj("document" to doc,"hash" to preview.getString("hash")))
        assertTrue(call("/household-import/preview","POST",obj("document" to doc)).getBoolean("duplicate"))
        commit("ai_one",doc);commit("ai_two",doc)
        assertEquals(3,store.state().getJSONArray("items").length());assertEquals(1,store.query("SELECT * FROM import_batches").length())
        val other=document("仅AI的内容");commit("ai_other",other)
        assertFalse(call("/household-import/preview","POST",obj("document" to other)).getBoolean("duplicate"))
    }

    @Test fun invalidBusinessAndPermissionFieldsNeverWrite(){
        val valid=document("合法");val before=data()
        val invalid=listOf(
            document().put("items",JSONArray().put(obj("name" to "无数量"))),document().put("items",JSONArray().put(obj("quantity" to 1))),
            document().put("items",JSONArray().put(obj("name" to "坏数量","quantity" to "5"))),document().put("items",JSONArray().put(obj("name" to "坏数量","quantity" to true))),
            document().put("items",JSONArray().put(obj("name" to "坏数量","quantity" to -1))),document(),
            clone(valid).put("items",JSONObject()),clone(valid).put("metadata",JSONObject()),clone(valid).put("version",2),clone(valid).put("members",JSONArray()),
            clone(valid).put("reminders",JSONArray().put(obj("name" to "不在范围"))),clone(valid).put("lists",JSONArray().put(obj("name" to "不在范围"))),
            document().put("items",JSONArray().put(obj("name" to "x","quantity" to 1,"photo" to JSONObject.NULL))),
            document().put("items",JSONArray().put(obj("name" to "x","quantity" to 1,"member_id" to 1))),
            document().put("items",JSONArray().put(obj("name" to "x","quantity" to 1,"custom_values" to obj("api_key" to "synthetic-only")))),
            document().put("items",JSONArray().put(obj("name" to "x","quantity" to 1,"custom_values" to obj("nested" to obj("owner" to true)))))
        )
        invalid.forEach{call("/ai/actions/preview","POST",obj("generation" to generation(),"mode" to "daily","document" to it),422)}
        for(key in listOf("owner","member_id","api_key"))call("/ai/actions/preview","POST",obj("generation" to generation(),"mode" to "daily","document" to valid,key to true),422)
        assertEquals(before,data())
        val body=prepared("valid",valid)
        for(id in listOf("","space id","../unsafe","x".repeat(81)))call("/ai/actions/commit","POST",clone(body).put("request_id",id),422)
        assertEquals(before,data());error("AI_ACTION_NOT_FOUND",action("absent",status=404))
    }

    @Test fun limitsAndStalePreviewAreCheckedBeforeAppend(){
        val before=data()
        val huge=document("超大");huge.getJSONArray("items").getJSONObject(0).put("note","中".repeat(5*1024*1024/3+1))
        call("/ai/actions/preview","POST",obj("generation" to generation(),"mode" to "daily","document" to huge),422)
        val many=document().put("items",JSONArray(List(20001){obj("name" to "合成","quantity" to 1)}))
        call("/ai/actions/preview","POST",obj("generation" to generation(),"mode" to "daily","document" to many),422)
        assertEquals(before,data())
        val doc=document("预览后变化",metadata=JSONArray().put(obj("kind" to "location","value" to "新位置")))
        val body=prepared("stale",doc);call("/metadata","POST",obj("kind" to "location","value" to "新位置"),201)
        val changed=data();error("AI_PREVIEW_CHANGED",call("/ai/actions/commit","POST",body,409));assertEquals(changed,data())
    }

    @Test fun attributionDoesNotGrantManagementAndRevokedLocalIdentityCannotFallback(){
        store.setMemberIdentity(2,"合成家人");val receipt=commit("member")
        assertEquals(2L,receipt.getJSONArray("items").getJSONObject(0).getLong("updated_by"));assertFalse(store.state().getBoolean("can_manage_members"))
        call("/family/invite","POST",obj("name" to "越权"),403);call("/family/switch","POST",obj("member_id" to 1),403)
        store.exec("UPDATE members SET joined_at=NULL WHERE id=2")
        val before=dump();error("AI_ACCESS_DENIED",call("/ai/context",status=403));assertEquals(before,dump())
    }

    @Test fun receiptsAndSubsetPointNeverEnterHouseholdBackup(){
        commit("private_local_action");val backup=store.backup()
        assertEquals(4,backup.getInt("version"));assertFalse(backup.getJSONObject("data").has("local_state"));assertFalse(backup.toString().contains("private_local_action"))
        assertTrue(store.query("SELECT key FROM local_state WHERE key LIKE 'ai:%'").length()>0)
        val bad=clone(backup);bad.getJSONObject("data").put("local_state",JSONArray().put(obj("key" to "ai:generation","value" to "0".repeat(32))))
        val before=dump();fails{store.restore(bad)};assertEquals(before,dump())
    }

    @Test fun lateFailuresRollbackRowsSequencesReceiptsAndPreviousUndo(){
        val conditions=listOf(
            "INSERT ON items WHEN NEW.name='late_second'",
            "INSERT ON item_history WHEN NEW.item_id IN (SELECT id FROM items WHERE name='late_second')",
            "INSERT ON metadata WHEN NEW.value='late_meta_second'",
            "INSERT ON local_state WHEN NEW.key='ai:receipt:fault'",
            "INSERT ON local_state WHEN NEW.key='ai:undo'",
            "INSERT ON local_state WHEN NEW.key='ai:latest'"
        )
        for(condition in conditions){
            fresh();commit("prior")
            val metadata=JSONArray().put(obj("kind" to "location","value" to "late_meta_first")).put(obj("kind" to "location","value" to "late_meta_second"))
            val body=prepared("fault",document("late_first","late_second",metadata=metadata))
            store.exec("CREATE TRIGGER synthetic_failure BEFORE $condition BEGIN SELECT RAISE(ABORT,'synthetic late failure'); END")
            val before=dump();call("/ai/actions/commit","POST",body,422);assertEquals(condition,before,dump());assertTrue(action("prior").getBoolean("can_undo"))
        }
    }

    @Test fun editsReferencesAndMetadataReuseBlockTheEntireUndo(){
        for(mutation in listOf("edit","consume","archive","photo","list","order","location","tag","metadata")){
            fresh();val doc=document("批次甲","批次乙",location="合成新位置")
            doc.getJSONArray("items").getJSONObject(0).put("tags",JSONArray(listOf("合成新标签")))
            val receipt=commit("conflict",doc);val id=receipt.getJSONArray("item_ids").getLong(0)
            when(mutation){
                "edit"->call("/items/$id","PUT",obj("name" to "人工改名","category" to "食品","quantity" to 2))
                "consume"->call("/items/$id/consume","POST",obj("quantity" to 1))
                "archive"->call("/items/$id/archive","POST")
                "photo"->store.exec("INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)",id,"image/jpeg",byteArrayOf(1,2,3),"a".repeat(64))
                "list"->call("/lists","POST",obj("name" to "人工清单","entries" to JSONArray().put(obj("item_id" to id,"quantity" to 1))),201)
                "order"->store.exec("INSERT INTO import_sources(source_key,item_id,source_file,source_row) VALUES(?,?,?,?)","a".repeat(64),id,"synthetic.xlsx",1)
                "location"->call("/items","POST",obj("name" to "其他人工物品","category" to "食品","location" to "合成新位置"),201)
                "tag"->call("/items","POST",obj("name" to "其他人工物品","category" to "食品","tags" to JSONArray(listOf("合成新标签"))),201)
                else->{val metadata=receipt.getJSONArray("metadata").objects().single{it.getString("kind")=="location"};call("/metadata/${metadata.getLong("id")}","PUT",obj("kind" to "location","value" to "人工位置"))}
            }
            val before=dump();error("AI_UNDO_CONFLICT",undo("conflict",status=409));assertEquals(mutation,before,dump());assertFalse(action("conflict").getBoolean("can_undo"))
        }
    }

    @Test fun failureAtTheEndOfUndoKeepsTheOriginalPointAndAllRows(){
        commit("late_undo",document("撤销甲","撤销乙",location="撤销位置"))
        store.exec("CREATE TRIGGER synthetic_failure BEFORE DELETE ON metadata WHEN OLD.value='撤销位置' BEGIN SELECT RAISE(ABORT,'synthetic last delete failure'); END")
        val before=dump();undo("late_undo",status=422);assertEquals(before,dump())
        store.exec("DROP TRIGGER synthetic_failure");assertEquals("undone",undo("late_undo").getString("status"))
    }

    @Test fun concurrentStoresDeduplicateOneIdAndKeepSeparatePurchases(){
        fun parallel(bodies:List<JSONObject>):List<JSONObject>{
            val peers=bodies.map{HouseholdStore(context,name)};val pool=Executors.newFixedThreadPool(peers.size);val start=CountDownLatch(1)
            return try{
                val tasks=peers.mapIndexed{index,peer->pool.submit<JSONObject>{assertTrue(start.await(5,TimeUnit.SECONDS));call("/ai/actions/commit","POST",clone(bodies[index]),target=peer)}}
                start.countDown();tasks.map{it.get(15,TimeUnit.SECONDS)}
            }finally{pool.shutdownNow();peers.forEach{it.close()}}
        }
        val body=prepared("same");val repeated=parallel(List(4){clone(body)})
        assertEquals(1,repeated.map{it.getJSONArray("item_ids").getLong(0)}.toSet().size);assertEquals(1,store.state().getJSONArray("items").length())
        val bodies=(0..2).map{prepared("purchase_$it",document("相同新购买"))};val independent=parallel(bodies)
        assertEquals(3,independent.map{it.getJSONArray("item_ids").getLong(0)}.toSet().size)
        assertEquals(1,bodies.count{action(it.getString("request_id")).getBoolean("can_undo")})
    }

    @Test fun completeRestoreInvalidatesOldActionsAndFailedRestoreKeepsThem(){
        val original=store.backup();val body=prepared("before_restore");call("/ai/actions/commit","POST",body);val old=body.getString("generation")
        store.restore(original);assertNotEquals(old,generation())
        val before=dump();error("AI_STALE_GENERATION",undo("before_restore",old,409));error("AI_STALE_GENERATION",call("/ai/actions/commit","POST",body,409));assertEquals(before,dump())
        commit("after_restore");val bad=clone(original)
        bad.getJSONObject("data").put("items",JSONArray().put(obj("id" to 999,"name" to "坏关联","quantity" to 1,"updated_by" to 99999)))
        val stable=dump();fails{store.restore(bad)};assertEquals(stable,dump());assertTrue(action("after_restore").getBoolean("can_undo"))
        store.exec("CREATE TRIGGER synthetic_failure BEFORE INSERT ON local_state WHEN NEW.key='ai:generation' BEGIN SELECT RAISE(ABORT,'synthetic generation failure'); END")
        val locked=dump();fails{store.restore(original)};assertEquals(locked,dump())
    }

    @Test fun syncAndRecoveryRotateOnlyAfterSuccessfulReplacement(){
        commit("before_sync");val original=store.backup();val old=generation();val incoming=clone(original)
        incoming.getJSONObject("data").getJSONArray("items").getJSONObject(0).put("name","合成电脑物品")
        val transfer=HouseholdStore.randomId();val expected=store.revision()
        store.exec("CREATE TRIGGER synthetic_failure BEFORE INSERT ON local_state WHEN NEW.key='recovery' BEGIN SELECT RAISE(ABORT,'synthetic recovery failure'); END")
        val before=dump();fails{store.applySnapshot(transfer,expected,incoming,"合成电脑")};assertEquals(before,dump())
        store.exec("DROP TRIGGER synthetic_failure");store.applySnapshot(transfer,expected,incoming,"合成电脑")
        val current=generation();assertNotEquals(old,current);val point=canonical(store.recoveryInfo())
        store.applySnapshot(transfer,expected,incoming,"合成电脑");assertEquals(current,generation());assertEquals(point,canonical(store.recoveryInfo()))
        commit("after_sync");val stable=dump();fails{store.applySnapshot(HouseholdStore.randomId(),"0".repeat(64),incoming,"失败电脑")};assertEquals(stable,dump())
        store.exec("CREATE TRIGGER synthetic_failure BEFORE DELETE ON local_state WHEN OLD.key='recovery' BEGIN SELECT RAISE(ABORT,'synthetic recovery consumption failure'); END")
        val locked=dump();fails{store.undoSnapshot(store.revision())};assertEquals(locked,dump())
        store.exec("DROP TRIGGER synthetic_failure");store.undoSnapshot(store.revision())
        assertNotEquals(current,generation());assertNull(store.recoveryInfo());assertEquals("合成橘子",store.state().getJSONArray("items").getJSONObject(0).getString("name"))
        error("AI_STALE_GENERATION",undo("after_sync",current,409))
    }
}
