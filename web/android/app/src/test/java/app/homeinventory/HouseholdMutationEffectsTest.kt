package app.homeinventory

import android.Manifest
import android.app.AlarmManager
import android.app.Application
import android.app.NotificationManager
import android.content.Context
import android.content.ContextWrapper
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.test.core.app.ApplicationProvider
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode
import java.io.File
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZonedDateTime

/** Real synthetic SQLite state and scheduler, without the user's database or notification preferences. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdMutationEffectsTest {
    private lateinit var context:Context
    private lateinit var owned:File
    private lateinit var store:HouseholdStore
    private val prefs get()=context.getSharedPreferences("household-local-notifications",Context.MODE_PRIVATE)
    private val manager get()=context.getSystemService(NotificationManager::class.java)
    private val alarms get()=Shadows.shadowOf(context.getSystemService(AlarmManager::class.java)).scheduledAlarms
    private fun obj(vararg pairs:Pair<String,Any?>)=HouseholdStore.json(*pairs)
    private fun raw(path:String,method:String="GET",body:JSONObject=obj(),status:Int=200):JSONObject {
        val result=store.request(path,method,body)
        assertEquals(result.toString(),status,result.getInt("status"))
        return result
    }
    private fun content(result:JSONObject)=JSONObject(result.getString("content"))
    private fun dispatch(path:String,method:String="GET",body:JSONObject=obj(),status:Int=200):JSONObject {
        val response=raw(path,method,body,status)
        if(HouseholdMutationEffects.shouldRebuild(path,method,response))HouseholdNotifications.rebuild(context)
        return response
    }
    private fun gen()=content(raw("/ai/context")).getString("generation")
    private fun plan(id:Long,changes:JSONObject)=obj("version" to 2,"generation" to gen(),"operation" to "update_items","updates" to JSONArray().put(obj("id" to id,"changes" to changes)))
    private fun prepared(plan:JSONObject,id:String):JSONObject {
        val preview=content(raw("/ai/actions/preview","POST",plan))
        return JSONObject(plan.toString()).put("request_id",id).put("preview_hash",preview.getString("hash"))
    }
    private fun item():Long=content(dispatch("/items","POST",obj("name" to "合成提醒物品","quantity" to 2,"due_date" to LocalDate.now(ZoneId.systemDefault()).plusDays(10).toString(),"reminder_days" to 0,"reminder_time" to "18:30"),201)).getLong("id")
    private fun displayed(){
        manager.notify(77,NotificationCompat.Builder(context,HouseholdNotifications.CHANNEL).setSmallIcon(app.homeinventory.R.drawable.ic_household_monochrome).setContentTitle("合成仍有效通知").build())
        assertTrue(manager.activeNotifications.any{it.id==77})
    }
    private fun assertDisplayed(){assertTrue("Read-only, repeated and cancelled operations must preserve displayed notifications",manager.activeNotifications.any{it.id==77})}
    @Before fun setup(){
        val base=ApplicationProvider.getApplicationContext<Application>()
        owned=File(base.cacheDir,"stage7-effects-${HouseholdStore.randomId()}").apply{mkdirs()}
        context=object:ContextWrapper(base){override fun getFilesDir():File=owned}
        prefs.edit().clear().commit()
        Shadows.shadowOf(base).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        store=HouseholdStore(context)
        HouseholdNotifications.setEnabled(context,true)
    }
    @After fun cleanup(){store.close();HouseholdNotifications.setEnabled(context,false);prefs.edit().clear().commit();owned.deleteRecursively()}

    @Test fun aiSchedulingRequiresSuccessfulActualCommitOrUndo(){
        fun response(flag:Any?=true)=obj("status" to 200,"content" to obj("status" to "committed").toString(),"business_changed" to flag)
        for(path in listOf("/ai/actions/commit","/ai/actions/nonce/undo")){
            assertTrue(HouseholdMutationEffects.shouldRebuild(path,"POST",response()))
            for(flag in listOf(false,null,"true",1))assertFalse(HouseholdMutationEffects.shouldRebuild(path,"POST",response(flag)))
            assertFalse(HouseholdMutationEffects.shouldRebuild(path,"POST",obj("status" to 200,"content" to "{}")))
        }
        for(path in listOf("/ai/query","/ai/context","/ai/actions/preview","/ai/actions/nonce/cancel","/ai/actions/nonce"))assertFalse(HouseholdMutationEffects.shouldRebuild(path,"POST",response()))
        assertFalse(HouseholdMutationEffects.shouldRebuild("/ai/actions/commit","GET",response()))
    }
    @Test fun malformedOrFailedResponsesCannotClearNotifications(){
        for(status in listOf(0,199,300,400,409,422,500,"200",200.0))assertFalse(HouseholdMutationEffects.shouldRebuild("/ai/actions/commit","POST",obj("status" to status,"business_changed" to true)))
        assertFalse(HouseholdMutationEffects.shouldRebuild("/ai/actions/commit","POST",obj("status" to 200,"content" to obj("business_changed" to true).toString())))
        assertFalse(HouseholdMutationEffects.shouldRebuild("/ai/unsupported","POST",obj("status" to 200,"business_changed" to true)))
    }
    @Test fun ordinaryManualImportAndRestoreTriggersKeepTheirExistingRules(){
        val ok=obj("status" to 200,"content" to "{}")
        for(path in listOf("/items/1","/items/batch","/household-import/commit","/backup/restore","/sync/undo"))assertTrue(HouseholdMutationEffects.shouldRebuild(path,"POST",ok))
        for(path in listOf("/state","/backup","/items/1/photo"))assertFalse(HouseholdMutationEffects.shouldRebuild(path,"GET",ok))
        assertFalse(HouseholdMutationEffects.shouldRebuild("/household-import/preview","POST",ok))
        assertFalse(HouseholdMutationEffects.shouldRebuild("/state","HEAD",ok))
    }
    @Test fun changingDueTimeRebuildsFromActualPersistedValuesAndUndoRestoresSchedule(){
        val id=item();val originalAt=prefs.getLong("scheduled_at",0);assertTrue(originalAt>0)
        val due=LocalDate.now(ZoneId.systemDefault()).plusDays(4).toString()
        val body=prepared(plan(id,obj("due_date" to due,"reminder_time" to "07:45","reminder_days" to 1)),"change_time")
        displayed();val applied=dispatch("/ai/actions/commit","POST",body)
        assertTrue(applied.getBoolean("business_changed"));assertFalse(manager.activeNotifications.any{it.id==77})
        val entries=HouseholdNotifications.entries(store.state());assertEquals(1,entries.size);assertEquals(due,entries[0].due);assertEquals("07:45",entries[0].time.toString())
        val expected=HouseholdNotifications.nextAt(entries,ZonedDateTime.now(ZoneId.systemDefault()))
        assertEquals(expected,prefs.getLong("scheduled_at",0));assertNotEquals(originalAt,prefs.getLong("scheduled_at",0))
        val undone=dispatch("/ai/actions/change_time/undo","POST",obj("generation" to body.getString("generation")))
        assertTrue(undone.getBoolean("business_changed"));assertEquals(originalAt,prefs.getLong("scheduled_at",0))
        displayed();val repeated=dispatch("/ai/actions/change_time/undo","POST",obj("generation" to body.getString("generation")))
        assertFalse(repeated.getBoolean("business_changed"));assertDisplayed()
    }
    @Test fun archiveAndUndoRemoveAndRestoreExactlyTheCurrentReminderEntry(){
        val id=item();val original=HouseholdNotifications.entries(store.state()).single();val originalAt=prefs.getLong("scheduled_at",0)
        val plan=obj("version" to 2,"generation" to gen(),"operation" to "archive_items","ids" to JSONArray().put(id))
        val body=prepared(plan,"archive_reminder")
        assertTrue(dispatch("/ai/actions/commit","POST",body).getBoolean("business_changed"))
        assertTrue(HouseholdNotifications.entries(store.state()).isEmpty());assertEquals(0L,prefs.getLong("scheduled_at",0));assertTrue(alarms.isEmpty())
        val result=dispatch("/ai/actions/archive_reminder/undo","POST",obj("generation" to body.getString("generation")))
        assertTrue(result.getBoolean("business_changed"));assertEquals(original,HouseholdNotifications.entries(store.state()).single());assertEquals(originalAt,prefs.getLong("scheduled_at",0))
    }
    @Test fun legacyAiRegistrationAndUndoKeepExactlyOneSchedulingEffect(){
        val document=obj("format" to "household-import","version" to 1,"metadata" to JSONArray(),"items" to JSONArray().put(obj("name" to "旧流程合成物品","quantity" to 1,"due_date" to LocalDate.now(ZoneId.systemDefault()).plusDays(6).toString(),"reminder_days" to 0,"reminder_time" to "12:10")))
        val source=obj("generation" to gen(),"mode" to "daily","document" to document)
        val preview=raw("/ai/actions/preview","POST",source);assertFalse(preview.getBoolean("business_changed"))
        val body=JSONObject(source.toString()).put("request_id","legacy_notifications").put("preview_hash",content(preview).getString("hash"))
        assertTrue(dispatch("/ai/actions/commit","POST",body).getBoolean("business_changed"));assertTrue(prefs.getLong("scheduled_at",0)>0)
        displayed();assertFalse(dispatch("/ai/actions/commit","POST",body).getBoolean("business_changed"));assertDisplayed()
        val undo=obj("generation" to source.getString("generation"))
        assertTrue(dispatch("/ai/actions/legacy_notifications/undo","POST",undo).getBoolean("business_changed"));assertEquals(0L,prefs.getLong("scheduled_at",0));assertTrue(alarms.isEmpty())
        displayed();assertFalse(dispatch("/ai/actions/legacy_notifications/undo","POST",undo).getBoolean("business_changed"));assertDisplayed()
    }
    @Test fun previewReplayCancellationAndFailedTransactionPreserveExistingAlarmAndNotification(){
        val id=item();val body=prepared(plan(id,obj("quantity" to 3)),"successful_first")
        dispatch("/ai/actions/commit","POST",body)
        displayed();val scheduled=prefs.getLong("scheduled_at",0);val delivered=prefs.getString("delivered",null)
        val replay=dispatch("/ai/actions/commit","POST",body);assertFalse(replay.getBoolean("business_changed"));assertDisplayed()
        val unchangedPlan=plan(id,obj("quantity" to 3));val unchangedPreview=dispatch("/ai/actions/preview","POST",unchangedPlan)
        assertFalse(unchangedPreview.getBoolean("business_changed"));assertFalse(content(unchangedPreview).getBoolean("can_commit"));assertDisplayed()
        dispatch("/ai/query","POST",obj("version" to 1,"generation" to gen(),"query" to obj("ids" to JSONArray().put(id))))
        val cancelledPlan=plan(id,obj("quantity" to 4))
        val cancellation=dispatch("/ai/actions/not_sent/cancel","POST",cancelledPlan);assertFalse(cancellation.getBoolean("business_changed"));assertTrue(content(cancellation).getBoolean("cancelled"));assertDisplayed()
        val invalid=prepared(plan(id,obj("quantity" to 5)),"failing_write")
        store.exec("CREATE TRIGGER synthetic_notification_failure BEFORE INSERT ON item_history BEGIN SELECT RAISE(ABORT,'synthetic only'); END")
        val failure=dispatch("/ai/actions/commit","POST",invalid,422);assertFalse(failure.optBoolean("business_changed",false));assertDisplayed()
        store.exec("DROP TRIGGER synthetic_notification_failure")
        assertEquals(scheduled,prefs.getLong("scheduled_at",0));assertEquals(delivered,prefs.getString("delivered",null));assertEquals(1,alarms.size)
        assertEquals(3.0,store.state().getJSONArray("items").getJSONObject(0).getDouble("quantity"),0.0)
    }
    @Test fun localNotificationPermissionAndEnablementAreNotChangedByAiWrites(){
        val id=item()
        if(Build.VERSION.SDK_INT>=33)Shadows.shadowOf(ApplicationProvider.getApplicationContext<Application>()).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        else HouseholdNotifications.setEnabled(context,false)
        val enabled=prefs.getBoolean("enabled",false)
        dispatch("/ai/actions/commit","POST",prepared(plan(id,obj("quantity" to 6)),"no_permission"))
        assertEquals(enabled,prefs.getBoolean("enabled",false));assertEquals(0L,prefs.getLong("scheduled_at",0));assertTrue(alarms.isEmpty())
        assertEquals(6.0,store.state().getJSONArray("items").getJSONObject(0).getDouble("quantity"),0.0)
    }
}
