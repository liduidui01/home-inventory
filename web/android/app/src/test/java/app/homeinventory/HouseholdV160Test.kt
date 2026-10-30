package app.homeinventory

import android.content.Context
import android.database.sqlite.SQLiteDatabase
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

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdV160Test {
    private lateinit var context:Context
    private lateinit var store:HouseholdStore
    private lateinit var name:String
    private fun obj(vararg fields:Pair<String,Any?>)=HouseholdStore.json(*fields)
    private fun array(vararg rows:JSONObject)=JSONArray(rows.toList())
    private fun call(path:String,method:String="GET",body:JSONObject=JSONObject(),status:Int=200):JSONObject {
        val result=store.request(path,method,body);assertEquals(result.toString(),status,result.getInt("status"));return JSONObject(result.getString("content"))
    }
    private fun item(label:String="合成衣物"):Long=call("/items","POST",obj("name" to label,"quantity" to 2,"tags" to JSONArray(listOf("上身"))),201).getLong("id")
    private fun lists()=store.state().getJSONArray("lists")
    private fun entry(id:Long?,slot:String?,checked:Boolean=false)=obj("item_id" to id,"title" to "搭配项目","quantity" to 1,"slot" to slot,"checked" to checked)
    private fun outfit(vararg rows:JSONObject)=obj("name" to "合成穿搭","kind" to "outfit","scene" to JSONObject.NULL,"entries" to array(*rows))
    @Before fun create(){context=ApplicationProvider.getApplicationContext();name="v160-${HouseholdStore.randomId()}.db";store=HouseholdStore(context,name)}
    @After fun close(){store.close();listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()}}

    @Test fun realSchemaThreeMigrationPreservesLegacyIdsLinksAndChecks(){
        val old="legacy3-${HouseholdStore.randomId()}.db"
        SQLiteDatabase.openOrCreateDatabase(File(context.filesDir,old),null).use{db->
            val source=javaClass.getResourceAsStream("/fixtures/schema3.sql")!!.bufferedReader().use{it.readText()}
            source.split(';').map{it.trim()}.filter{it.isNotEmpty()}.forEach{db.execSQL(it)}
            db.execSQL("INSERT INTO members(id,name,joined_at) VALUES(1,'旧创建者','2026-01-01')")
            db.execSQL("INSERT INTO items(id,name,quantity,unit) VALUES(41,'旧衣物',2.5,'件')")
            db.execSQL("INSERT INTO lists(id,name,note) VALUES(12,'旧清单','原备注')")
            db.execSQL("INSERT INTO list_entries(id,list_id,item_id,title,quantity,checked) VALUES(72,12,41,'旧关联',2,1)")
        }
        try{HouseholdStore(context,old).use{migrated->
            val data=migrated.backup().getJSONObject("data");val list=data.getJSONArray("lists").getJSONObject(0);val row=data.getJSONArray("list_entries").getJSONObject(0)
            assertEquals(4,migrated.backup().getInt("version"));assertEquals(12,list.getInt("id"));assertEquals("outing",list.getString("kind"));assertEquals("custom",list.getString("scene"))
            assertEquals(72,row.getInt("id"));assertEquals(41,row.getInt("item_id"));assertEquals(2,row.getInt("quantity"));assertEquals(1,row.getInt("checked"));assertTrue(row.isNull("slot"))
            assertEquals("旧创建者",data.getJSONArray("members").getJSONObject(0).getString("name"))
        }}finally{listOf(old,"$old-journal","$old-wal","$old-shm").forEach{File(context.filesDir,it).delete()}}
    }
    @Test fun compositeOutfitSavesSlotsAndSupportsLayeringWithoutConsumingStock(){
        val shirt=item("衬衫");val coat=item("外套")
        val id=call("/lists","POST",outfit(entry(shirt,"upper"),entry(coat,"upper"),entry(null,"accessory")),201).getLong("id")
        val list=lists().getJSONObject(0);assertEquals(id,list.getLong("id"));assertEquals("outfit",list.getString("kind"));assertTrue(list.isNull("scene"));assertEquals(3,list.getJSONArray("entries").length())
        assertEquals(2,store.state().getJSONArray("items").getJSONObject(0).getInt("quantity"))
        assertTrue(list.getJSONArray("entries").objects().all{it.getInt("checked")==0})
    }
    @Test fun createOrReplaceWithLateInvalidEntryRollsBackEveryChange(){
        val id=item();val before=store.revision()
        call("/lists","POST",outfit(entry(id,"upper"),entry(999999,"lower")),422);assertEquals(before,store.revision())
        val list=call("/lists","POST",outfit(entry(id,"upper")),201).getLong("id");val original=store.revision()
        val changed=outfit(entry(id,"upper"),entry(id,"broken")).put("name","不能留下新名称")
        call("/lists/$list","PUT",changed,422);assertEquals(original,store.revision())
    }
    @Test fun editsWithoutEntriesKeepReferencesAndOmittedTypeKeepsOutfit(){
        val id=item();val list=call("/lists","POST",outfit(entry(id,"upper")),201).getLong("id")
        val original=lists().getJSONObject(0).getJSONArray("entries").toString()
        call("/lists/$list","PUT",obj("name" to "改名","note" to "保留"))
        assertEquals("outfit",lists().getJSONObject(0).getString("kind"));assertEquals(original,lists().getJSONObject(0).getJSONArray("entries").toString())
        call("/lists/$list","PUT",obj("name" to "错误转换","kind" to "outing"),422)
        assertEquals("outfit",lists().getJSONObject(0).getString("kind"))
    }
    @Test fun outfitCannotBeCheckedOrResetAndADeletedItemRetainsTextAndSlot(){
        val id=item();val list=call("/lists","POST",outfit(entry(id,"upper")),201).getLong("id")
        val part=lists().getJSONObject(0).getJSONArray("entries").getJSONObject(0).getLong("id");val original=store.revision()
        call("/list-entries/$part","PUT",obj("checked" to true),422);call("/lists/$list/reset","POST",status=422);assertEquals(original,store.revision())
        call("/items/$id/archive","POST");assertEquals(id,lists().getJSONObject(0).getJSONArray("entries").getJSONObject(0).getLong("item_id"))
        call("/items/$id","DELETE");val saved=lists().getJSONObject(0).getJSONArray("entries").getJSONObject(0)
        assertTrue(saved.isNull("item_id"));assertEquals("搭配项目",saved.getString("title"));assertEquals("upper",saved.getString("slot"))
    }
    @Test fun outingKeepsLegacyLinksButRejectsSlotsAndInvalidScenes(){
        val id=item();val list=call("/lists","POST",obj("name" to "上班","scene" to "work","entries" to array(entry(id,null,true))),201).getLong("id")
        val row=lists().getJSONObject(0);assertEquals("outing",row.getString("kind"));assertEquals("work",row.getString("scene"));assertEquals(id,row.getJSONArray("entries").getJSONObject(0).getLong("item_id"))
        call("/lists/$list/reset","POST");assertEquals(0,lists().getJSONObject(0).getJSONArray("entries").getJSONObject(0).getInt("checked"))
        val before=store.revision();call("/lists/$list","PUT",obj("name" to "错场景","scene" to "wrong"),422)
        call("/lists/$list/entries","POST",entry(id,"upper"),422);assertEquals(before,store.revision())
    }
    @Test fun versionFourRoundTripAndVersionThreeDefaultsPreserveOldData(){
        val id=item();call("/lists","POST",obj("name" to "旧式关联","entries" to array(entry(id,null,true))),201)
        val original=store.backup();store.restore(JSONObject(original.toString()));assertEquals(original.getJSONObject("data").toString(),store.backup().getJSONObject("data").toString())
        val old=JSONObject(original.toString()).put("version",3);old.getJSONObject("data").getJSONArray("lists").objects().forEach{it.remove("kind");it.remove("scene")};old.getJSONObject("data").getJSONArray("list_entries").objects().forEach{it.remove("slot")}
        store.restore(old);val list=lists().getJSONObject(0);assertEquals("outing",list.getString("kind"));assertEquals("custom",list.getString("scene"));assertEquals(1,list.getJSONArray("entries").getJSONObject(0).getInt("checked"))
    }
    @Test fun invalidVersionFourSnapshotNeverReplacesDataOrRecovery(){
        val id=item();call("/lists","POST",outfit(entry(id,"upper")),201)
        val original=store.backup();store.applySnapshot(HouseholdStore.randomId(),store.revision(),original,"电脑");val point=store.recoveryInfo().toString();val before=store.revision()
        val bad=JSONObject(original.toString());bad.getJSONObject("data").getJSONArray("list_entries").getJSONObject(0).put("slot","wrong")
        try{store.applySnapshot(HouseholdStore.randomId(),before,bad,"电脑");fail("invalid snapshot")}catch(expected:IllegalArgumentException){}
        assertEquals(before,store.revision());assertEquals(point,store.recoveryInfo().toString())
        val extra=JSONObject(original.toString());extra.getJSONObject("data").put("future_unknown",JSONArray())
        try{store.applySnapshot(HouseholdStore.randomId(),before,extra,"电脑");fail("unknown table")}catch(expected:IllegalArgumentException){}
        assertEquals(before,store.revision());assertEquals(point,store.recoveryInfo().toString())
    }
    @Test fun phpAndAndroidShareVersionFourImportRecordsAndHashes(){
        val document=JSONObject(javaClass.getResourceAsStream("/fixtures/v160-household-import.json")!!.bufferedReader().use{it.readText()})
        val expected=JSONObject(javaClass.getResourceAsStream("/fixtures/v160-php-import-preview.json")!!.bufferedReader().use{it.readText()})
        val actual=call("/household-import/preview","POST",obj("document" to document))
        assertEquals(expected.getString("source_hash"),actual.getString("source_hash"));assertEquals(HouseholdImport.canonical(expected.getJSONObject("records")),HouseholdImport.canonical(actual.getJSONObject("records")));assertEquals(expected.getString("hash"),actual.getString("hash"))
        val created=call("/household-import/commit","POST",obj("document" to document,"hash" to actual.getString("hash")))
        assertEquals(expected.getJSONObject("summary").getInt("lists"),lists().length());assertFalse(created.getBoolean("duplicate"))
        val outfit=lists().objects().find{it.getString("kind")=="outfit"}!!;assertTrue(outfit.getJSONArray("entries").objects().all{it.getInt("checked")==0})
        val again=call("/household-import/commit","POST",obj("document" to document,"hash" to actual.getString("hash")));assertTrue(again.getBoolean("duplicate"))
    }
}
