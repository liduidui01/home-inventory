package app.homeinventory

import android.net.Uri
import app.homeinventory.HouseholdStore.Companion.json
import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.temporal.ChronoUnit

/** SQLite timestamps are UTC. Scheduled dates are already household calendar dates. */
internal class HouseholdTimeline(private val store: HouseholdStore, private val zone: ZoneId) {
    fun read(uri: Uri): JSONObject {
        val today = LocalDate.now(zone)
        val view = uri.getQueryParameter("view") ?: "entries"
        require(view == "entries" || view == "markers") { "无效的日历视图" }
        val from = date(uri.getQueryParameter("from")) ?: today
        val to = date(uri.getQueryParameter("to")) ?: from
        require(ChronoUnit.DAYS.between(from, to) in 0L..(if (view == "markers") 41L else 6L)) {
            "日期范围过大或顺序不正确"
        }
        val start = from.atStartOfDay(zone).toInstant().toString()
        val end = to.plusDays(1).atStartOfDay(zone).toInstant().toString()
        val events = JSONArray()
        val dates = sortedSetOf<String>()
        val stock = store.query(
            """
            SELECT 'created' AS kind, i.id AS source_id, i.id AS entity_id, i.name,
                   i.location AS detail, datetime(i.created_at) AS stamp
            FROM items i WHERE datetime(i.created_at) >= datetime(?) AND datetime(i.created_at) < datetime(?)
            UNION ALL
            SELECT h.action, h.id, i.id, i.name, h.detail, datetime(h.created_at)
            FROM item_history h JOIN items i ON i.id=h.item_id
            WHERE h.action IN ('consume','archive','restock')
              AND datetime(h.created_at) >= datetime(?) AND datetime(h.created_at) < datetime(?)
            ORDER BY stamp DESC, source_id DESC, kind
            """.trimIndent(), start, end, start, end
        )
        for (row in stock.objects()) {
            val stamp = localStamp(row.getString("stamp"))
            val day = stamp.toLocalDate().toString()
            dates.add(day)
            if (view == "entries") {
                val kind = row.getString("kind")
                events.put(json("key" to "$kind:${row.getLong("source_id")}", "kind" to kind,
                    "id" to row.getLong("entity_id"), "date" to day,
                    "time" to stamp.toLocalTime().toString().take(5), "name" to row.getString("name"),
                    "detail" to row.getString("detail")))
            }
        }
        val completed = store.query(
            """
            SELECT l.id AS log_id, r.id, r.name, r.note, l.scheduled_date,
                   datetime(l.completed_at) AS stamp
            FROM reminder_logs l JOIN reminders r ON r.id=l.reminder_id
            WHERE l.scheduled_date BETWEEN ? AND ?
               OR (datetime(l.completed_at)>=datetime(?) AND datetime(l.completed_at)<datetime(?))
            ORDER BY l.id DESC
            """.trimIndent(), from, to, start, end
        )
        for (row in completed.objects()) {
            val stamp = row.value("stamp")?.toString()?.let(::localStamp)
            val scheduled = row.getString("scheduled_date")
            val actual = stamp?.toLocalDate()?.toString()
            for (day in setOfNotNull(scheduled.takeIf(String::isNotEmpty),actual)) {
                if (day < from.toString() || day > to.toString()) continue
                dates.add(day)
                if (view == "entries") {
                    events.put(json("key" to "completed:${row.getLong("log_id")}", "kind" to "completed",
                        "id" to row.getLong("id"), "date" to day, "time" to stamp?.toLocalTime()?.toString()?.take(5).orEmpty(),
                        "name" to row.getString("name"), "note" to row.getString("note"),
                        "logId" to row.getLong("log_id"), "completedDate" to actual,"scheduledDate" to scheduled))
                }
            }
        }
        return json("today" to today.toString(), "dates" to JSONArray(dates.toList()), "entries" to events)
    }

    private fun date(value: String?): LocalDate? {
        if (value == null) return null
        require(Regex("\\d{4}-\\d{2}-\\d{2}").matches(value)) { "请选择有效日期" }
        return try { LocalDate.parse(value).also { require(it.year >= 1) } }
        catch (_: java.time.DateTimeException) { throw IllegalArgumentException("请选择有效日期") }
    }

    private fun localStamp(utc: String) =
        LocalDateTime.parse(utc.replace(' ', 'T')).atOffset(ZoneOffset.UTC).atZoneSameInstant(zone)
}
