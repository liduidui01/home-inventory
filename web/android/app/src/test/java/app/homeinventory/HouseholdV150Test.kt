package app.homeinventory

import android.app.AlarmManager
import android.app.NotificationManager
import android.content.Context
import android.graphics.Bitmap
import android.util.Base64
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
import org.robolectric.annotation.GraphicsMode
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode
import java.io.ByteArrayOutputStream
import java.io.File
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZonedDateTime

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class HouseholdV150Test {
    private lateinit var context:Context
    private lateinit var store:HouseholdStore
    private lateinit var name:String
    private fun obj(vararg fields:Pair<String,Any?>)=HouseholdStore.json(*fields)
    private fun call(path:String,method:String="GET",body:JSONObject=JSONObject(),status:Int=200):JSONObject {
        val response=store.request(path,method,body);assertEquals(response.toString(),status,response.getInt("status"));return JSONObject(response.getString("content"))
    }
    private fun item(data:JSONObject=obj("name" to "合成物品","quantity" to 2)):Long=call("/items","POST",data,201).getLong("id")
    private fun jpeg():JSONObject {
        val bytes=javaClass.getResourceAsStream("/fixtures/plain.jpg")!!.use{it.readBytes()}
        return obj("mime" to "image/jpeg","data" to Base64.encodeToString(bytes,Base64.NO_WRAP))
    }
    private fun document():JSONObject=obj("format" to "household-import","version" to 1,
        "metadata" to JSONArray().put(obj("kind" to "location","value" to "客厅")),
        "items" to JSONArray().put(obj("key" to "cup","name" to "合成杯子","quantity" to 2,"min_quantity" to 2,"unit" to "毫升","purchased_date" to "不是日期","reminder_time" to "12:30","category" to "新奇分类")),
        "reminders" to JSONArray().put(obj("name" to "更换滤芯","due_date" to "2027-01-01","reminder_time" to "15:20")),
        "lists" to JSONArray().put(obj("name" to "出门","entries" to JSONArray().put(obj("title" to "杯子","item_key" to "cup")))))
    @Before fun create(){context=ApplicationProvider.getApplicationContext();name="v150-${HouseholdStore.randomId()}.db";store=HouseholdStore(context,name)}
    @After fun close(){store.close();listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()}}
    @Test fun phpAndAndroidNormalizeTheSameHouseholdDocument(){
        val document=JSONObject(javaClass.getResourceAsStream("/fixtures/household-import.json")!!.bufferedReader().use{it.readText()})
        val expected=JSONObject(javaClass.getResourceAsStream("/fixtures/php-import-preview.json")!!.bufferedReader().use{it.readText()})
        val actual=call("/household-import/preview","POST",obj("document" to document))
        assertEquals(expected.getString("source_hash"),actual.getString("source_hash"))
        assertEquals(HouseholdImport.canonical(expected.getJSONObject("records")),HouseholdImport.canonical(actual.getJSONObject("records")))
        assertEquals(expected.getString("hash"),actual.getString("hash"))
    }
    @Test fun installedSchemaTwoMigratesWithoutLosingHouseholdData(){
        val oldName="old-${HouseholdStore.randomId()}.db";val file=File(context.filesDir,oldName)
        android.database.sqlite.SQLiteDatabase.openOrCreateDatabase(file,null).use{db->
            val schema=context.assets.open("schema.sql").bufferedReader().use{it.readText()}.replace("reminder_time TEXT NOT NULL DEFAULT '09:00',","")
            schema.split(';').map{it.trim()}.filter{it.isNotEmpty()&&!it.startsWith("CREATE TABLE IF NOT EXISTS item_photos")&&!it.startsWith("CREATE TABLE IF NOT EXISTS import_batches")&&!it.startsWith("PRAGMA user_version")}.forEach{db.execSQL(it)}
            db.execSQL("INSERT INTO members(id,name,joined_at) VALUES(1,'历史用户','2026-01-01')")
            db.execSQL("INSERT INTO items(name,quantity,unit) VALUES('历史物品',2.5,'千克')");db.version=2
        }
        try{HouseholdStore(context,oldName).use{migrated->
            val item=migrated.state().getJSONArray("items").getJSONObject(0);assertEquals("历史物品",item.getString("name"));assertEquals(2.5,item.getDouble("quantity"),0.0);assertEquals("千克",item.getString("unit"));assertEquals("09:00",item.getString("reminder_time"));assertEquals(0,migrated.backup().getJSONObject("data").getJSONArray("item_photos").length())
        }}finally{listOf(oldName,"$oldName-journal","$oldName-wal","$oldName-shm").forEach{File(context.filesDir,it).delete()}}
    }
    @Test fun deniedNotificationPermissionKeepsDataUsableAndSchedulesNoAlarm(){
        Shadows.shadowOf(context as android.app.Application).denyPermissions(android.Manifest.permission.POST_NOTIFICATIONS)
        val before=store.revision();HouseholdNotifications.requested(context);HouseholdNotifications.setEnabled(context,true)
        val status=HouseholdNotifications.status(context);assertTrue(status.getBoolean("enabled"));assertEquals("denied",status.getString("permission"));assertEquals(0,Shadows.shadowOf(context.getSystemService(AlarmManager::class.java)).scheduledAlarms.size)
        item();assertNotEquals(before,store.revision());HouseholdNotifications.setEnabled(context,false);assertFalse(HouseholdNotifications.status(context).getBoolean("enabled"))
    }
    @Test fun unitsRemainFreeTextAndKeepOldUnitsAfterListRemoval(){
        item(obj("name" to "面粉","unit" to "千克"))
        call("/settings","PUT",obj("family_name" to "合成家庭","units" to JSONArray(listOf("袋","米","袋"))))
        assertEquals(listOf("袋","米"),store.state().getJSONArray("units").values());assertEquals("千克",store.state().getJSONArray("items").getJSONObject(0).getString("unit"))
        call("/settings","PUT",obj("family_name" to "合成家庭"));assertEquals(2,store.state().getJSONArray("units").length())
    }
    @Test fun batchRollsBackMissingOrInapplicableIdsAndClearRejectsChangedSet(){
        val a=item();val b=item();val before=store.revision()
        call("/items/batch","POST",obj("operation" to "archive","ids" to JSONArray(listOf(a,999999))),422);assertEquals(before,store.revision())
        call("/items/batch","POST",obj("operation" to "archive","ids" to JSONArray(listOf(a,b,a))))
        call("/items/clear-archive","POST",obj("expected_ids" to JSONArray(listOf(a))),422);assertEquals(2,store.state().getJSONArray("items").length())
        call("/items/clear-archive","POST",obj("expected_ids" to JSONArray(listOf(a,b))));assertEquals(0,store.state().getJSONArray("items").length())
    }
    @Test fun photoIsAtomicExcludedFromStateAndRoundTripsThroughRecovery(){
        val photo=jpeg();val id=item(obj("name" to "带图物品","photo" to photo));val received=call("/items/$id/photo")
        assertEquals(photo.getString("data"),received.getString("data"));assertFalse(store.state().toString().contains(photo.getString("data")))
        val original=store.backup();assertEquals(4,original.getInt("version"));val initial=store.revision()
        val other=JSONObject(original.toString());other.getJSONObject("data").getJSONArray("items").getJSONObject(0).put("name","另一份物品");other.getJSONObject("data").put("item_photos",JSONArray())
        store.applySnapshot(HouseholdStore.randomId(),initial,other,"电脑");call("/items/$id/photo",status=404)
        store.undoSnapshot(store.revision());assertEquals(received.getString("hash"),call("/items/$id/photo").getString("hash"))
        val bad=obj("name" to "不能留下半个物品","photo" to obj("mime" to "image/jpeg","data" to "bm90LWltYWdl"))
        val before=store.revision();call("/items","POST",bad,422);assertEquals(before,store.revision())
        call("/items/$id/archive","POST");call("/items/$id","DELETE");assertEquals(0,store.backup().getJSONObject("data").getJSONArray("item_photos").length())
    }
    @Test fun oversizedAndMetadataBearingPhotosAreRejected(){
        val id=item();val original=jpeg();val bytes=Base64.decode(original.getString("data"),Base64.NO_WRAP)
        val tagged=bytes.copyOfRange(0,2)+byteArrayOf(0xff.toByte(),0xe1.toByte(),0,8)+"Exif00".toByteArray()+bytes.copyOfRange(2,bytes.size)
        call("/items/$id/photo","PUT",obj("mime" to "image/jpeg","data" to Base64.encodeToString(tagged,Base64.NO_WRAP)),422)
        call("/items/$id/photo","PUT",obj("mime" to "image/jpeg","data" to Base64.encodeToString(ByteArray(98305),Base64.NO_WRAP)),422)
        assertEquals(0,store.backup().getJSONObject("data").getJSONArray("item_photos").length())
    }
    @Test fun aiFilesAppendAllSectionsIgnoreBadOptionalValuesAndDeduplicate(){
        item();val document=document();val preview=call("/household-import/preview","POST",obj("document" to document));assertEquals(0,preview.getJSONArray("errors").length());assertTrue(preview.getJSONArray("warnings").length()>=2)
        assertEquals(1,preview.getJSONObject("summary").getInt("list_entries"));call("/household-import/commit","POST",obj("document" to document,"hash" to preview.getString("hash")))
        val state=store.state();assertEquals(2,state.getJSONArray("items").length());val cup=state.getJSONArray("items").objects().find{it.getString("name")=="合成杯子"}!!
        assertEquals("未分类",cup.getString("category"));assertTrue(cup.getBoolean("low_stock"));assertTrue(cup.isNull("purchased_date"));assertEquals("12:30",cup.getString("reminder_time"))
        assertEquals(cup.getLong("id"),state.getJSONArray("lists").getJSONObject(0).getJSONArray("entries").getJSONObject(0).getLong("item_id"))
        val again=call("/household-import/preview","POST",obj("document" to document));assertTrue(again.getBoolean("duplicate"));assertTrue(call("/household-import/commit","POST",obj("document" to document,"hash" to again.getString("hash"))).getBoolean("skipped"));assertEquals(2,store.state().getJSONArray("items").length())
    }
    @Test fun aiRequiredErrorsAndStalePreviewNeverWrite(){
        val document=document();document.getJSONArray("items").getJSONObject(0).remove("quantity")
        val before=store.revision();val preview=call("/household-import/preview","POST",obj("document" to document));assertFalse(preview.getBoolean("can_commit"));assertTrue(preview.getJSONArray("errors").length()>0)
        call("/household-import/commit","POST",obj("document" to document,"hash" to preview.getString("hash")),422);assertEquals(before,store.revision())
        val valid=document();val p=call("/household-import/preview","POST",obj("document" to valid));valid.getJSONArray("items").getJSONObject(0).put("name","改名")
        call("/household-import/commit","POST",obj("document" to valid,"hash" to p.getString("hash")),422);assertEquals(before,store.revision())
    }
    @Test fun oldBackupUsesDefaultTimeAndClearsNewContent(){
        item(obj("name" to "旧物品","reminder_time" to "21:30","photo" to jpeg()))
        val old=store.backup().put("version",2);val data=old.getJSONObject("data");data.remove("item_photos");data.remove("import_batches");data.getJSONArray("items").objects().forEach{it.remove("reminder_time")}
        store.restore(old);assertEquals("09:00",store.state().getJSONArray("items").getJSONObject(0).getString("reminder_time"));assertEquals(0,store.backup().getJSONObject("data").getJSONArray("item_photos").length())
    }
    @Test fun renewalPreservesIndividualReminderTime(){
        val id=call("/reminders","POST",obj("name" to "滤芯","due_date" to "2026-10-29","reminder_time" to "18:45"),201).getLong("id")
        call("/reminders/$id/complete","POST",obj("renew_date" to "2027-10-29"));assertTrue(store.state().getJSONArray("reminders").objects().all{it.getString("reminder_time")=="18:45"})
    }
    @Test fun notificationScheduleUsesIndividualTimesStartWindowAndNextDay(){
        val zone=ZoneId.of("Asia/Shanghai");val now=ZonedDateTime.of(2026,10,29,8,0,0,0,zone)
        val a=HouseholdNotifications.Entry("item:1","牛奶","2026-11-01",LocalDate.of(2026,10,29),LocalTime.of(9,30))
        val b=a.copy(key="reminder:2",time=LocalTime.of(18,45));assertEquals(now.withHour(9).withMinute(30).toInstant().toEpochMilli(),HouseholdNotifications.nextAt(listOf(a,b),now))
        assertEquals(now.withHour(18).withMinute(45).toInstant().toEpochMilli(),HouseholdNotifications.nextAt(listOf(a,b),now.withHour(10)))
        assertEquals(now.plusDays(1).withHour(9).withMinute(30).toInstant().toEpochMilli(),HouseholdNotifications.nextAt(listOf(a),now.withHour(10)))
        assertEquals(now.plusDays(3).withHour(9).withMinute(30).toInstant().toEpochMilli(),HouseholdNotifications.nextAt(listOf(a.copy(start=now.toLocalDate().plusDays(3))),now))
    }
    @Test fun lateAlarmCollectsTodayDueGroupsOnceWithoutEarlyOrHistoricalFlood(){
        val now=ZonedDateTime.of(2026,10,29,10,30,0,0,ZoneId.of("Asia/Shanghai"))
        fun entry(key:String,time:String)=HouseholdNotifications.Entry(key,key,"2026-10-29",now.toLocalDate().minusDays(7),LocalTime.parse(time))
        val rows=listOf(entry("nine","09:00"),entry("ten","10:00"),entry("eleven","11:00"))
        val delivered=obj("nine" to "2026-10-28")
        val due=HouseholdNotifications.dueAt(rows,now,delivered);assertEquals(listOf("nine","ten"),due.map{it.key})
        due.forEach{delivered.put(it.key,now.toLocalDate().toString())};assertTrue(HouseholdNotifications.dueAt(rows,now,delivered).isEmpty())
        assertEquals(listOf("eleven"),HouseholdNotifications.dueAt(rows,now.withHour(11),delivered).map{it.key})
        assertEquals(1,HouseholdNotifications.dueAt(rows,now.plusDays(1).withHour(9),delivered).size)
    }
    @Test fun archivedItemsAndCompletedRemindersNeverSchedule(){
        val a=item(obj("name" to "牛奶","due_date" to "2026-11-01"));val b=call("/reminders","POST",obj("name" to "换滤芯","due_date" to "2026-11-01","reminder_time" to "09:00"),201).getLong("id")
        assertEquals(2,HouseholdNotifications.entries(store.state()).size);call("/items/$a/archive","POST");call("/reminders/$b/complete","POST");assertTrue(HouseholdNotifications.entries(store.state()).isEmpty())
    }
    @Test fun binarySafExportValidatesEncodingAndNeverKeepsLargeContentInOptions(){
        val cache=ExportCache(context);val options=obj("encoding" to "base64","content" to "UEsDBA==")
        val file=cache.prepare(options);try{assertArrayEquals(byteArrayOf(80,75,3,4),file.readBytes());assertFalse(options.has("content"))}finally{file.delete()}
        listOf("not*base64","AAA","=AAA").forEach{try{cache.prepare(obj("encoding" to "base64","content" to it));fail("must reject bad base64")}catch(expected:IllegalArgumentException){}}
    }
}
