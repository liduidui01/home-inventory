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

/** Full organizer writes use real SQLite constraints and public offline routes. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdAiOrganizerTest {
    private lateinit var context:Context
    private lateinit var store:HouseholdStore
    private lateinit var name:String
    private val names=mutableListOf<String>()
    private fun obj(vararg pairs:Pair<String,Any?>)=HouseholdStore.json(*pairs)
    private fun clone(value:JSONObject)=JSONObject(HouseholdImport.aiCanonical(value))
    private fun canonical(value:Any?)=HouseholdImport.aiCanonical(value)
    private fun response(path:String,method:String="GET",body:JSONObject=obj(),status:Int=200):JSONObject {
        val result=store.request(path,method,body);assertEquals(result.toString(),status,result.getInt("status"));return result
    }
    private fun call(path:String,method:String="GET",body:JSONObject=obj(),status:Int=200)=JSONObject(response(path,method,body,status).getString("content"))
    private fun generation()=call("/ai/context").getString("generation")
    private fun data()=canonical(store.backup().getJSONObject("data"))
    private fun dump():String {
        val result=JSONObject()
        store.query("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").objects().forEach{row->
            val table=row.getString("name");result.put(table,JSONArray(store.query("SELECT * FROM \"$table\"").objects().sortedBy{canonical(it)}))
        }
        return canonical(result)
    }
    private fun document()=obj("format" to "household-import","version" to 1,
        "metadata" to JSONArray().put(obj("kind" to "location","value" to "整理收纳箱")),
        "items" to JSONArray().put(obj("key" to "bottle","name" to "整理水壶","quantity" to 2,"category" to "日用品","location" to "整理收纳箱","unit" to "个")),
        "reminders" to JSONArray().put(obj("name" to "整理事项","due_date" to "2027-03-15","period_unit" to "month","period_interval" to 2,"reminder_days" to 3,"reminder_time" to "08:30","note" to "独立事项")),
        "lists" to JSONArray().put(obj("name" to "整理出行清单","kind" to "outing","scene" to "travel","note" to "合成清单","entries" to JSONArray().put(obj("title" to "水壶","item_key" to "bottle","quantity" to 1,"checked" to false)).put(obj("title" to "证件","quantity" to 1))))
    )
    private fun input(document:JSONObject=document())=obj("version" to 3,"generation" to generation(),"mode" to "organize","document" to document)
    private fun prepared(id:String,document:JSONObject=document()):JSONObject {
        val body=input(document);val preview=call("/ai/actions/preview","POST",body)
        assertEquals(3,preview.getInt("version"));assertTrue(preview.toString(),preview.getBoolean("can_commit"))
        return body.put("request_id",id).put("preview_hash",preview.getString("hash"))
    }
    private fun commit(id:String="organizer",document:JSONObject=document())=call("/ai/actions/commit","POST",prepared(id,document))
    private fun action(id:String="organizer",status:Int=200)=call("/ai/actions/$id?generation=${generation()}",status=status)
    private fun undo(id:String="organizer",status:Int=200)=call("/ai/actions/$id/undo","POST",obj("generation" to generation()),status)
    private fun fresh(){if(::store.isInitialized)store.close();name="ai-organizer-test-${HouseholdStore.randomId()}.db";names.add(name);store=HouseholdStore(context,name)}
    @Before fun create(){context=ApplicationProvider.getApplicationContext();fresh()}
    @After fun close(){if(::store.isInitialized)store.close();names.forEach{n->listOf(n,"$n-journal","$n-wal","$n-shm").forEach{File(context.filesDir,it).delete()}}}

    @Test fun organizerHashesMatchTheFreshPhpDatabaseGolden(){
        val fixture=JSONObject(javaClass.getResourceAsStream("/v182_organize_golden.json")!!.bufferedReader(Charsets.UTF_8).use{it.readText()})
        store.putLocal("ai:generation",fixture.getString("generation"))
        val preview=call("/ai/actions/preview","POST",input(fixture.getJSONObject("document")))
        assertEquals(fixture.getString("preview_hash"),preview.getString("hash"))
        assertEquals(fixture.getString("source_hash"),preview.getString("source_hash"))
        assertEquals(fixture.getString("document_hash"),HouseholdStore.sha(canonical(preview.getJSONObject("records"))))
    }

    @Test fun allFourSectionsCommitReplayReopenAndUndoOnlyTheirOwnRows(){
        call("/items","POST",obj("name" to "原有物品","category" to "食品"),201)
        call("/reminders","POST",obj("name" to "原有事项","due_date" to "2027-01-01"),201)
        call("/lists","POST",obj("name" to "原有清单","entries" to JSONArray().put(obj("title" to "原有项目"))),201)
        val before=data();val doc=document();val original=canonical(doc);val body=prepared("organizer",doc)
        val preview=call("/ai/actions/preview","POST",input(doc));assertEquals(before,data())
        val response=response("/ai/actions/commit","POST",body);assertTrue(response.getBoolean("business_changed"))
        val first=JSONObject(response.getString("content"));assertEquals(3,first.getInt("version"));assertEquals("organize",first.getString("mode"));assertTrue(first.getBoolean("can_undo"))
        assertEquals(original,canonical(doc));assertEquals(HouseholdStore.sha(canonical(preview.getJSONObject("records"))),first.getString("document_hash"))
        for(section in listOf("items","metadata","reminders","lists"))assertEquals(1,first.getJSONArray(section).length())
        val reminder=first.getJSONArray("reminders").getJSONObject(0);assertEquals("08:30",reminder.getString("reminder_time"));assertEquals("month",reminder.getString("period_unit"));assertTrue(reminder.getString("series_id").isNotEmpty())
        val list=first.getJSONArray("lists").getJSONObject(0);val entries=list.getJSONArray("entries");assertEquals(2,entries.length());assertEquals(first.getJSONArray("item_ids").getLong(0),entries.getJSONObject(0).getLong("item_id"));assertEquals(list.getLong("id"),entries.getJSONObject(0).getLong("list_id"))
        assertEquals(2,first.getJSONObject("summary").getInt("list_entries"));assertEquals(0,store.query("SELECT * FROM import_batches").length())
        val after=data();val replay=response("/ai/actions/commit","POST",clone(body));assertFalse(replay.getBoolean("business_changed"));assertEquals(canonical(first),canonical(JSONObject(replay.getString("content"))));assertEquals(after,data())
        store.close();store=HouseholdStore(context,name);assertEquals(canonical(first),canonical(action()))
        val undone=response("/ai/actions/organizer/undo","POST",obj("generation" to generation()));assertTrue(undone.getBoolean("business_changed"));assertEquals("undone",JSONObject(undone.getString("content")).getString("status"));assertEquals(before,data());assertEquals("undone",action().getString("status"));assertEquals("undone",undo().getString("status"))
    }

    @Test fun independentKindsAndMissingArraysNormalizeWithoutExpandingOldModes(){
        val context=call("/ai/context");assertEquals(6,context.getJSONArray("supported_operations").length());assertEquals("organizer_full",context.getJSONArray("features").getString(0))
        for(section in listOf("metadata","reminders","lists")){
            fresh();val doc=obj("format" to "household-import","version" to 1,section to document().getJSONArray(section));val body=prepared("only_$section",doc)
            val receipt=call("/ai/actions/commit","POST",body);assertTrue(receipt.getBoolean("can_undo"));assertEquals(0,receipt.getJSONArray("items").length());assertEquals("undone",undo("only_$section").getString("status"))
        }
        val full=document()
        for(mode in listOf("daily","setup"))call("/ai/actions/preview","POST",obj("generation" to generation(),"mode" to mode,"document" to full),422)
        call("/ai/actions/preview","POST",input(full).apply{remove("version")},422)
        call("/ai/actions/preview","POST",input(full).put("version",2),422)
        val omitted=obj("format" to "household-import","version" to 1,"lists" to JSONArray().put(obj("name" to "空清单")))
        val body=prepared("normalized",omitted);val normalized=HouseholdAiOrganizer.document(omitted)
        assertEquals(canonical(call("/ai/actions/commit","POST",body)),canonical(call("/ai/actions/commit","POST",clone(body).put("document",normalized))))
    }

    @Test fun cancellationsAndPreviewGenerationGuardsProtectLateCommits(){
        val body=prepared("cancelled");val cancelBody=clone(body).apply{remove("request_id");remove("preview_hash")}
        assertTrue(call("/ai/actions/cancelled/cancel","POST",cancelBody).getBoolean("cancelled"));assertTrue(call("/ai/actions/cancelled/cancel","POST",cancelBody).getBoolean("cancelled"))
        val before=data();assertEquals("AI_REQUEST_CANCELLED",call("/ai/actions/commit","POST",body,409).getString("code"));assertEquals("AI_REQUEST_CANCELLED",action("cancelled",409).getString("code"));assertEquals(before,data())
        val changed=clone(body);changed.getJSONObject("document").getJSONArray("reminders").getJSONObject(0).put("name","其他事项");assertEquals("AI_REQUEST_CONFLICT",call("/ai/actions/commit","POST",changed,409).getString("code"))
        val savedBody=prepared("committed");val receipt=call("/ai/actions/commit","POST",savedBody);val savedCancel=clone(savedBody).apply{remove("request_id");remove("preview_hash")}
        val cancelled=call("/ai/actions/committed/cancel","POST",savedCancel);assertFalse(cancelled.getBoolean("cancelled"));assertEquals(canonical(receipt),canonical(cancelled.getJSONObject("receipt")))
        val staleDoc=document();staleDoc.getJSONArray("metadata").getJSONObject(0).put("value","预览新位置");val stale=prepared("stale",staleDoc);call("/metadata","POST",obj("kind" to "location","value" to "预览新位置"),201);assertEquals("AI_PREVIEW_CHANGED",call("/ai/actions/commit","POST",stale,409).getString("code"))
        val staleGeneration=prepared("stale_generation").put("generation","0".repeat(32));assertEquals("AI_STALE_GENERATION",call("/ai/actions/commit","POST",staleGeneration,409).getString("code"))
    }

    @Test fun optionalInvalidPrimitivesProduceImporterWarningsAndNestedFieldsNeverReachStorage(){
        val doc=document();doc.getJSONArray("reminders").getJSONObject(0).put("period_unit","invalid").put("reminder_time","invalid");doc.getJSONArray("lists").getJSONObject(0).put("scene","invalid")
        val preview=call("/ai/actions/preview","POST",input(doc));assertTrue(preview.getBoolean("can_commit"));assertTrue(preview.getJSONArray("warnings").length()>=3)
        for(section in listOf("metadata","items","reminders","lists")){
            val bad=document();bad.getJSONArray(section).getJSONObject(0).put("owner",true);call("/ai/actions/preview","POST",input(bad),422)
        }
        val entry=document();entry.getJSONArray("lists").getJSONObject(0).getJSONArray("entries").getJSONObject(0).put("item_id",1);call("/ai/actions/preview","POST",input(entry),422)
        val nested=document();nested.getJSONArray("reminders").getJSONObject(0).put("note",obj("secret" to "synthetic"));call("/ai/actions/preview","POST",input(nested),422)
        val many=obj("format" to "household-import","version" to 1,"lists" to JSONArray().put(obj("name" to "超多项目","entries" to JSONArray(List(20000){obj("title" to "项目")}))))
        call("/ai/actions/preview","POST",input(many),422)
    }

    @Test fun reminderAndListFollowupChangesBlockWholeBatchUndo(){
        for(mutation in listOf("reminder_edit","reminder_done","reminder_complete","reminder_renew","series","list_edit","entry_edit","entry_add","entry_delete","entry_check","external_list","photo","order")){
            fresh();val receipt=commit();val reminder=receipt.getJSONArray("reminder_ids").getLong(0);val list=receipt.getJSONArray("list_ids").getLong(0);val item=receipt.getJSONArray("item_ids").getLong(0);val entry=receipt.getJSONArray("lists").getJSONObject(0).getJSONArray("entries").getJSONObject(0).getLong("id")
            when(mutation){
                "reminder_edit"->store.exec("UPDATE reminders SET note='修改' WHERE id=?",reminder)
                "reminder_done"->store.exec("UPDATE reminders SET done=1 WHERE id=?",reminder)
                "reminder_complete"->call("/reminders/$reminder/complete","POST")
                "reminder_renew"->call("/reminders/$reminder/complete","POST",obj("renew_date" to "2028-01-01"))
                "series"->store.exec("INSERT INTO reminders(name,due_date,series_id) SELECT name,'2028-01-01',series_id FROM reminders WHERE id=?",reminder)
                "list_edit"->store.exec("UPDATE lists SET note='修改' WHERE id=?",list)
                "entry_edit"->store.exec("UPDATE list_entries SET quantity=3 WHERE id=?",entry)
                "entry_add"->call("/lists/$list/entries","POST",obj("title" to "人工项目"),201)
                "entry_delete"->store.exec("DELETE FROM list_entries WHERE id=?",entry)
                "entry_check"->store.exec("UPDATE list_entries SET checked=1 WHERE id=?",entry)
                "external_list"->call("/lists","POST",obj("name" to "外部清单","entries" to JSONArray().put(obj("item_id" to item,"title" to "引用"))),201)
                "photo"->store.exec("INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)",item,"image/jpeg",byteArrayOf(1,2,3),"a".repeat(64))
                "order"->store.exec("INSERT INTO import_sources(source_key,item_id,source_file,source_row) VALUES(?,?,?,?)","a".repeat(64),item,"synthetic.xlsx",1)
            }
            val before=dump();assertEquals(mutation,"AI_UNDO_CONFLICT",undo(status=409).getString("code"));assertEquals(mutation,before,dump());assertFalse(action().getBoolean("can_undo"))
        }
    }

    @Test fun lateCommitAndUndoFailuresRollbackAllFourKindsAndKeepPreviousUndo(){
        for(condition in listOf("INSERT ON reminders WHEN NEW.name='整理事项'","INSERT ON lists WHEN NEW.name='整理出行清单'","INSERT ON list_entries WHEN NEW.title='证件'","INSERT ON local_state WHEN NEW.key='ai:receipt:fault'")){
            fresh();commit("prior",obj("format" to "household-import","version" to 1,"items" to JSONArray().put(obj("name" to "之前批次","quantity" to 1))))
            val body=prepared("fault");store.exec("CREATE TRIGGER synthetic_failure BEFORE $condition BEGIN SELECT RAISE(ABORT,'synthetic late failure'); END")
            val before=dump();call("/ai/actions/commit","POST",body,422);assertEquals(condition,before,dump());assertTrue(action("prior").getBoolean("can_undo"))
        }
        fresh();commit();store.exec("CREATE TRIGGER synthetic_failure BEFORE DELETE ON metadata WHEN OLD.value='整理收纳箱' BEGIN SELECT RAISE(ABORT,'synthetic late undo failure'); END")
        val before=dump();undo(status=422);assertEquals(before,dump());store.exec("DROP TRIGGER synthetic_failure");assertEquals("undone",undo().getString("status"))
    }
}
