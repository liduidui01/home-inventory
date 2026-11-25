package app.homeinventory

import android.Manifest
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.util.concurrent.Executors

/** One durable next alarm; daily groups are computed from the current database, never WebView timers. */
internal object HouseholdNotifications {
    const val CHANNEL="household-due-v1"
    const val ACTION="app.homeinventory.DUE_ALARM"
    private const val REQUEST=1500
    val executor=Executors.newSingleThreadExecutor()
    private fun prefs(context:Context)=context.getSharedPreferences("household-local-notifications",Context.MODE_PRIVATE)
    private fun alarms(context:Context)=context.getSystemService(AlarmManager::class.java)
    private fun pending(context:Context)=PendingIntent.getBroadcast(context,REQUEST,Intent(context,HouseholdReminderReceiver::class.java).setAction(ACTION),PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    fun channel(context:Context){context.getSystemService(NotificationManager::class.java).createNotificationChannel(NotificationChannel(CHANNEL,"物品到期与家庭事项",NotificationManager.IMPORTANCE_HIGH).apply{description="按照每条记录设定的时刻提醒"})}
    fun status(context:Context):JSONObject {
        channel(context)
        val allowed=NotificationManagerCompat.from(context).areNotificationsEnabled()&&(Build.VERSION.SDK_INT<33||ContextCompat.checkSelfPermission(context,Manifest.permission.POST_NOTIFICATIONS)==PackageManager.PERMISSION_GRANTED)
        val channelAllowed=context.getSystemService(NotificationManager::class.java).getNotificationChannel(CHANNEL)?.importance!=NotificationManager.IMPORTANCE_NONE
        return HouseholdStore.json("enabled" to prefs(context).getBoolean("enabled",false),"permission" to if(allowed&&channelAllowed)"granted" else if(!prefs(context).getBoolean("permission_requested",false)&&Build.VERSION.SDK_INT>=33)"prompt" else "denied","exact" to (Build.VERSION.SDK_INT<31||alarms(context).canScheduleExactAlarms()))
    }
    fun setEnabled(context:Context,enabled:Boolean){prefs(context).edit().putBoolean("enabled",enabled).apply();rebuild(context)}
    fun requested(context:Context){prefs(context).edit().putBoolean("permission_requested",true).apply()}
    data class Entry(val key:String,val name:String,val due:String,val start:LocalDate,val time:LocalTime)
    fun entries(state:JSONObject):List<Entry> {
        val result=ArrayList<Entry>()
        state.getJSONArray("items").objects().filter{it.value("archived_at")==null&&it.value("due_date")!=null}.forEach{
            val due=it.getString("due_date");val time=it.optString("reminder_time","09:00")
            result.add(Entry("item:${it.getLong("id")}:$due:${it.getLong("reminder_days")}:$time",it.getString("name"),due,LocalDate.parse(due).minusDays(it.getLong("reminder_days")),LocalTime.parse(time)))
        }
        state.getJSONArray("reminders").objects().filter{it.getInt("done")==0&&it.getString("due_date").isNotEmpty()&&it.optString("reminder_time").isNotEmpty()}.forEach{
            val due=it.getString("due_date");val time=it.optString("reminder_time","09:00")
            result.add(Entry("reminder:${it.getLong("id")}:$due:${it.getLong("reminder_days")}:$time",it.getString("name"),due,LocalDate.parse(due).minusDays(it.getLong("reminder_days")),LocalTime.parse(time)))
        }
        return result
    }
    fun nextAt(entries:List<Entry>,now:ZonedDateTime,delivered:JSONObject=JSONObject()):Long? = entries.minOfOrNull { entry ->
        var date=maxOf(now.toLocalDate(),entry.start)
        var candidate=date.atTime(entry.time).atZone(now.zone)
        if(!candidate.isAfter(now)||delivered.optString(entry.key)==date.toString()){date=date.plusDays(1);candidate=date.atTime(entry.time).atZone(now.zone)}
        candidate.toInstant().toEpochMilli()
    }
    fun dueAt(entries:List<Entry>,at:ZonedDateTime,delivered:JSONObject):List<Entry> = entries.filter{
        it.start<=at.toLocalDate()&&it.time<=at.toLocalTime()&&delivered.optString(it.key)!=at.toLocalDate().toString()
    }
    @Synchronized fun rebuild(context:Context,clearDisplayed:Boolean=true) {
        channel(context);alarms(context).cancel(pending(context))
        if(clearDisplayed)context.getSystemService(NotificationManager::class.java).cancelAll()
        val preferences=prefs(context)
        if(!preferences.getBoolean("enabled",false)||status(context).optString("permission")!="granted"){preferences.edit().remove("scheduled_at").apply();return}
        try{
            val rows=HouseholdStore(context).use{entries(it.state())}
            val old=try{JSONObject(preferences.getString("delivered","{}")?:"{}")}catch(e:Exception){JSONObject()}
            val keys=rows.map{it.key}.toSet();old.keys().asSequence().toList().filter{it !in keys}.forEach{old.remove(it)}
            val next=nextAt(rows,ZonedDateTime.now(ZoneId.systemDefault()),old)
            preferences.edit().putString("delivered",old.toString()).apply()
            if(next==null){preferences.edit().remove("scheduled_at").apply();return}
            preferences.edit().putLong("scheduled_at",next).apply()
            val manager=alarms(context)
            if(Build.VERSION.SDK_INT<31||manager.canScheduleExactAlarms()){
                try{manager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,next,pending(context))}
                catch(e:SecurityException){manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,next,pending(context))}
            }else manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,next,pending(context))
        }catch(e:Exception){preferences.edit().remove("scheduled_at").apply()}
    }
    @Synchronized fun deliver(context:Context) {
        val preferences=prefs(context)
        val scheduled=preferences.getLong("scheduled_at",0)
        if(scheduled<=0||!preferences.getBoolean("enabled",false)||status(context).optString("permission")!="granted")return
        val now=System.currentTimeMillis();if(now+1000<scheduled)return
        val at=Instant.ofEpochMilli(now).atZone(ZoneId.systemDefault())
        val old=try{JSONObject(preferences.getString("delivered","{}")?:"{}")}catch(e:Exception){JSONObject()}
        val rows=dueAt(HouseholdStore(context).use{entries(it.state())},at,old)
        if(rows.isNotEmpty()){
            rows.forEach{old.put(it.key,at.toLocalDate().toString())};preferences.edit().putString("delivered",old.toString()).apply()
            val intent=Intent(context,MainActivity::class.java).putExtra("household_reminder_route",true).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            val tap=PendingIntent.getActivity(context,REQUEST,intent,PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
            val names=rows.take(5).joinToString("、"){it.name}
            val details=rows.take(12).joinToString("\n"){"${it.name} · ${it.due} 到期"}
            val notification=NotificationCompat.Builder(context,CHANNEL).setSmallIcon(app.homeinventory.R.drawable.ic_household_monochrome)
                .setContentTitle("有 ${rows.size} 条到期提醒").setContentText(names).setStyle(NotificationCompat.BigTextStyle().bigText(details))
                .setContentIntent(tap).setAutoCancel(true).setPriority(NotificationCompat.PRIORITY_HIGH).build()
            try{NotificationManagerCompat.from(context).notify(REQUEST,notification)}catch(ignored:SecurityException){}
        }
        rebuild(context,false)
    }
}

class HouseholdReminderReceiver:BroadcastReceiver() {
    override fun onReceive(context:Context,intent:Intent){
        val pending=goAsync()
        HouseholdNotifications.executor.execute{try{if(intent.action==HouseholdNotifications.ACTION)HouseholdNotifications.deliver(context.applicationContext) else HouseholdNotifications.rebuild(context.applicationContext)}catch(ignored:Exception){}finally{pending.finish()}}
    }
}
