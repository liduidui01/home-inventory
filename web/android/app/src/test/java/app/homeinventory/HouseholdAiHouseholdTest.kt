package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdAiHouseholdTest:HouseholdMutationTestBase(){
    private fun op(resource:String,action:String,id:Long?=null,values:JSONObject=obj())=obj("resource" to resource,"action" to action,"values" to values).apply{if(id!=null)put("id",id)}
    private fun input(vararg ops:JSONObject)=obj("version" to 4,"generation" to generation(),"operations" to JSONArray(ops.toList()))
    private fun execute(id:String,body:JSONObject,confirmed:Boolean=false):JSONObject{
        val before=store.revision();val p=call("/ai/household/preview","POST",body);assertEquals(before,store.revision());assertTrue(p.getBoolean("can_commit"))
        return call("/ai/household/commit","POST",clone(body).put("request_id",id).put("preview_hash",p.getString("hash")).put("confirmed_delete",confirmed))
    }
    @Test fun restockAndRetryAreAtomicAndPreserveDates(){
        val r=execute("new",input(op("items","create",values=obj("name" to "纸巾","quantity" to 1,"unit" to "袋","category" to "日用品","due_date" to "2028-01-01","brand" to "原品牌"))))
        val item=r.getJSONArray("results").getJSONObject(0).getLong("id");val original=this.item(item)
        assertFalse(original.isNull("purchased_date"))
        val body=input(op("items","restock",item,obj("quantity" to 2)));val preview=call("/ai/household/preview","POST",body);val commit=clone(body).put("request_id","restock").put("preview_hash",preview.getString("hash"))
        call("/ai/household/commit","POST",commit);call("/ai/household/commit","POST",commit)
        assertEquals(3.0,this.item(item).getDouble("quantity"),0.0);assertEquals(original.getString("due_date"),this.item(item).getString("due_date"));assertEquals(original.getString("purchased_date"),this.item(item).getString("purchased_date"));assertEquals("原品牌",this.item(item).getString("brand"))
        call("/ai/household/restock/undo","POST",genBody());assertEquals(1.0,this.item(item).getDouble("quantity"),0.0)
    }
    @Test fun previewConflictCancelAndBatchFailureDoNotWrite(){
        val r=execute("new",input(op("items","create",values=obj("name" to "米","quantity" to 1))))
        val id=r.getJSONArray("results").getJSONObject(0).getLong("id");val body=input(op("items","restock",id,obj("quantity" to 2)));val preview=call("/ai/household/preview","POST",body)
        call("/items/$id/consume","POST",obj("quantity" to 0.5));val fail=call("/ai/household/commit","POST",clone(body).put("request_id","stale").put("preview_hash",preview.getString("hash")),409);error("AI_TARGET_CHANGED",fail)
        call("/ai/household/cancelled/cancel","POST",genBody());val p=call("/ai/household/preview","POST",body);error("AI_REQUEST_CANCELLED",call("/ai/household/commit","POST",clone(body).put("request_id","cancelled").put("preview_hash",p.getString("hash")),409))
        val before=store.revision();call("/ai/household/preview","POST",input(op("items","restock",id,obj("quantity" to 1)),op("items","consume",id,obj("quantity" to 999))),422);assertEquals(before,store.revision())
    }
    @Test fun remindersListsEntriesAndMetadataUseRealBusinessRules(){
        val r=execute("reminder",input(op("reminders","create",values=obj("name" to "换滤芯","due_date" to "2027-01-01"))));val reminder=r.getJSONArray("results").getJSONObject(0).getLong("id")
        execute("renew",input(op("reminders","renew",reminder,obj("renew_date" to "2027-02-01"))));assertEquals(1,store.one("SELECT done FROM reminders WHERE id=?",reminder)!!.getInt("done"));call("/ai/household/renew/undo","POST",genBody());assertEquals(0,store.one("SELECT done FROM reminders WHERE id=?",reminder)!!.getInt("done"))
        val l=execute("list",input(op("lists","create",values=obj("name" to "出门","entries" to JSONArray().put(obj("title" to "钥匙"))))));val list=l.getJSONArray("results").getJSONObject(0).getLong("id");val entry=store.one("SELECT id FROM list_entries WHERE list_id=?",list)!!.getLong("id")
        execute("check",input(op("list_entries","update",entry,obj("checked" to true))));execute("reset",input(op("lists","reset",list)));assertEquals(0,store.one("SELECT checked FROM list_entries WHERE id=?",entry)!!.getInt("checked"));call("/ai/household/reset/undo","POST",genBody());assertEquals(1,store.one("SELECT checked FROM list_entries WHERE id=?",entry)!!.getInt("checked"))
        execute("edit",input(op("list_entries","update",entry,obj("title" to "门钥匙","quantity" to 2))));assertEquals("门钥匙",store.one("SELECT title FROM list_entries WHERE id=?",entry)!!.getString("title"))
        execute("category",input(op("metadata","create",values=obj("kind" to "category","value" to "测试耗材","fields" to JSONArray(listOf("purchase"))))))
        assertEquals(1,store.one("SELECT count(*) AS n FROM metadata WHERE kind='category' AND value='测试耗材'")!!.getInt("n"))
    }
    @Test fun renamedCategoryUsedByLaterItemCannotBeUndone(){
        val created=execute("category",input(op("metadata","create",values=obj("kind" to "category","value" to "原分类"))));val id=created.getJSONArray("results").getJSONObject(0).getLong("id")
        execute("rename",input(op("metadata","update",id,obj("value" to "新分类"))))
        call("/items","POST",obj("name" to "后登记物品","quantity" to 1,"category" to "新分类"),201)
        val before=store.revision();error("AI_UNDO_CONFLICT",call("/ai/household/rename/undo","POST",genBody(),409));assertEquals(before,store.revision())
    }
    @Test fun permanentDeletionUsesItemPageAndJournalSurvives(){
        val r=execute("new",input(op("items","create",values=obj("name" to "暖宝宝","quantity" to 2))))
        val id=r.getJSONArray("results").getJSONObject(0).getLong("id")
        val body=input(op("items","delete",id))
        val before=store.revision()
        call("/ai/household/preview","POST",body,422)
        call("/ai/household/commit","POST",clone(body).put("request_id","delete").put("confirmed_delete",true),422)
        assertEquals(before,store.revision())
        call("/items/$id/archive","POST",JSONObject())
        call("/items/$id","DELETE",JSONObject())
        assertNull(store.one("SELECT * FROM items WHERE id=?",id))
        val logs=call("/ai/household/query","POST",obj("generation" to generation(),"resource" to "history","text" to "暖宝宝"));assertTrue(logs.getInt("matched_count")>0)
    }
}
