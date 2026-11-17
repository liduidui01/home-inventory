package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode

/** Synthetic SQLite workflows exercising the same native routes used by the UI. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdUiActionsTest:HouseholdMutationTestBase(){
 private fun direct(action:String,ids:List<Long>,values:JSONObject=obj(),rid:String=HouseholdStore.randomId()):JSONObject=call("/ui/context").put("request_id",rid).put("action",action).put("ids",JSONArray(ids)).put("values",values)
 private fun send(d:JSONObject,status:Int=200)=call("/ui/actions","POST",d,status)
 private fun received(d:JSONObject)=call("/ui/actions/${d.getString("request_id")}?generation=${d.getString("generation")}")
 private fun revert(d:JSONObject,status:Int=200)=call("/ui/actions/${d.getString("request_id")}/undo","POST",obj("generation" to d.getString("generation")),status)
 private fun cancel(d:JSONObject)=call("/ui/actions/${d.getString("request_id")}/cancel","POST",obj("generation" to d.getString("generation")))
 private fun paper():Long=call("/items","POST",obj("name" to "合成纸巾","quantity" to 5,"unit" to "包","category" to "日用品","location" to "客厅","brand" to "原品牌","purchased_date" to "2026-01-01","due_date" to "2028-01-01"),201).getLong("id")
 @Test fun consumeRestockRetryAndUndoKeepBatchFacts(){
  val id=paper();val d=direct("consume",listOf(id),obj("quantity" to 2));send(d);send(d);assertEquals(3.0,item(id).getDouble("quantity"),0.0)
  assertTrue(received(d).getBoolean("can_undo"));revert(d);revert(d);assertEquals(5.0,item(id).getDouble("quantity"),0.0)
  error("AI_REQUEST_CONFLICT",send(clone(d).put("values",obj("quantity" to 1)),409))
  send(direct("restock",listOf(id),obj("quantity" to 2)));val row=item(id);assertEquals(7.0,row.getDouble("quantity"),0.0);assertEquals("2026-01-01",row.getString("purchased_date"));assertEquals("2028-01-01",row.getString("due_date"));assertEquals("原品牌",row.getString("brand"));assertNull(store.local("ai:household-latest"))
 }
 @Test fun batchesAreAtomicAndLaterWritesBlockUndo(){
  val id=paper();val before=dump();send(direct("move",listOf(id,999999),obj("location" to "卧室")),409);assertEquals(before,dump())
  val move=direct("move",listOf(id),obj("location" to "卧室 / 抽屉"));send(move);assertEquals("卧室 / 抽屉",item(id).getString("location"));revert(move);assertEquals("客厅",item(id).getString("location"))
  val stale=direct("archive",listOf(id));call("/items","POST",obj("name" to "后来的物品","quantity" to 1),201);error("UI_TARGET_CHANGED",send(stale,409))
  val archive=direct("archive",listOf(id));send(archive);revert(archive);assertTrue(item(id).isNull("archived_at"))
  val consume=direct("consume",listOf(id),obj("quantity" to 1));send(consume);call("/items/$id/consume","POST",obj("quantity" to 1));assertFalse(received(consume).getBoolean("can_undo"));error("UI_UNDO_CONFLICT",revert(consume,409));assertEquals(3.0,item(id).getDouble("quantity"),0.0)
 }
 @Test fun cancellationPreventsDelayedQuantityAndFormCommits(){
  val id=paper();val d=direct("restock",listOf(id),obj("quantity" to 2));assertTrue(cancel(d).getBoolean("cancelled"));error("AI_REQUEST_CANCELLED",send(d,409));assertEquals(5.0,item(id).getDouble("quantity"),0.0)
  val form=direct("save_item",emptyList(),obj("name" to "不能保存","quantity" to 1));cancel(form);error("AI_REQUEST_CANCELLED",send(form,409));assertEquals(1,rows().length())
 }
 @Test fun allThreeFormsHaveDurableIdempotentResults(){
  val d=direct("save_item",emptyList(),obj("name" to "暖宝宝","quantity" to 3,"category" to "日用品"));val r=send(d);send(d);assertEquals(1,rows().length());assertFalse(received(d).getBoolean("can_undo"));assertEquals(r.getJSONArray("results").getJSONObject(0).getLong("id"),received(d).getJSONArray("results").getJSONObject(0).getLong("id"))
  error("UI_REQUEST_CONFLICT",send(clone(d).put("values",obj("name" to "别的内容","quantity" to 1)),409));error("UI_REQUEST_CONFLICT",send(direct("consume",listOf(1L),obj("quantity" to 1),d.getString("request_id")),409))
  val list=direct("save_list",emptyList(),obj("name" to "出门","kind" to "outing","entries" to JSONArray().put(obj("title" to "钥匙","quantity" to 1))));send(list);send(list);assertEquals(1,call("/state").getJSONArray("lists").length())
  val reminder=direct("save_reminder",emptyList(),obj("name" to "换滤芯","due_date" to "2027-01-01","period_unit" to "month","period_interval" to 3));send(reminder);send(reminder);val rows=call("/state").getJSONArray("reminders");assertEquals(1,rows.length());val complete=direct("complete",listOf(rows.getJSONObject(0).getLong("id")));send(complete);assertEquals("2027-04-01",call("/state").getJSONArray("reminders").getJSONObject(0).getString("due_date"));revert(complete);assertEquals("2027-01-01",call("/state").getJSONArray("reminders").getJSONObject(0).getString("due_date"))
 }
 @Test fun notificationEffectsOnlyFollowNewBusinessWrites(){
  val id=paper();val d=direct("archive",listOf(id));val first=store.request("/ui/actions","POST",d)
  assertTrue(HouseholdMutationEffects.shouldRebuild("/ui/actions","POST",first));val again=store.request("/ui/actions","POST",d);assertFalse(HouseholdMutationEffects.shouldRebuild("/ui/actions","POST",again))
  val cancel=store.request("/ui/actions/unused/cancel","POST",obj("generation" to d.getString("generation")));assertFalse(HouseholdMutationEffects.shouldRebuild("/ui/actions/unused/cancel","POST",cancel))
  val form=direct("save_reminder",emptyList(),obj("name" to "合成通知事项","due_date" to "2027-01-01"));val saved=store.request("/ui/actions","POST",form);assertTrue(HouseholdMutationEffects.shouldRebuild("/ui/actions","POST",saved));assertFalse(HouseholdMutationEffects.shouldRebuild("/ui/actions","POST",store.request("/ui/actions","POST",form)))
 }
 @Test fun manualBatchExceedsTheAiPreviewLimitAndUndoKeepsFacts(){
  val ids=mutableListOf<Long>();store.transaction{repeat(101){n->store.exec("INSERT INTO items(name,quantity,unit,category,location,due_date,note) VALUES(?,3,'包','日用品','合成原柜','2028-01-01','保留备注')","合成批量$n");ids.add(store.one("SELECT last_insert_rowid() AS id")!!.getLong("id"))}}
  val d=direct("move",ids,obj("location" to "合成新柜"));send(d);assertEquals(101,store.one("SELECT COUNT(*) AS n FROM items WHERE location='合成新柜' AND quantity=3 AND due_date='2028-01-01' AND note='保留备注'")!!.getInt("n"));send(d);assertEquals(101,rows().length());revert(d);assertEquals(101,store.one("SELECT COUNT(*) AS n FROM items WHERE location='合成原柜'")!!.getInt("n"))
 }
 @Test fun invalidInputsAndOldGenerationNeverWrite(){
  val id=paper();val stable=dump();send(direct("consume",listOf(id),obj("quantity" to 999)),422);assertEquals(stable,dump());send(direct("archive",listOf(id)).put("values",JSONArray()),422);assertEquals(stable,dump());error("AI_STALE_GENERATION",send(direct("archive",listOf(id)).put("generation","0".repeat(32)),409));assertEquals(stable,dump())
 }
}
