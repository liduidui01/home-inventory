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

/** Owned synthetic SQLite databases; no HTTP, model, user data or signing identity. */
abstract class HouseholdMutationTestBase {
    protected lateinit var context:Context
    protected lateinit var store:HouseholdStore
    protected lateinit var databaseName:String
    private val names=mutableListOf<String>()
    protected fun obj(vararg pairs:Pair<String,Any?>)=HouseholdStore.json(*pairs)
    protected fun clone(v:JSONObject)=JSONObject(v.toString())
    protected fun canonical(v:Any?)=HouseholdImport.aiCanonical(v)
    protected fun call(path:String,method:String="GET",body:JSONObject=obj(),status:Int=200,target:HouseholdStore=store):JSONObject {
        val result=target.request(path,method,body)
        assertEquals("$method $path: $result",status,result.getInt("status"))
        return JSONObject(result.getString("content"))
    }
    protected fun generation()=call("/ai/context").getString("generation")
    protected fun error(code:String,value:JSONObject){assertEquals(value.toString(),code,value.getString("code"))}
    protected fun dump():String=canonical(JSONObject().apply{store.query("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").objects().forEach{r->
        val table=r.getString("name");put(table,JSONArray(store.query("SELECT * FROM \"$table\"").objects().sortedBy(::canonical)))
    }})
    protected fun rows()=store.query("SELECT * FROM items ORDER BY id")
    protected fun item(id:Long)=store.one("SELECT * FROM items WHERE id=?",id)!!
    protected fun genBody()=obj("generation" to generation())
    protected fun action(id:String,gen:String=generation(),status:Int=200)=call("/ai/actions/$id?generation=$gen",status=status)
    protected fun undo(id:String,gen:String=generation(),status:Int=200)=call("/ai/actions/$id/undo","POST",obj("generation" to gen),status)
    protected fun plan(ids:List<Long>,changes:JSONObject?=obj("quantity" to 3),gen:String=generation()):JSONObject =
        if(changes==null)obj("version" to 2,"generation" to gen,"operation" to "archive_items","ids" to JSONArray(ids))
        else obj("version" to 2,"generation" to gen,"operation" to "update_items","updates" to JSONArray(ids.map{obj("id" to it,"changes" to clone(changes))}))
    protected fun prepared(id:String,plan:JSONObject):JSONObject {
        val preview=call("/ai/actions/preview","POST",clone(plan));assertTrue(preview.toString(),preview.getBoolean("can_commit"))
        return clone(plan).put("request_id",id).put("preview_hash",preview.getString("hash"))
    }
    protected fun commit(id:String,plan:JSONObject)=call("/ai/actions/commit","POST",prepared(id,plan))
    protected fun seed():List<Long>{
        val document=JSONObject(javaClass.getResourceAsStream("/operations-golden.json")!!.bufferedReader().use{it.readText()}).getJSONObject("document")
        val body=obj("generation" to generation(),"mode" to "daily","document" to document)
        val preview=call("/ai/actions/preview","POST",body)
        return call("/ai/actions/commit","POST",clone(body).put("request_id","seed").put("preview_hash",preview.getString("hash"))).getJSONArray("item_ids").values().map{(it as Number).toLong()}
    }
    protected fun fresh(){
        if(::store.isInitialized)store.close()
        databaseName="ai-mutations-${HouseholdStore.randomId()}.db";names.add(databaseName);store=HouseholdStore(context,databaseName)
    }
    @Before fun createMutationDatabase(){context=ApplicationProvider.getApplicationContext();fresh()}
    @After fun closeMutationDatabases(){if(::store.isInitialized)store.close();names.forEach{name->listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()}}}
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdAiMutationsTest:HouseholdMutationTestBase() {
    @Test fun uninitializedGenerationCannotBeCreatedByPreviewCommitOrCancellation(){
        val p=obj("version" to 2,"generation" to "a".repeat(32),"operation" to "archive_items","ids" to JSONArray(listOf(1)))
        val before=dump()
        error("AI_STALE_GENERATION",call("/ai/actions/preview","POST",clone(p),409))
        error("AI_STALE_GENERATION",call("/ai/actions/commit","POST",clone(p).put("request_id","uninitialized").put("preview_hash","0".repeat(64)),409))
        error("AI_STALE_GENERATION",call("/ai/actions/uninitialized/cancel","POST",clone(p),409))
        assertNull(store.local("ai:generation"));assertEquals(before,dump())
    }

    @Test fun previewIsFullyReadOnlyAndSparseCommitKeepsAllOtherFields(){
        val ids=seed();val before=canonical(item(ids[0]));val input=plan(listOf(ids[0]),obj("quantity" to 3));val allBefore=dump();val writes=store.one("SELECT total_changes() AS n")!!.getLong("n")
        val preview=call("/ai/actions/preview","POST",input)
        assertEquals(allBefore,dump());assertEquals(writes,store.one("SELECT total_changes() AS n")!!.getLong("n"))
        assertEquals(2.0,preview.getJSONObject("records").getJSONArray("items").getJSONObject(0).getJSONObject("before").getDouble("quantity"),0.0)
        assertEquals(3.0,preview.getJSONObject("records").getJSONArray("items").getJSONObject(0).getJSONObject("after").getDouble("quantity"),0.0)
        val receipt=call("/ai/actions/commit","POST",clone(input).put("request_id","sparse").put("preview_hash",preview.getString("hash")))
        assertEquals(2,receipt.getInt("version"));assertEquals("update_items",receipt.getString("operation"));assertEquals(3.0,item(ids[0]).getDouble("quantity"),0.0)
        val old=JSONObject(before);val actual=item(ids[0]);listOf("quantity","updated_at","updated_by").forEach{old.remove(it);actual.remove(it)}
        assertEquals(canonical(old),canonical(actual));assertEquals(4.0,item(ids[1]).getDouble("quantity"),0.0)
        assertTrue(receipt.getBoolean("can_undo"));assertEquals(2,rows().length())
    }

    @Test fun explicitCustomSubkeysAndTagsPreserveUnknownOriginalValues(){
        val id=seed()[0]
        commit("custom",plan(listOf(id),obj("custom_values" to obj("warranty" to "2028-10-01"))))
        var values=JSONObject(item(id).getString("custom_json"));assertEquals("黑色",values.getString("color"));assertEquals("2028-10-01",values.getString("warranty"))
        undo("custom");assertEquals("2027-10-01",JSONObject(item(id).getString("custom_json")).getString("warranty"))
        commit("clear",plan(listOf(id),obj("custom_values" to obj("warranty" to JSONObject.NULL),"tags" to JSONArray(),"min_quantity" to JSONObject.NULL,"due_date" to "")))
        values=JSONObject(item(id).getString("custom_json"));assertEquals("黑色",values.getString("color"));assertTrue(values.isNull("warranty")||values.optString("warranty")=="")
        assertEquals("[]",item(id).getString("tags_json"));assertNull(item(id).value("min_quantity"));assertNull(item(id).value("due_date"))
    }

    @Test fun mixedNoOpAndWholeNoOpDoNotStealTheUndoPoint(){
        val ids=seed();val mixed=plan(ids,obj("quantity" to 2));val preview=call("/ai/actions/preview","POST",mixed)
        assertEquals(1,preview.getJSONObject("summary").getInt("items"));assertEquals(ids[1],preview.getJSONObject("records").getJSONArray("items").getJSONObject(0).getLong("id"))
        val receipt=commit("mixed",mixed);assertEquals(listOf(ids[1]),receipt.getJSONArray("item_ids").values().map{(it as Number).toLong()})
        val noOp=plan(ids,obj("quantity" to 2));val stable=dump();assertFalse(call("/ai/actions/preview","POST",noOp).getBoolean("can_commit"));assertEquals(stable,dump())
        call("/ai/actions/commit","POST",clone(noOp).put("request_id","no_op").put("preview_hash","0".repeat(64)),409)
        assertEquals(stable,dump());assertTrue(action("mixed").getBoolean("can_undo"))
    }

    @Test fun metadataIsPreviewedAndUndoLeavesExistingCategoryConfiguration(){
        val id=seed()[0];val category=canonical(store.one("SELECT * FROM metadata WHERE kind='category' AND value='电子产品'")!!)
        val p=plan(listOf(id),obj("location" to "合成新位置","state" to "合成新状态","brand" to "合成新品牌","tags" to JSONArray(listOf("合成新标签"))))
        val before=dump();val preview=call("/ai/actions/preview","POST",p);assertEquals(before,dump());assertEquals(4,preview.getJSONObject("summary").getInt("metadata"))
        val receipt=commit("metadata",p);assertEquals(4,receipt.getJSONArray("metadata_ids").length())
        undo("metadata");assertEquals(0,store.query("SELECT id FROM metadata WHERE value IN ('合成新位置','合成新状态','合成新品牌','合成新标签')").length())
        assertEquals(category,canonical(store.one("SELECT * FROM metadata WHERE kind='category' AND value='电子产品'")!!))
    }

    @Test fun editableDayIntegersUseTheExistingOrdinaryEditBounds(){
        val id=seed()[0];val gen=generation();val before=dump()
        for(field in listOf("reminder_days","shelf_life_days"))for(value in listOf(100001L,Long.MAX_VALUE))call("/ai/actions/preview","POST",plan(listOf(id),obj(field to value),gen),422)
        assertEquals(before,dump())
        val preview=call("/ai/actions/preview","POST",plan(listOf(id),obj("reminder_days" to 100000,"shelf_life_days" to 100000),gen))
        val after=preview.getJSONObject("records").getJSONArray("items").getJSONObject(0).getJSONObject("after")
        assertEquals(100000,after.getInt("reminder_days"));assertEquals(100000,after.getInt("shelf_life_days"));assertEquals(before,dump())
    }

    @Test fun nameLimitMatchesTheExistingUtf8ByteBoundRatherThanUtf16Length(){
        val id=seed()[0];val gen=generation();val before=dump()
        call("/ai/actions/preview","POST",plan(listOf(id),obj("name" to "中".repeat(167)),gen),422)
        assertEquals(before,dump())
        val name="中".repeat(166)+"ab"
        assertEquals(500,name.toByteArray(Charsets.UTF_8).size)
        val preview=call("/ai/actions/preview","POST",plan(listOf(id),obj("name" to name),gen))
        assertEquals(name,preview.getJSONObject("records").getJSONArray("items").getJSONObject(0).getJSONObject("after").getString("name"));assertEquals(before,dump())
    }

    @Test fun sameRequestReplaysBeforeStalePreviewValidationAndSurvivesReopen(){
        val id=seed()[0];val body=prepared("once",plan(listOf(id)));val first=call("/ai/actions/commit","POST",body);val stable=dump()
        assertEquals(canonical(first),canonical(call("/ai/actions/commit","POST",clone(body).put("preview_hash","0".repeat(64)))));assertEquals(stable,dump())
        store.close();store=HouseholdStore(context,databaseName)
        assertEquals(canonical(first),canonical(action("once",body.getString("generation"))));assertEquals(stable,dump())
        val changed=clone(body);changed.getJSONArray("updates").getJSONObject(0).getJSONObject("changes").put("quantity",8)
        error("AI_REQUEST_CONFLICT",call("/ai/actions/commit","POST",changed,409));assertEquals(stable,dump())
        undo("once");val undone=dump();assertEquals("undone",call("/ai/actions/commit","POST",body).getString("status"));assertEquals(undone,dump())
    }

    @Test fun ordinaryDataOrPhotoOrClassificationChangeRequiresFreshPreview(){
        for(kind in listOf("target","unrelated","photo","category")){
            fresh();val ids=seed();val body=prepared("stale",plan(listOf(ids[0])))
            when(kind){
                "target"->store.exec("UPDATE items SET quantity=8 WHERE id=?",ids[0])
                "unrelated"->call("/items","POST",obj("name" to "无关人工物品"),201)
                "photo"->store.exec("INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)",ids[0],"image/jpeg",byteArrayOf(1),"d".repeat(64))
                else->store.exec("UPDATE metadata SET fields_json='[]' WHERE kind='category' AND value='电子产品'")
            }
            val stable=dump();error("AI_TARGET_CHANGED",call("/ai/actions/commit","POST",body,409));assertEquals(kind,stable,dump())
        }
    }

    @Test fun invalidTypesFieldsTargetsAndArchiveScopeNeverWrite(){
        val ids=seed();val generation=generation();val base=plan(listOf(ids[0]));val stable=dump()
        val changes=listOf(obj("quantity" to -1),obj("quantity" to "3"),obj("quantity" to JSONObject.NULL),obj("name" to ""),obj("name" to JSONObject.NULL),obj("photo" to JSONObject.NULL),obj("archived_at" to "x"),obj("updated_by" to 1),obj("member_id" to 1),obj("reminder_days" to 0.5),obj("reminder_time" to "24:00"),obj("due_date" to "2026-02-29"),obj("tags" to JSONArray().put(obj())),obj("custom_values" to obj("api_key" to "synthetic")),obj("custom_values" to obj("nested" to obj())),obj("custom_values" to obj("0" to "synthetic")),obj("custom_values" to obj("0" to "synthetic","1" to "synthetic")))
        changes.forEach{call("/ai/actions/preview","POST",plan(listOf(ids[0]),it,generation),422)}
        val invalid=listOf(clone(base).put("version",2.0),clone(base).put("sql","select *"),clone(base).put("updates",JSONArray()),clone(base).put("updates",JSONObject()),clone(base).put("updates",JSONArray().put(obj("id" to 1.5,"changes" to obj("quantity" to 3)))),plan(listOf(ids[0],ids[0])),plan(listOf(0)),plan(listOf(9007199254740992L)),plan(listOf(99999)),plan((1L..201L).toList()))
        invalid.forEach{val response=store.request("/ai/actions/preview","POST",it);assertTrue(response.toString(),response.getInt("status") in setOf(409,422))}
        assertEquals(stable,dump());call("/items/${ids[0]}/archive","POST");val archived=dump()
        error("AI_TARGET_CHANGED",call("/ai/actions/preview","POST",plan(listOf(ids[0])),409));assertEquals(archived,dump())
        error("AI_TARGET_CHANGED",call("/ai/actions/preview","POST",plan(ids),409));assertEquals(archived,dump())
    }

    @Test fun laterReferenceChangesRejectEntireUndoAndPreserveManualWork(){
        for(kind in listOf("item","photo","history","list","order","metadata","new_metadata_reuse")){
            fresh();val ids=seed();val receipt=commit("owned",plan(ids,obj("quantity" to 3,"location" to "合成新增位置")))
            when(kind){
                "item"->store.exec("UPDATE items SET note='later' WHERE id=?",ids[0])
                "photo"->store.exec("INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)",ids[0],"image/jpeg",byteArrayOf(1),"a".repeat(64))
                "history"->store.exec("INSERT INTO item_history(item_id,action,detail,member_id) VALUES(?,'save','later',1)",ids[0])
                "list"->call("/lists","POST",obj("name" to "人工清单","entries" to JSONArray().put(obj("item_id" to ids[0],"quantity" to 1))),201)
                "order"->store.exec("INSERT INTO import_sources(source_key,item_id,source_file,source_row) VALUES(?,?,?,?)","order",ids[0],"synthetic.xlsx",1)
                "metadata"->store.exec("UPDATE metadata SET fields_json='[]' WHERE kind='category' AND value='电子产品'")
                else->call("/items","POST",obj("name" to "其他人工物品","location" to "合成新增位置"),201)
            }
            val stable=dump();error("AI_UNDO_CONFLICT",undo(receipt.getString("request_id"),status=409));assertEquals(kind,stable,dump());assertFalse(action("owned").getBoolean("can_undo"))
        }
    }

    @Test fun archiveAndUndoPreserveExistingImagesListAndOrderLinks(){
        val ids=seed();store.exec("INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)",ids[0],"image/jpeg",byteArrayOf(1,2,3),"d".repeat(64))
        call("/lists","POST",obj("name" to "既有清单","entries" to JSONArray().put(obj("item_id" to ids[0],"quantity" to 1))),201)
        store.exec("INSERT INTO import_sources(source_key,item_id,source_file,source_row) VALUES(?,?,?,?)","old_order",ids[0],"synthetic.xlsx",1)
        val links=listOf("item_photos","list_entries","import_sources").associateWith{canonical(store.query("SELECT * FROM $it"))}
        val receipt=commit("archive",plan(ids,null));assertEquals("archive_items",receipt.getString("operation"));assertEquals(2,rows().length());assertTrue(rows().objects().all{it.value("archived_at")!=null})
        undo("archive");assertTrue(rows().objects().all{it.value("archived_at")==null});links.forEach{(table,before)->assertEquals(table,before,canonical(store.query("SELECT * FROM $table")))}
        assertEquals("undone",undo("archive").getString("status"))
    }

    @Test fun lateCommitFailuresRollbackEveryTableAndPreviousPoints(){
        for(failure in listOf("UPDATE ON items WHEN OLD.id=2","INSERT ON item_history WHEN NEW.item_id=2","INSERT ON metadata WHEN NEW.value='新位置'","INSERT ON local_state WHEN NEW.key='ai:receipt:fault'","INSERT ON local_state WHEN NEW.key='ai:undo'","INSERT ON local_state WHEN NEW.key='ai:latest'")){
            fresh();val ids=seed();store.putLocal("recovery","synthetic independent recovery")
            val body=prepared("fault",plan(ids,obj("quantity" to 3,"location" to "新位置")))
            store.exec("CREATE TRIGGER synthetic_failure BEFORE $failure BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
            val stable=dump();call("/ai/actions/commit","POST",body,422);assertEquals(failure,stable,dump());assertTrue(action("seed").getBoolean("can_undo"));assertEquals("synthetic independent recovery",store.local("recovery"))
        }
    }

    @Test fun undoFailureRollsBackRestoredRowsHistoryAndPointConsumption(){
        val ids=seed();commit("changed",plan(ids));store.putLocal("recovery","protected")
        store.exec("CREATE TRIGGER synthetic_failure BEFORE DELETE ON local_state WHEN OLD.key='ai:undo' BEGIN SELECT RAISE(ABORT,'synthetic undo failure'); END")
        val stable=dump();undo("changed",status=422);assertEquals(stable,dump())
        store.exec("DROP TRIGGER synthetic_failure");undo("changed");assertEquals(2.0,item(ids[0]).getDouble("quantity"),0.0);assertEquals("protected",store.local("recovery"))
    }

    @Test fun sqliteFullRollsBackEveryRowAndKeepsBothIndependentRecoveryPoints(){
        val ids=seed();store.putLocal("recovery","synthetic original sync recovery")
        val body=prepared("full",plan(ids,obj("note" to "中".repeat(350000))))
        val pages=store.one("PRAGMA page_count")!!.getLong("page_count")
        val originalLimit=store.one("PRAGMA max_page_count")!!.getLong("max_page_count")
        assertEquals(pages,store.one("PRAGMA max_page_count = $pages")!!.getLong("max_page_count"))
        val before=dump();val oldUndo=store.local("ai:undo")
        try{
            val result=store.request("/ai/actions/commit","POST",body)
            assertEquals(result.toString(),422,result.getInt("status"));assertFalse(result.optBoolean("business_changed"));assertEquals(before,dump());assertEquals(oldUndo,store.local("ai:undo"));assertEquals("synthetic original sync recovery",store.local("recovery"))
        }finally{store.one("PRAGMA max_page_count = $originalLimit")}
        assertTrue(action("seed").getBoolean("can_undo"));assertEquals(3.0,commit("after_full",plan(listOf(ids[0]))).getJSONArray("items").getJSONObject(0).getDouble("quantity"),0.0)
    }

    @Test fun cancelledNoncePersistsAndCanNeverBeReplayedByEitherProtocol(){
        val id=seed()[0];val p=plan(listOf(id));val body=prepared("cancelled",p);val before=canonical(store.backup().getJSONObject("data"));val point=store.local("ai:undo")
        val cancelled=call("/ai/actions/cancelled/cancel","POST",p);assertTrue(cancelled.getBoolean("cancelled"));assertFalse(cancelled.has("receipt"));assertEquals(before,canonical(store.backup().getJSONObject("data")));assertEquals(point,store.local("ai:undo"))
        assertEquals(canonical(cancelled),canonical(call("/ai/actions/cancelled/cancel","POST",clone(p))))
        store.close();store=HouseholdStore(context,databaseName)
        error("AI_REQUEST_CANCELLED",action("cancelled",p.getString("generation"),409));error("AI_REQUEST_CANCELLED",call("/ai/actions/commit","POST",body,409))
        error("AI_REQUEST_CONFLICT",call("/ai/actions/cancelled/cancel","POST",plan(listOf(id),obj("quantity" to 99)),409))
        val doc=obj("format" to "household-import","version" to 1,"metadata" to JSONArray(),"items" to JSONArray().put(obj("name" to "不同新物品","quantity" to 1)))
        val v1=obj("generation" to generation(),"mode" to "daily","document" to doc);val preview=call("/ai/actions/preview","POST",v1)
        error("AI_REQUEST_CONFLICT",call("/ai/actions/commit","POST",v1.put("request_id","cancelled").put("preview_hash",preview.getString("hash")),409))
        assertEquals(before,canonical(store.backup().getJSONObject("data")))
    }

    @Test fun cancellationAfterCommitReturnsRealReceiptAndDoesNotUndo(){
        val id=seed()[0];val p=plan(listOf(id));val receipt=commit("committed",p);val stable=dump()
        val result=call("/ai/actions/committed/cancel","POST",p);assertFalse(result.getBoolean("cancelled"));assertEquals(canonical(receipt),canonical(result.getJSONObject("receipt")));assertEquals(stable,dump());assertEquals(3.0,item(id).getDouble("quantity"),0.0)
        undo("committed");val undone=dump();assertEquals("undone",call("/ai/actions/committed/cancel","POST",p).getJSONObject("receipt").getString("status"));assertEquals(undone,dump())
    }

    @Test fun cancelledRequestCannotReviveWhenFamilyRevisionReturnsToOriginalContent(){
        val id=seed()[0];val p=plan(listOf(id));val body=prepared("old_hash",p);val old=store.revision()
        call("/ai/actions/old_hash/cancel","POST",p)
        val temp=call("/items","POST",obj("name" to "无关临时物品"),201).getLong("id")
        call("/items/$temp/archive","POST");call("/items/$temp","DELETE")
        assertEquals(old,store.revision());error("AI_REQUEST_CANCELLED",call("/ai/actions/commit","POST",body,409));assertEquals(2.0,item(id).getDouble("quantity"),0.0)
    }

    @Test fun commitAndCancelRaceIsLinearizedAcrossIndependentConnections(){
        repeat(3){
            fresh();val id=seed()[0];val p=plan(listOf(id));val body=prepared("race",p)
            val peers=List(2){HouseholdStore(context,databaseName)};val start=CountDownLatch(1);val pool=Executors.newFixedThreadPool(2)
            try{
                val commit=pool.submit<JSONObject>{start.await(5,TimeUnit.SECONDS);peers[0].request("/ai/actions/commit","POST",clone(body))}
                val cancel=pool.submit<JSONObject>{start.await(5,TimeUnit.SECONDS);peers[1].request("/ai/actions/race/cancel","POST",clone(p))}
                start.countDown();val written=commit.get(20,TimeUnit.SECONDS);val cancelled=cancel.get(20,TimeUnit.SECONDS);assertEquals(cancelled.toString(),200,cancelled.getInt("status"))
                val result=JSONObject(cancelled.getString("content"))
                if(result.getBoolean("cancelled")){assertEquals(409,written.getInt("status"));assertEquals(2.0,item(id).getDouble("quantity"),0.0)}
                else{assertEquals(200,written.getInt("status"));assertEquals(3.0,item(id).getDouble("quantity"),0.0);assertEquals("committed",result.getJSONObject("receipt").getString("status"))}
            }finally{pool.shutdownNow();peers.forEach{it.close()}}
        }
    }

    @Test fun sameCommitFromFourConnectionsHasExactlyOneBusinessEffect(){
        val id=seed()[0];val body=prepared("one",plan(listOf(id)));val historyBefore=store.query("SELECT * FROM item_history WHERE item_id=?",id).length()
        val peers=List(4){HouseholdStore(context,databaseName)};val start=CountDownLatch(1);val pool=Executors.newFixedThreadPool(4)
        try{
            val tasks=peers.map{peer->pool.submit<JSONObject>{start.await(5,TimeUnit.SECONDS);call("/ai/actions/commit","POST",clone(body),target=peer)}}
            start.countDown();val results=tasks.map{it.get(20,TimeUnit.SECONDS)};assertEquals(1,results.map{canonical(it)}.toSet().size)
            assertEquals(3.0,item(id).getDouble("quantity"),0.0);assertEquals(historyBefore+1,store.query("SELECT * FROM item_history WHERE item_id=?",id).length())
        }finally{pool.shutdownNow();peers.forEach{it.close()}}
    }

    @Test fun revokedMemberAndReplacedGenerationCannotCommitUndoOrCancel(){
        val ids=seed();store.setMemberIdentity(2,"合成家人");val p=plan(listOf(ids[0]));val body=prepared("member",p);store.exec("UPDATE members SET joined_at=NULL WHERE id=2");val stable=dump()
        error("AI_ACCESS_DENIED",call("/ai/actions/commit","POST",body,403));error("AI_ACCESS_DENIED",call("/ai/actions/member/cancel","POST",p,403));assertEquals(stable,dump())
        store.putLocal("member","1");val snapshot=store.backup();val oldGen=generation();commit("before_replace",plan(listOf(ids[0])))
        store.restore(snapshot);assertNotEquals(oldGen,generation());val restored=dump()
        error("AI_STALE_GENERATION",undo("before_replace",oldGen,409));error("AI_STALE_GENERATION",call("/ai/actions/commit","POST",body,409));error("AI_STALE_GENERATION",call("/ai/actions/member/cancel","POST",p,409));assertEquals(restored,dump())
    }

    @Test fun mutationAuditUsesTheActiveMemberAndRevocationBlocksItsUndoAndReplay(){
        val id=seed()[0];store.setMemberIdentity(2,"合成操作者");val gen=generation();val p=plan(listOf(id),gen=gen);val body=prepared("actor",p)
        val receipt=call("/ai/actions/commit","POST",body)
        assertEquals(2L,receipt.getJSONArray("items").getJSONObject(0).getLong("updated_by"));assertEquals(2L,store.one("SELECT * FROM item_history WHERE item_id=? ORDER BY id DESC LIMIT 1",id)!!.getLong("member_id"))
        store.exec("UPDATE members SET joined_at=NULL WHERE id=2");val before=dump()
        error("AI_ACCESS_DENIED",undo("actor",gen,403));error("AI_ACCESS_DENIED",action("actor",gen,403));error("AI_ACCESS_DENIED",call("/ai/actions/commit","POST",body,403));error("AI_ACCESS_DENIED",call("/ai/actions/actor/cancel","POST",p,403));assertEquals(before,dump())
    }

    @Test fun aiMutationPointsAndCancelRecordsNeverEnterTheFamilySnapshot(){
        val ids=seed();store.putLocal("recovery","protected snapshot");val point=store.local("recovery")
        commit("v2_private",plan(listOf(ids[0])));call("/ai/actions/private_cancel/cancel","POST",plan(listOf(ids[1])))
        val backup=store.backup();assertEquals(4,backup.getInt("version"));assertFalse(backup.getJSONObject("data").has("local_state"));assertFalse(backup.toString().contains("v2_private"));assertFalse(backup.toString().contains("private_cancel"));assertEquals(point,store.local("recovery"))
    }
}
