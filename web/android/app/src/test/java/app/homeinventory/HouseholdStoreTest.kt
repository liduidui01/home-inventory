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
import java.time.LocalDate
import java.time.ZoneId

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdStoreTest {
    private lateinit var context:Context
    private lateinit var store:HouseholdStore
    private lateinit var name:String
    private fun obj(vararg fields:Pair<String,Any?>)=HouseholdStore.json(*fields)
    private fun call(path:String,method:String="GET",body:JSONObject=JSONObject(),status:Int=200):JSONObject {
        val response=store.request(path,method,body);assertEquals(response.toString(),status,response.getInt("status"));return JSONObject(response.getString("content"))
    }
    private fun item(data:JSONObject=obj("name" to "合成物品","quantity" to 2)):Long=call("/items","POST",data,201).getLong("id")
    private fun rows()=store.state().getJSONArray("items")
    private fun backupData()=store.backup().getJSONObject("data").toString()
    @Before fun create(){context=ApplicationProvider.getApplicationContext();name="test-${HouseholdStore.randomId()}.db";store=HouseholdStore(context,name)}
    @After fun close(){if(::store.isInitialized)store.close();listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()}}

    @Test fun freshDatabaseIsOfflineAndNeverManagement(){
        val state=store.state();assertEquals(0,state.getJSONArray("items").length());assertEquals(10,state.getJSONArray("metadata").length());assertFalse(state.getBoolean("can_manage_members"));assertFalse(state.getBoolean("demo"))
        call("/family/invite","POST",obj("name" to "越权"),403);call("/family/switch","POST",obj("member_id" to 1),403);call("/family/members/1","DELETE",status=403)
    }
    @Test fun firstPairRegistersAttributionBeforeAnyDownload(){
        store.setMemberIdentity(2,"合成家人")
        val state=store.state();assertEquals(2,state.getLong("current_member_id"));assertFalse(state.getBoolean("can_manage_members"))
        assertTrue(store.backup().getJSONObject("data").getJSONArray("members").objects().any{it.getLong("id")==2L&&it.getString("name")=="合成家人"})
        item();assertEquals("合成家人",rows().getJSONObject(0).getString("updated_by_name"))
    }
    @Test fun largeExportDoesNotEnterActivitySavedState(){
        val content="合成备份".repeat(150000)
        val options=obj("content" to content,"name" to "合成备份.json","type" to "application/json")
        val cache=ExportCache(context);val file=cache.prepare(options)
        try{assertFalse(options.has("content"));assertTrue(options.toString().toByteArray().size<4096);assertEquals(content,file.readText());assertEquals(file,cache.locate(options))}
        finally{file.delete()}
    }
    @Test fun quantityDatesTagsAndDailyCost(){
        val today=LocalDate.now(ZoneId.of("Asia/Shanghai"))
        val id=item(obj("name" to "合成旅行杯","category" to "衣物","quantity" to 2,"unit" to "个","min_quantity" to 1,"purchased_date" to today.minusDays(9).toString(),"price" to 100,"due_date" to today.plusDays(3).toString(),"tags" to JSONArray(listOf("0","旅行","旅行"))))
        var row=rows().getJSONObject(0);assertEquals(10.0,row.getDouble("daily_cost"),0.0);assertEquals(2,row.getJSONArray("tags").length());assertTrue(row.getBoolean("attention"));assertFalse(row.getBoolean("low_stock"))
        call("/items/$id/consume","POST",obj("quantity" to 1));row=rows().getJSONObject(0);assertEquals(1.0,row.getDouble("quantity"),0.0);assertTrue(row.getBoolean("low_stock"))
        val before=backupData();call("/items/$id/consume","POST",obj("quantity" to 2),422);assertEquals(before,backupData())
        call("/items/$id/consume","POST",obj("quantity" to 1));assertEquals(0.0,rows().getJSONObject(0).getDouble("quantity"),0.0)
    }
    @Test fun timelineFiltersByHouseholdDayAndPreservesScheduledCompletion(){
        val id=item(obj("name" to "合成纸巾","location" to "客厅","quantity" to 3,"unit" to "包",
            "purchased_date" to "2026-10-01"))
        call("/items/$id/consume","POST",obj("quantity" to 1))
        call("/items/$id/archive","POST")
        store.exec("UPDATE items SET created_at=? WHERE id=?","2026-11-22 16:00:00",id)
        store.exec("UPDATE item_history SET created_at=? WHERE item_id=?","2026-11-23 15:59:59",id)
        store.exec("INSERT INTO item_history(item_id,action,detail,created_at) VALUES(?,?,?,?)",
            id,"restock","补货 2 包","2026-11-23 16:00:00")
        val reminder=call("/reminders","POST",obj("name" to "换滤芯","due_date" to "2026-11-23"),201).getLong("id")
        call("/reminders/$reminder/complete","POST")
        store.exec("UPDATE reminder_logs SET completed_at=? WHERE reminder_id=?","2026-11-23 16:30:00",reminder)
        fun read(day:String)=call("/timeline?from=$day&to=$day").getJSONArray("entries").objects()
        val events=read("2026-11-23").associateBy{it.getString("kind")}
        assertEquals(setOf("created","consume","archive","completed"),events.keys)
        assertEquals("00:00",events.getValue("created").getString("time"))
        assertEquals("用掉 1 包",events.getValue("consume").getString("detail"))
        assertEquals("2026-11-24",events.getValue("completed").getString("completedDate"))
        assertEquals("00:30",events.getValue("completed").getString("time"))
        val nextDay=read("2026-11-24").associateBy{it.getString("kind")}
        assertEquals(setOf("restock","completed"),nextDay.keys)
        assertEquals(events.getValue("completed").getLong("logId"),nextDay.getValue("completed").getLong("logId"))
        assertEquals("2026-11-23",nextDay.getValue("completed").getString("scheduledDate"))
        val markers=call("/timeline?from=2026-11-01&to=2026-11-30&view=markers")
        assertEquals(listOf("2026-11-23","2026-11-24"),markers.getJSONArray("dates").values())
        assertEquals(0,markers.getJSONArray("entries").length())
        call("/items/$id","DELETE")
        assertEquals(listOf("completed"),read("2026-11-23").map{it.getString("kind")})
        call("/timeline?from=2026-02-30",status=422)
        call("/timeline?from=2026-11-01&to=2026-11-30",status=422)
    }
    @Test fun invalidInputNeverPartiallyWrites(){
        val invalid=listOf(obj("name" to "坏数量","quantity" to -1),obj("name" to "坏日期","due_date" to "2026-02-30"),obj("name" to "坏标签","tags" to JSONArray().put(JSONObject())),obj("name" to "坏字段","custom_values" to obj("bad" to JSONArray())),obj("name" to "坏期限","shelf_life_days" to 1.5),obj("name" to "坏数字","price" to "1e999"))
        val before=backupData();invalid.forEach{call("/items","POST",it,422)};assertEquals(before,backupData())
        call("/metadata","POST",obj("kind" to "category","value" to "坏配置","fields" to JSONArray(listOf("unknown"))),422)
    }
    @Test fun metadataRenameUpdatesReferencesAndCustomValidation(){
        val category=call("/metadata","POST",obj("kind" to "category","value" to "试验分类","fields" to JSONArray(listOf("purchase","price")),"custom_fields" to JSONArray().put(obj("key" to "size","label" to "尺寸","type" to "number"))),201).getLong("id")
        val tag=call("/metadata","POST",obj("kind" to "tag","value" to "旧标签"),201).getLong("id")
        val id=item(obj("name" to "合成衣物","category" to "试验分类","custom_values" to obj("size" to 42),"tags" to JSONArray(listOf("旧标签"))))
        call("/metadata/$category","PUT",obj("kind" to "category","value" to "新分类","custom_fields" to JSONArray().put(obj("key" to "size","label" to "尺寸","type" to "number"))))
        call("/metadata/$tag","PUT",obj("kind" to "tag","value" to "新标签"))
        val row=rows().getJSONObject(0);assertEquals("新分类",row.getString("category"));assertEquals("新标签",row.getJSONArray("tags").getString(0));assertEquals(42,row.getJSONObject("custom_values").getInt("size"))
        call("/items/$id","PUT",obj("name" to "坏尺寸","category" to "新分类","custom_values" to obj("size" to "不是数字")),422)
    }
    @Test fun historicalCustomValuesAndLongFieldsRestoreLosslessly(){
        val fields=JSONArray().put(obj("key" to "size","label" to "尺寸","type" to "text"))
        val category=call("/metadata","POST",obj("kind" to "category","value" to "历史分类","custom_fields" to fields),201).getLong("id")
        val long="历史长字段".repeat(100)
        item(obj("name" to "历史衣物","category" to "历史分类","location" to long,"tags" to JSONArray(listOf(long)),"custom_values" to obj("size" to "大号")))
        fields.getJSONObject(0).put("type","number");call("/metadata/$category","PUT",obj("kind" to "category","value" to "历史分类","custom_fields" to fields))
        val before=backupData();store.restore(store.backup());assertEquals(before,backupData());assertEquals("大号",rows().getJSONObject(0).getJSONObject("custom_values").getString("size"));assertEquals(long,rows().getJSONObject(0).getString("location"))
    }
    @Test fun checklistsAndArchivePreserveRelationshipsAndHistory(){
        val id=item();val list=call("/lists","POST",obj("name" to "出门清单"),201).getLong("id")
        val entry=call("/lists/$list/entries","POST",obj("item_id" to id),201).getLong("id")
        call("/lists/$list/entries","POST",obj("title" to "0"),201)
        call("/list-entries/$entry","PUT",obj("checked" to true));call("/lists/$list/reset","POST")
        var entries=store.state().getJSONArray("lists").getJSONObject(0).getJSONArray("entries");assertEquals(0,entries.getJSONObject(0).getInt("checked"));assertEquals("0",entries.getJSONObject(1).getString("title"))
        call("/items/$id","DELETE",status=422);call("/items/$id/archive","POST");assertNotNull(rows().getJSONObject(0).value("archived_at"))
        call("/items/$id/restore","POST");assertNull(rows().getJSONObject(0).value("archived_at"))
        val history=store.request("/items/$id/history","GET",JSONObject());assertEquals(3,JSONArray(history.getString("content")).length())
        call("/items/$id/archive","POST");call("/items/$id","DELETE")
        entries=store.state().getJSONArray("lists").getJSONObject(0).getJSONArray("entries");assertNull(entries.getJSONObject(0).value("item_id"));assertEquals("合成物品",entries.getJSONObject(0).getString("title"))
    }
    @Test fun remindersClampMonthEndsAndRetainCompletionLogs(){
        assertEquals("2027-02-28",HouseholdStore.nextDate("2027-01-31","month",1));assertEquals("2029-02-28",HouseholdStore.nextDate("2028-02-29","year",1))
        val due=LocalDate.now(ZoneId.of("Asia/Shanghai")).toString()
        val id=call("/reminders","POST",obj("name" to "合成续期","due_date" to due),201).getLong("id")
        val next=LocalDate.parse(due).plusYears(1).toString();call("/reminders/$id/complete","POST",obj("renew_date" to next))
        assertEquals(2,store.state().getJSONArray("reminders").length());assertEquals(1,store.backup().getJSONObject("data").getJSONArray("reminder_logs").length())
        val periodic=call("/reminders","POST",obj("name" to "每月整理","due_date" to due,"period_unit" to "month"),201).getLong("id");call("/reminders/$periodic/complete","POST")
        val bad=call("/reminders","POST",obj("name" to "极端间隔","due_date" to due,"period_unit" to "year","period_interval" to 100000),201).getLong("id")
        val before=backupData();call("/reminders/$bad/complete","POST",status=422);assertEquals(before,backupData())
    }
    @Test fun quickFormsKeepDefaultItemValuesAndDeleteRecurringHistory(){
        fun quick(action:String,values:JSONObject):Long {
            val current=call("/ui/context")
            val request=obj("request_id" to "test_$action","generation" to current.getString("generation"),
                "revision" to current.getString("revision"),"action" to action,"ids" to JSONArray(),"values" to values)
            val receipt=call("/ui/actions","POST",request)
            assertEquals(receipt.toString(),call("/ui/actions","POST",request).toString())
            return receipt.getJSONArray("results").getJSONObject(0).getLong("id")
        }
        val itemId=quick("save_item",obj("name" to "快捷登记","quantity" to 1,"unit" to "件"))
        val stored=rows().objects().single()
        assertEquals(itemId,stored.getLong("id"))
        assertEquals(1.0,stored.getDouble("quantity"),0.0)
        assertEquals("件",stored.getString("unit"))
        assertNull(stored.value("purchased_date"))
        val day="2026-11-28"
        val reminderId=quick("save_reminder",obj("name" to "快捷周期待办","due_date" to day,"period_unit" to "week","period_interval" to 1,"reminder_time" to "09:00"))
        call("/reminders/$reminderId/complete","POST")
        val timeline="/timeline?from=$day&to=$day"
        assertEquals(listOf(day),call(timeline).getJSONArray("dates").values())
        call("/reminders/$reminderId","DELETE")
        assertEquals(0,store.state().getJSONArray("reminders").length())
        assertEquals(0,store.backup().getJSONObject("data").getJSONArray("reminder_logs").length())
        assertEquals(0,call(timeline).getJSONArray("dates").length())
        assertEquals(1,rows().length())
    }
    @Test fun corruptRestoreAndForeignKeysRollbackEverything(){
        item();val before=backupData()
        val invalid=store.backup();invalid.getJSONObject("data").getJSONArray("items").getJSONObject(0).put("tags_json","null")
        call("/backup/restore","POST",invalid,422);assertEquals(before,backupData())
        val broken=store.backup();broken.getJSONObject("data").getJSONArray("items").getJSONObject(0).put("updated_by",99999)
        call("/backup/restore","POST",broken,422);assertEquals(before,backupData())
        val future=store.backup().put("version",2.5);call("/backup/restore","POST",future,422);assertEquals(before,backupData())
    }
    @Test fun schemaOneBackupsAndAllHouseholdTablesRemainCompatible(){
        item();val data=store.backup().getJSONObject("data");assertEquals(setOf("settings","members","metadata","items","item_history","reminders","reminder_logs","lists","list_entries","import_sources","item_photos","import_batches"),data.keys().asSequence().toSet())
        val old=store.backup().put("version",1);old.getJSONObject("data").remove("import_sources");store.restore(old);assertEquals(1,rows().length());assertFalse(store.state().getBoolean("can_manage_members"))
    }
    @Test fun overwriteAndUndoAreAtomicDurableAndIdempotent(){
        item();val before=backupData();val initial=store.revision();val incoming=store.backup();incoming.getJSONObject("data").getJSONArray("items").getJSONObject(0).put("name","来自电脑")
        val transfer=HouseholdStore.randomId();store.applySnapshot(transfer,initial,incoming,"合成电脑")
        assertEquals("来自电脑",rows().getJSONObject(0).getString("name"));val point=store.recoveryInfo()!!.toString();assertEquals(1,store.recoveryInfo()!!.getInt("items"));assertFalse(store.recoveryInfo()!!.has("snapshot"))
        store.applySnapshot(transfer,initial,incoming,"合成电脑");assertEquals(point,store.recoveryInfo()!!.toString())
        store.close();store=HouseholdStore(context,name);assertEquals(point,store.recoveryInfo()!!.toString());assertNotNull(store.receipt(transfer))
        store.undoSnapshot(store.revision());assertEquals(before,backupData());assertNull(store.recoveryInfo())
        val exported=store.backup().toString();assertFalse(exported.contains("recovery"));assertFalse(exported.contains("receipt:"))
    }
    @Test fun staleCorruptAndReusedTransfersNeverReplaceRecovery(){
        item();val initial=store.revision();val incoming=store.backup();incoming.getJSONObject("data").getJSONArray("items").getJSONObject(0).put("name","第一份覆盖")
        val transfer=HouseholdStore.randomId();store.applySnapshot(transfer,initial,incoming,"电脑")
        val before=backupData();val point=store.recoveryInfo()!!.toString()
        fun rejected(block:()->Unit){try{block();fail("must reject") }catch(expected:IllegalArgumentException){};assertEquals(before,backupData());assertEquals(point,store.recoveryInfo()!!.toString())}
        rejected{store.applySnapshot(HouseholdStore.randomId(),initial,incoming,"电脑")}
        val bad=store.backup();bad.getJSONObject("data").getJSONArray("items").getJSONObject(0).put("quantity",-1)
        rejected{store.applySnapshot(HouseholdStore.randomId(),store.revision(),bad,"电脑")}
        val changed=JSONObject(incoming.toString()).put("exported_at","changed")
        rejected{store.applySnapshot(transfer,store.revision(),changed,"电脑")}
        rejected{store.undoSnapshot(initial)}
    }
    @Test fun largeSnapshotAndStateRetainEveryRecord(){
        // A representative import arrives as one backup, not thousands of bridge calls.
        val snapshot=store.backup();val data=snapshot.getJSONObject("data");val items=JSONArray()
        for(i in 1..1000)items.put(obj("id" to i,"name" to "合成物品 $i","quantity" to 1,"updated_by" to 1))
        data.put("items",items);store.restore(snapshot);assertEquals(1000,rows().length());assertEquals(1000,store.backup().getJSONObject("data").getJSONArray("items").length())
    }
}
