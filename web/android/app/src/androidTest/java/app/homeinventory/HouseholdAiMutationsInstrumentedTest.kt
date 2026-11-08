package app.homeinventory

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.util.Base64
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.io.File
import java.time.LocalDate
import java.time.ZoneId
import java.util.UUID

/** Device SQLite only, in an owned disposable DB. Never opens MainActivity or user notification prefs. */
@RunWith(AndroidJUnit4::class)
class HouseholdAiMutationsInstrumentedTest {
    private lateinit var context:Context
    private lateinit var store:HouseholdStore
    private lateinit var name:String
    private fun obj(vararg pairs:Pair<String,Any?>)=HouseholdStore.json(*pairs)
    private fun raw(path:String,method:String="GET",body:JSONObject=obj(),status:Int=200):JSONObject {
        val result=store.request(path,method,body);assertEquals(result.toString(),status,result.getInt("status"));return result
    }
    private fun call(path:String,method:String="GET",body:JSONObject=obj(),status:Int=200)=JSONObject(raw(path,method,body,status).getString("content"))
    private fun generation()=call("/ai/context").getString("generation")
    private fun data()=HouseholdImport.canonical(store.backup().getJSONObject("data"))
    private fun item(extra:JSONObject=obj()):Long {
        val body=obj("name" to "合成设备事务物品","quantity" to 2,"unit" to "盒","location" to "合成柜","category" to "食品","due_date" to LocalDate.now(ZoneId.systemDefault()).plusDays(10).toString(),"reminder_days" to 0,"reminder_time" to "18:30","note" to "合成备注原值","custom_values" to obj("kept" to "合成保留值"))
        extra.keys().forEach{body.put(it,extra.get(it))}
        return call("/items","POST",body,201).getLong("id")
    }
    private fun plan(id:Long,changes:JSONObject)=obj("version" to 2,"generation" to generation(),"operation" to "update_items","updates" to JSONArray().put(obj("id" to id,"changes" to changes)))
    private fun prepared(plan:JSONObject,requestId:String):JSONObject {
        val preview=call("/ai/actions/preview","POST",plan)
        assertTrue(preview.toString(),preview.getBoolean("can_commit"))
        return JSONObject(plan.toString()).put("request_id",requestId).put("preview_hash",preview.getString("hash"))
    }
    private fun stateItem(id:Long)=store.state().getJSONArray("items").objects().single{it.getLong("id")==id}
    private fun reopen(){store.close();store=HouseholdStore(context,name)}
    @Before fun setup(){context=ApplicationProvider.getApplicationContext();name="stage7-instrumented-${UUID.randomUUID()}.db";store=HouseholdStore(context,name)}
    @After fun cleanup(){store.close();listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()}}

    @Test fun actualPreviewCommitReplayLookupUndoAndReopenPreserveUntouchedFields(){
        val operations=call("/ai/context").getJSONArray("supported_operations").values()
        assertTrue(operations.containsAll(listOf("update_items","archive_items")))
        val id=item();val before=JSONObject(stateItem(id).toString())
        val due=LocalDate.now(ZoneId.systemDefault()).plusDays(4).toString()
        val plan=plan(id,obj("quantity" to 3,"due_date" to due,"reminder_time" to "07:45"))
        val beforePreview=data();val changeCount=store.query("SELECT total_changes() AS n").getJSONObject(0).getLong("n")
        val preview=raw("/ai/actions/preview","POST",plan)
        assertFalse(preview.getBoolean("business_changed"));assertEquals(beforePreview,data());assertEquals(changeCount,store.query("SELECT total_changes() AS n").getJSONObject(0).getLong("n"))
        val body=JSONObject(plan.toString()).put("request_id","instrumented_update").put("preview_hash",JSONObject(preview.getString("content")).getString("hash"))
        val response=raw("/ai/actions/commit","POST",body)
        assertTrue(response.getBoolean("business_changed"))
        val receipt=JSONObject(response.getString("content"));assertEquals("update_items",receipt.getString("operation"));assertEquals(2,receipt.getInt("version"))
        val after=stateItem(id);assertEquals(3.0,after.getDouble("quantity"),0.0);assertEquals(before.getString("location"),after.getString("location"));assertEquals(before.getString("note"),after.getString("note"));assertEquals(before.getJSONObject("custom_values").toString(),after.getJSONObject("custom_values").toString())
        assertEquals("07:45",HouseholdNotifications.entries(store.state()).single().time.toString())
        assertFalse(raw("/ai/actions/commit","POST",body).getBoolean("business_changed"))
        assertEquals(receipt.getString("document_hash"),call("/ai/actions/instrumented_update?generation=${plan.getString("generation")}").getString("document_hash"))
        reopen()
        assertEquals("committed",call("/ai/actions/instrumented_update?generation=${plan.getString("generation")}").getString("status"))
        val undo=raw("/ai/actions/instrumented_update/undo","POST",obj("generation" to plan.getString("generation")))
        assertTrue(undo.getBoolean("business_changed"));assertEquals(before.getDouble("quantity"),stateItem(id).getDouble("quantity"),0.0);assertEquals(before.getString("due_date"),stateItem(id).getString("due_date"));assertEquals("18:30",HouseholdNotifications.entries(store.state()).single().time.toString())
        assertFalse(raw("/ai/actions/instrumented_update/undo","POST",obj("generation" to plan.getString("generation"))).getBoolean("business_changed"))
    }
    @Test fun actualCancelledNoncePersistsAcrossReopenAndRejectsLateOriginalCommit(){
        val id=item();val plan=plan(id,obj("quantity" to 4));val body=prepared(plan,"instrumented_cancel")
        val before=data();val cancelled=raw("/ai/actions/instrumented_cancel/cancel","POST",plan)
        assertFalse(cancelled.getBoolean("business_changed"));assertTrue(JSONObject(cancelled.getString("content")).getBoolean("cancelled"));assertEquals(before,data())
        reopen()
        assertEquals("AI_REQUEST_CANCELLED",call("/ai/actions/instrumented_cancel?generation=${plan.getString("generation")}",status=409).getString("code"))
        assertEquals("AI_REQUEST_CANCELLED",call("/ai/actions/commit","POST",body,409).getString("code"));assertEquals(before,data());assertEquals(2.0,stateItem(id).getDouble("quantity"),0.0)
        assertTrue(call("/ai/actions/instrumented_cancel/cancel","POST",plan).getBoolean("cancelled"))
    }
    @Test fun actualLateFailureRollsBackWholeBatchAndKeepsReminderEntries(){
        val first=item();val second=item(obj("name" to "合成第二件"));val gen=generation()
        val plan=obj("version" to 2,"generation" to gen,"operation" to "update_items","updates" to JSONArray().put(obj("id" to first,"changes" to obj("quantity" to 8))).put(obj("id" to second,"changes" to obj("quantity" to 9))))
        val body=prepared(plan,"instrumented_rollback");val before=data();val reminders=HouseholdNotifications.entries(store.state())
        store.putLocal("recovery","synthetic preserved recovery")
        store.exec("CREATE TRIGGER stage7_owned_failure BEFORE INSERT ON item_history WHEN NEW.item_id=$second BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
        try{
            val failed=raw("/ai/actions/commit","POST",body,422)
            assertFalse(failed.optBoolean("business_changed",false));assertEquals(before,data());assertEquals(reminders,HouseholdNotifications.entries(store.state()));assertEquals("synthetic preserved recovery",store.local("recovery"))
            assertEquals("AI_ACTION_NOT_FOUND",call("/ai/actions/instrumented_rollback?generation=$gen",status=404).getString("code"))
        }finally{store.exec("DROP TRIGGER stage7_owned_failure")}
    }
    @Test fun actualArchiveUndoPreservesPhotoAndRestoresReminderEntry(){
        val bytes=ByteArrayOutputStream();Bitmap.createBitmap(4,4,Bitmap.Config.ARGB_8888).also{it.eraseColor(Color.GREEN);it.compress(Bitmap.CompressFormat.JPEG,85,bytes);it.recycle()}
        val id=item(obj("photo" to obj("mime" to "image/jpeg","data" to Base64.encodeToString(bytes.toByteArray(),Base64.NO_WRAP))))
        val photo=call("/items/$id/photo").getString("hash")
        val entry=HouseholdNotifications.entries(store.state()).single()
        val plan=obj("version" to 2,"generation" to generation(),"operation" to "archive_items","ids" to JSONArray().put(id))
        val applied=raw("/ai/actions/commit","POST",prepared(plan,"instrumented_archive"))
        assertTrue(applied.getBoolean("business_changed"));assertTrue(HouseholdNotifications.entries(store.state()).isEmpty());assertNotNull(stateItem(id).value("archived_at"));assertEquals(photo,call("/items/$id/photo").getString("hash"))
        val undo=raw("/ai/actions/instrumented_archive/undo","POST",obj("generation" to plan.getString("generation")))
        assertTrue(undo.getBoolean("business_changed"));assertNull(stateItem(id).value("archived_at"));assertEquals(entry,HouseholdNotifications.entries(store.state()).single());assertEquals(photo,call("/items/$id/photo").getString("hash"))
    }
}
