package app.homeinventory

import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteException
import org.json.JSONArray
import org.json.JSONObject
import java.io.Closeable
import java.io.File
import java.math.BigDecimal
import java.math.RoundingMode
import java.security.MessageDigest
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.UUID

/** Native schema-4 household store. Every public operation is serialized, never a network wait. */
class HouseholdStore(private val context: Context, name: String = "household.db") : Closeable {
    private val db: SQLiteDatabase
    private var aiBusinessMutationSerial=0L
    internal fun markAiBusinessChanged(){aiBusinessMutationSerial++}
    private val zone = ZoneId.of("Asia/Shanghai")
    private val tables = listOf("settings", "members", "metadata", "items", "item_history", "reminders", "reminder_logs", "lists", "list_entries", "import_sources", "item_photos", "import_batches")
    private val fieldNames = setOf("expiry", "purchase", "shelf_life", "price", "season", "daily_cost", "brand", "tags", "state", "note")
    private val kinds = setOf("location", "category", "state", "tag", "brand")
    private val units = setOf("none", "day", "week", "month", "year")
    init {
        val file = File(context.filesDir, name)
        file.parentFile!!.mkdirs()
        db = SQLiteDatabase.openOrCreateDatabase(file, null)
        db.setForeignKeyConstraintsEnabled(true)
        db.rawQuery("PRAGMA busy_timeout=5000",null).use{it.moveToFirst()}
        require(db.version <= 5) { "数据库版本较新，请使用匹配的应用版本" }
        if (db.version == 0) transaction {
            context.assets.open("schema.sql").bufferedReader().use { source ->
                source.readText().split(';').map { it.trim() }.filter { it.isNotEmpty() }.forEach { db.execSQL(it) }
            }
            exec("INSERT INTO settings VALUES('family_name','我的家')")
            exec("INSERT INTO members(id,name,joined_at) VALUES(1,'我',CURRENT_TIMESTAMP)")
            val defaults = linkedMapOf(
                "食品" to listOf("expiry","purchase","shelf_life","price","tags","note"),
                "药品" to listOf("expiry","purchase","shelf_life","brand","note"),
                "日用品" to listOf("expiry","purchase","shelf_life","price","brand","tags","note"),
                "衣物" to listOf("purchase","price","season","daily_cost","brand","tags","note"),
                "工具" to listOf("purchase","price","brand","tags","note"),
                "家电" to listOf("purchase","price","daily_cost","brand","note"))
            defaults.forEach { (category, fields) -> exec("INSERT INTO metadata(kind,value,fields_json) VALUES('category',?,?)", category, JSONArray(fields).toString()) }
            listOf("在用","备用","闲置","待处理").forEach { exec("INSERT INTO metadata(kind,value) VALUES('state',?)", it) }
        }
        if (db.version < 2) transaction {
            exec("CREATE TABLE IF NOT EXISTS import_sources (source_key TEXT PRIMARY KEY, item_id INTEGER REFERENCES items(id) ON DELETE SET NULL, source_file TEXT NOT NULL, source_row INTEGER NOT NULL, imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
            db.version = 2
        }
        if (db.version < 3) transaction {
            exec("ALTER TABLE items ADD COLUMN reminder_time TEXT NOT NULL DEFAULT '09:00'")
            exec("ALTER TABLE reminders ADD COLUMN reminder_time TEXT NOT NULL DEFAULT '09:00'")
            exec("CREATE TABLE IF NOT EXISTS item_photos(item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,mime TEXT NOT NULL,data BLOB NOT NULL,hash TEXT NOT NULL)")
            exec("CREATE TABLE IF NOT EXISTS import_batches(hash TEXT PRIMARY KEY,imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
            db.version=3
        }
        if (db.version < 4) transaction {
            val listColumns=query("PRAGMA table_info(lists)").objects().map{it.getString("name")}.toSet()
            if("kind" !in listColumns)exec("ALTER TABLE lists ADD COLUMN kind TEXT NOT NULL DEFAULT 'outing'")
            if("scene" !in listColumns)exec("ALTER TABLE lists ADD COLUMN scene TEXT DEFAULT 'custom'")
            if(query("PRAGMA table_info(list_entries)").objects().none{it.getString("name")=="slot"})exec("ALTER TABLE list_entries ADD COLUMN slot TEXT")
            db.version=4
        }
        if (db.version < 5) transaction {
            if(query("PRAGMA table_info(reminders)").objects().none{it.getString("name")=="sort_order"})
                exec("ALTER TABLE reminders ADD COLUMN sort_order INTEGER CHECK(sort_order>=0)")
            db.version=5
        }
        exec("CREATE TABLE IF NOT EXISTS local_state (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
    }

    internal fun <T> transaction(block: () -> T): T {
        if (db.inTransaction()) return block()
        val beforeEffects=aiBusinessMutationSerial
        var successful=false
        db.beginTransaction()
        try { val result = block(); db.setTransactionSuccessful();successful=true; return result }
        finally { try{db.endTransaction()}catch(error:Exception){successful=false;throw error}finally{if(!successful)aiBusinessMutationSerial=beforeEffects} }
    }
    internal fun exec(sql: String, vararg args: Any?) { db.execSQL(sql, args.map { if (it === JSONObject.NULL) null else it }.toTypedArray()) }
    internal fun insert(sql: String, vararg args: Any?): Long = db.compileStatement(sql).use { statement ->
        args.forEachIndexed { index, value -> when (value) {
            null, JSONObject.NULL -> statement.bindNull(index+1)
            is Boolean -> statement.bindLong(index+1, if(value) 1 else 0)
            is Float, is Double -> statement.bindDouble(index+1, (value as Number).toDouble())
            is Number -> statement.bindLong(index+1, value.toLong())
            is ByteArray -> statement.bindBlob(index+1,value)
            else -> statement.bindString(index+1,value.toString())
        } }; statement.executeInsert()
    }
    internal fun query(sql: String, vararg args: Any?): JSONArray = db.rawQuery(sql, args.map { it?.toString() ?: "" }.toTypedArray()).use { cursor ->
        val array=JSONArray()
        while(cursor.moveToNext()) {
            val row=JSONObject()
            for(i in 0 until cursor.columnCount) row.put(cursor.getColumnName(i), when(cursor.getType(i)) {
                Cursor.FIELD_TYPE_NULL -> JSONObject.NULL
                Cursor.FIELD_TYPE_INTEGER -> cursor.getLong(i)
                Cursor.FIELD_TYPE_FLOAT -> cursor.getDouble(i)
                Cursor.FIELD_TYPE_BLOB -> android.util.Base64.encodeToString(cursor.getBlob(i),android.util.Base64.NO_WRAP)
                else -> cursor.getString(i)
            })
            array.put(row)
        }; array
    }
    internal fun one(sql:String,vararg args:Any?):JSONObject?=query(sql,*args).optJSONObject(0)
    private fun idResult(id:Long)=json("id" to id)
    private fun requiredItem(id:Long):JSONObject=one("SELECT * FROM items WHERE id=?",id)?:bad("物品不存在")
    internal fun setting(key:String):String?=one("SELECT value FROM settings WHERE key=?",key)?.getString("value")
    internal fun local(key:String):String?=one("SELECT value FROM local_state WHERE key=?",key)?.getString("value")
    internal fun putLocal(key:String,value:String) { exec("INSERT OR REPLACE INTO local_state(key,value) VALUES(?,?)",key,value) }
    internal fun aiQueryRules():JSONObject=context.assets.open("ai-query-rules.json").bufferedReader(Charsets.UTF_8).use{JSONObject(it.readText())}
    internal fun orderImportRules():JSONObject=context.assets.open("order-import-rules.json").bufferedReader(Charsets.UTF_8).use{JSONObject(it.readText())}
    internal fun aiMemberId():Long {
        val selected=local("member").let{if(it==null)1L else it.toLongOrNull()}
        if(selected==null||selected<1||one("SELECT id FROM members WHERE id=? AND joined_at IS NOT NULL",selected)==null)
            throw AiActionException("AI_ACCESS_DENIED","成员身份已失效，不能继续登记或撤销",403)
        return selected
    }
    private fun memberId():Long {
        val current=local("member")?.toLongOrNull()?:1L
        return if(one("SELECT id FROM members WHERE id=? AND joined_at IS NOT NULL",current)!=null) current else 1L
    }
    @Synchronized fun setMemberIdentity(id:Long,name:String) {
        require(id>1) { "电脑尚未分配家庭成员身份" }
        require(name.isNotBlank()&&name.toByteArray(Charsets.UTF_8).size<=500){"电脑返回的成员名称不正确"}
        // Register attribution immediately so a first upload cannot omit the newly paired member.
        // Local device identity still never grants management permissions.
        transaction {
            if(one("SELECT id FROM members WHERE id=?",id)==null)exec("INSERT INTO members(id,name,joined_at) VALUES(?,?,CURRENT_TIMESTAMP)",id,name)
            else exec("UPDATE members SET name=?,joined_at=COALESCE(joined_at,CURRENT_TIMESTAMP) WHERE id=?",name,id)
            putLocal("paired-member",json("id" to id,"name" to name).toString())
            putLocal("member",id.toString())
        }
    }
    private fun refreshMemberIdentity() {
        val identity=local("paired-member")?.let { JSONObject(it) }?:return
        val id=identity.getLong("id")
        if(one("SELECT id FROM members WHERE id=? AND joined_at IS NOT NULL",id)!=null)putLocal("member",id.toString())
    }
    private fun history(id:Long,action:String,detail:String) { exec("INSERT INTO item_history(item_id,action,detail,member_id) VALUES(?,?,?,?)",id,action,detail,memberId()) }
    internal fun optional(value:Any?,label:String,trim:Boolean=true):String {
        require(value !is JSONObject && value !is JSONArray) { "$label 应为文字" }
        val result=when(value){null,JSONObject.NULL->"";true->"1";false->"";else->value.toString()}
        return if(trim) result.trim() else result
    }
    internal fun text(d:JSONObject,key:String,label:String,limited:Boolean=true):String {
        val value=optional(d.value(key),label)
        require(value.isNotBlank()) { "$label 不能为空" }
        if(limited)require(value.toByteArray(Charsets.UTF_8).size<=500) { "$label 太长" }
        return value
    }
    internal fun number(value:Any?,min:Double,label:String):Double {
        require(value is Number || value is String) { "$label 不是有效数量" }
        val number=value.toString().trim().toDoubleOrNull()
        require(number!=null&&number.isFinite()&&number>=min) { "$label 不是有效数量" }
        return number
    }
    internal fun nullableNumber(value:Any?,label:String):Double?=if(value==null||value===JSONObject.NULL||value=="")null else number(value,0.0,label)
    internal fun integer(value:Any?,min:Long,label:String,max:Long=100000):Long {
        require(value is Number || value is String) { "$label 需要填写有效整数" }
        val raw=value.toString().trim()
        require(Regex("^[+-]?(0|[1-9][0-9]*)$").matches(raw)) { "$label 需要填写有效整数" }
        val result=raw.toLongOrNull()
        require(result!=null&&result>=min&&result<=max) { "$label 需要填写有效整数" }
        return result
    }
    internal fun date(value:Any?):String? {
        if(value==null||value===JSONObject.NULL||value=="")return null
        require(value is String&&Regex("^[0-9]{4}-[0-9]{2}-[0-9]{2}$").matches(value)) { "日期应为有效的 YYYY-MM-DD" }
        try { val d=LocalDate.parse(value);require(d.year in 0..9999) }catch(e:Exception){bad("日期应为有效的 YYYY-MM-DD")}
        return value
    }
    private fun parseArray(raw:Any?,label:String):JSONArray = try { require(raw is String);JSONArray(raw) }catch(e:Exception){bad("$label 格式不正确")}
    private fun parseObject(raw:Any?,label:String):JSONObject = try {
        require(raw is String)
        if(raw.trim()=="[]")JSONObject() else JSONObject(raw)
    }catch(e:Exception){bad("$label 格式不正确")}
    private fun today():LocalDate=LocalDate.now(zone)
    private fun stamp():String=LocalDateTime.now(zone).format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss"))

    @Synchronized fun request(path:String,method:String,body:JSONObject):JSONObject {
        val beforeEffects=aiBusinessMutationSerial
        return try {
            val result=if(method=="GET") dispatch(path,method,body) else transaction {
                val resource=path.split('/').getOrNull(1)?.replace("list-entries","list_entries")
                val audited=resource in setOf("items","metadata","reminders","lists","list_entries")
                val target=path.split('/').getOrNull(2)?.toLongOrNull()
                val before=if(audited&&target!=null)one("SELECT * FROM $resource WHERE id=?",target)else null
                val value=dispatch(path,method,body)
                if(audited){val next=target?:((value as? JSONObject)?.value("id") as? Number)?.toLong();val after=if(next!=null)one("SELECT * FROM $resource WHERE id=?",next)else null;listOfNotNull(before,after).forEach{it.remove("updated_by");it.remove("created_by")};HouseholdAiHousehold(this).journal(method+" "+path,json("resource" to resource,"id" to next,"before" to before,"after" to after))}
                value
            }
            val content=result.toString()
            json("status" to if(method=="POST"&&(path in setOf("/items","/metadata","/reminders","/lists")||Regex("^/lists/[1-9][0-9]*/entries$").matches(path)))201 else 200,"content" to content).also {
                if(path.startsWith("/ai/")||path.startsWith("/ui/"))it.put("business_changed",aiBusinessMutationSerial!=beforeEffects)
                if(path=="/state")it.put("etag","\""+sha(content)+"\"")
            }
        }catch(e:AiActionException){json("status" to e.status,"content" to json("error" to e.message,"code" to e.codeName).toString())}
        catch(e:AiQueryInputException){json("status" to 400,"content" to json("error" to e.message).toString())}
        catch(e:Forbidden){json("status" to 403,"content" to json("error" to e.message).toString())}
        catch(e:Exception){json("status" to if(e is NoRoute)404 else 422,"content" to json("error" to (if(e is SQLiteException)"数据写入失败，本次操作已取消" else e.message?:"操作失败")).toString())}
    }
    internal fun dispatch(path:String,method:String,d:JSONObject):Any {
        if(method=="GET"&&path.substringBefore('?')=="/timeline")
            return HouseholdTimeline(this,zone).read(android.net.Uri.parse(path))
        if(path.startsWith("/ai/")||path.startsWith("/ui/")){
            val uri=android.net.Uri.parse(path);val route=path.substringBefore('?')
            if(route=="/ui/context"&&method=="GET")return HouseholdUiActions(this).context()
            if(route=="/ui/actions"&&method=="POST")return HouseholdUiActions(this).commit(d)
            Regex("^/ui/actions/([a-zA-Z0-9_-]{1,80})(/undo|/cancel)?$").matchEntire(route)?.let{m->
                val actions=HouseholdUiActions(this)
                if(method=="GET"&&m.groupValues[2].isEmpty())return actions.receipt(m.groupValues[1],uri.getQueryParameter("generation")?:"")
                if(method=="POST"&&m.groupValues[2]=="/undo")return actions.undo(m.groupValues[1],d)
                if(method=="POST"&&m.groupValues[2]=="/cancel")return actions.cancel(m.groupValues[1],d)
            }
            if(route=="/ai/household/query"&&method=="POST")return HouseholdAiHousehold(this).query(d)
            if(route=="/ai/household/preview"&&method=="POST")return HouseholdAiHousehold(this).preview(d)
            if(route=="/ai/household/commit"&&method=="POST")return HouseholdAiHousehold(this).commit(d)
            Regex("^/ai/household/([a-zA-Z0-9_-]{1,80})(/undo|/cancel)?$").matchEntire(route)?.let{m->
                val tools=HouseholdAiHousehold(this)
                if(method=="GET"&&m.groupValues[2].isEmpty())return tools.receipt(m.groupValues[1],uri.getQueryParameter("generation")?:"")
                if(method=="POST"&&m.groupValues[2]=="/undo")return tools.undo(m.groupValues[1],d)
                if(method=="POST"&&m.groupValues[2]=="/cancel")return tools.cancel(m.groupValues[1],d)
            }
            if(route=="/ai/context"&&method=="GET")return HouseholdAiActions(this).context()
            if(route=="/ai/query"&&method=="POST")return HouseholdAiQuery(this).query(d)
            if(route=="/ai/actions/preview"&&method=="POST")return HouseholdAiActions(this).preview(d)
            if(route=="/ai/actions/commit"&&method=="POST")return HouseholdAiActions(this).commit(d)
            Regex("^/ai/actions/([a-zA-Z0-9_-]{1,80})(/undo|/cancel)?$").matchEntire(route)?.let{match->
                if(method=="GET"&&match.groupValues[2].isEmpty()){
                    require(uri.queryParameterNames.all{it=="generation"}&&uri.getQueryParameters("generation").size<=1){"AI 数据代次不正确"}
                    return HouseholdAiActions(this).action(match.groupValues[1],uri.getQueryParameter("generation"))
                }
                if(method=="POST"&&match.groupValues[2]=="/undo")return HouseholdAiActions(this).undo(match.groupValues[1],d)
                if(method=="POST"&&match.groupValues[2]=="/cancel")return HouseholdAiActions(this).cancel(match.groupValues[1],d)
            }
            throw NoRoute("接口不存在")
        }
        if(path=="/health"&&method=="GET")return json("status" to "ok","application" to "home-inventory","schema" to 5)
        if(path=="/state"&&method=="GET")return state()
        if(path=="/backup"&&method=="GET")return backup()
        if(path=="/backup/validate"&&method=="POST")return validateSnapshot(d).put("revision",revision())
        if(path=="/backup/restore"&&method=="POST"){
            require(!d.has("expected_revision")||d.value("expected_revision")==revision()){"家庭数据已变化，请重新选择备份并核对"}
            restore(d);return json("restored" to true)
        }
        if (path == "/family/me" && method == "PUT") {
            require(d.length() == 1 && d.value("name") is String) { "请填写昵称" }
            val name = text(d, "name", "昵称")
            val id = aiMemberId()
            exec("UPDATE members SET name=? WHERE id=?", name, id)
            local("paired-member")?.let { saved ->
                val identity = JSONObject(saved)
                if (identity.optLong("id") == id) putLocal("paired-member", identity.put("name", name).toString())
            }
            return json("id" to id, "name" to name)
        }
        if(path=="/settings"&&method=="PUT") {
            val name=text(d,"family_name","家庭名称");val days=integer(d.value("reminder_days",7),0,"提前提醒天数")
            exec("INSERT OR REPLACE INTO settings(key,value) VALUES('family_name',?)",name)
            exec("INSERT OR REPLACE INTO settings(key,value) VALUES('reminder_days',?)",days.toString())
            if(d.has("units"))exec("INSERT OR REPLACE INTO settings(key,value) VALUES('units',?)",validatedUnits(d.get("units")).toString())
            return json("saved" to true)
        }
        if(path.startsWith("/family/")||path.startsWith("/invitations/"))throw Forbidden("请在设备与通知中扫码连接。已有成员可在电脑上管理。")
        if(path=="/sync/status"&&method=="GET")return json("revision" to revision(),"recovery" to recoveryInfo(),"devices" to JSONArray())
        if(path=="/sync/undo"&&method=="POST")return undoSnapshot(d.optString("expected_revision"))
        if(path=="/household-import/preview"&&method=="POST")return transaction {
            HouseholdImport(this).preview(d).also{if(d.optBoolean("assistant_inspect"))it.put("revision",revision())}
        }
        if(path=="/household-import/commit"&&method=="POST")return withImportReceipt("household",d){HouseholdImport(this).commit(d)}
        if(path=="/imports/preview"&&method=="POST")return transaction{HouseholdOrderImport(this).preview(d)}
        if(path=="/imports/commit"&&method=="POST")return withImportReceipt("table",d){HouseholdOrderImport(this).commit(d)}
        if(method=="GET")Regex("^/imports/receipts/([a-zA-Z0-9_-]{1,80})$").matchEntire(path.substringBefore('?'))?.let{
            return importReceipt(it.groupValues[1],android.net.Uri.parse(path).getQueryParameter("generation")?:"")
        }
        if(method=="POST")Regex("^/imports/receipts/([a-zA-Z0-9_-]{1,80})/cancel$").matchEntire(path)?.let{
            return cancelImport(it.groupValues[1],d.optString("generation"))
        }
        if(path=="/items/batch"&&method=="POST")return batchItems(d)
        if(path=="/items/clear-archive"&&method=="POST"){
            val expected=idArray(d.value("expected_ids"),true)
            val current=query("SELECT id FROM items WHERE archived_at IS NOT NULL").objects().map{it.getLong("id")}.sorted()
            require(expected.sorted()==current){"归档物品已经变化，请重新确认清空"}
            return batchItems(json("operation" to "delete","ids" to JSONArray(current)),true)
        }
        Regex("^/items/([1-9][0-9]*)/photo$").matchEntire(path)?.let { m ->
            val id=m.groupValues[1].toLong();requiredItem(id)
            if(method=="GET")return one("SELECT mime,data,hash FROM item_photos WHERE item_id=?",id)?:throw NoRoute("物品尚未添加图片")
            if(method=="PUT"){
                val bytes=HouseholdPhoto.validate(d)
                exec("INSERT OR REPLACE INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)",id,"image/jpeg",bytes,HouseholdPhoto.hash(bytes))
                exec("UPDATE items SET updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?",memberId(),id)
                return json("saved" to true,"hash" to HouseholdPhoto.hash(bytes))
            }
            if(method=="DELETE"){exec("DELETE FROM item_photos WHERE item_id=?",id);exec("UPDATE items SET updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?",memberId(),id);return json("deleted" to true)}
        }
        if(path=="/items"&&method=="POST")return saveItem(d,null)
        Regex("^/items/([1-9][0-9]*)(?:/(consume|archive|restore|history))?$").matchEntire(path)?.let { m ->
            val id=m.groupValues[1].toLong();val action=m.groupValues[2]
            if(method=="GET"&&action=="history")return query("SELECT h.*,m.name AS member_name FROM item_history h LEFT JOIN members m ON m.id=h.member_id WHERE item_id=? ORDER BY h.id DESC",id)
            if(method=="PUT"&&action.isEmpty())return saveItem(d,id)
            if(method=="DELETE"&&action.isEmpty()) { require(requiredItem(id).value("archived_at")!=null){"请先归档物品再永久删除"};exec("DELETE FROM items WHERE id=?",id);return json("deleted" to true) }
            if(method=="POST"&&action=="consume") {
                val amount=number(d.value("quantity",1),0.000001,"使用数量");val item=requiredItem(id)
                require(item.value("archived_at")==null){"物品不存在或已归档"};require(amount<=item.getDouble("quantity")){"使用数量不能超过剩余数量"}
                exec("UPDATE items SET quantity=ROUND(quantity-?,6),updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?",amount,memberId(),id)
                history(id,"consume","用掉 ${BigDecimal.valueOf(amount).stripTrailingZeros().toPlainString()} ${item.getString("unit")}");return idResult(id)
            }
            if(method=="POST"&&action in setOf("archive","restore")) {
                requiredItem(id);exec("UPDATE items SET archived_at=?,updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?",if(action=="archive")stamp() else null,memberId(),id)
                history(id,action,if(action=="archive")"归档物品" else "恢复物品");return idResult(id)
            }
        }
        if(path=="/metadata"&&method=="POST")return saveMetadata(d,null)
        Regex("^/metadata/([1-9][0-9]*)$").matchEntire(path)?.let { m ->
            val id=m.groupValues[1].toLong()
            if(method=="PUT")return saveMetadata(d,id)
            if(method=="DELETE"){exec("DELETE FROM metadata WHERE id=?",id);return json("deleted" to true)}
        }
        if(path=="/reminders"&&method=="POST")return saveReminder(d,null)
        if(path=="/reminder-completions"&&method=="GET")return query(
            "SELECT l.id,l.reminder_id,l.scheduled_date,l.completed_at,r.name,r.note FROM reminder_logs l JOIN reminders r ON r.id=l.reminder_id ORDER BY l.completed_at DESC,l.id DESC"
        )
        Regex("^/reminder-completions/([1-9][0-9]*)$").matchEntire(path)?.let { match ->
            if(method=="PUT"||method=="DELETE")return changeReminderCompletion(match.groupValues[1].toLong(),d,method=="DELETE")
        }
        Regex("^/reminders/([1-9][0-9]*)(?:/(complete))?$").matchEntire(path)?.let { m ->
            val id=m.groupValues[1].toLong()
            if(method=="PUT"&&m.groupValues[2].isEmpty())return saveReminder(d,id)
            if(method=="DELETE"&&m.groupValues[2].isEmpty()){exec("DELETE FROM reminders WHERE id=?",id);return json("deleted" to true)}
            if(method=="POST"&&m.groupValues[2]=="complete")return completeReminder(id,d)
        }
        if(path=="/lists"&&method=="POST")return saveList(d,null)
        Regex("^/lists/([1-9][0-9]*)(?:/(entries|reset))?$").matchEntire(path)?.let { m ->
            val id=m.groupValues[1].toLong();val action=m.groupValues[2]
            if(method=="PUT"&&action.isEmpty())return saveList(d,id)
            if(method=="DELETE"&&action.isEmpty()){exec("DELETE FROM lists WHERE id=?",id);return json("deleted" to true)}
            if(method=="POST"&&action=="reset"){val list=one("SELECT kind FROM lists WHERE id=?",id)?:bad("清单不存在");require(list.getString("kind")=="outing"){"穿搭不使用待办勾选"};exec("UPDATE list_entries SET checked=0 WHERE list_id=?",id);return json("saved" to true)}
            if(method=="POST"&&action=="entries")return saveEntry(id,d)
        }
        Regex("^/list-entries/([1-9][0-9]*)$").matchEntire(path)?.let { m ->
            val id=m.groupValues[1].toLong()
            if(method=="DELETE"){exec("DELETE FROM list_entries WHERE id=?",id);return json("deleted" to true)}
            if(method=="PUT"){val entry=one("SELECT l.kind FROM list_entries e JOIN lists l ON l.id=e.list_id WHERE e.id=?",id)?:bad("清单项目不存在");require(entry.getString("kind")=="outing"){"穿搭不使用待办勾选"};val checked=d.value("checked");require(checked is Boolean){"勾选状态不正确"};exec("UPDATE list_entries SET checked=? WHERE id=?",if(checked)1 else 0,id);return json("saved" to true)}
        }
        throw NoRoute("接口不存在")
    }

    @Synchronized fun state():JSONObject=transaction {
        val now=today()
        val items=query("SELECT i.*,m.name AS updated_by_name,p.hash AS photo_hash FROM items i LEFT JOIN members m ON m.id=i.updated_by LEFT JOIN item_photos p ON p.item_id=i.id ORDER BY i.updated_at DESC,i.id DESC")
        items.objects().forEach { item ->
            item.put("tags",parseArray(item.remove("tags_json"),"物品标签"))
            item.put("custom_values",parseObject(item.remove("custom_json"),"物品自定义字段"))
            val due=item.value("due_date")?.toString()?.let { ChronoUnit.DAYS.between(now,LocalDate.parse(it)) }
            item.put("days_left",due?:JSONObject.NULL).put("attention",due!=null&&due<=item.getLong("reminder_days"))
            item.put("low_stock",item.value("min_quantity")!=null&&item.getDouble("quantity")<=item.getDouble("min_quantity"))
            val purchased=item.value("purchased_date")?.toString()?.let{LocalDate.parse(it)}
            val cost=if(item.value("price")!=null&&purchased!=null&&!purchased.isAfter(now))
                BigDecimal(item.getString("price")).divide(BigDecimal.valueOf(maxOf(1,ChronoUnit.DAYS.between(purchased,now)+1)),2,RoundingMode.HALF_UP).toDouble() else null
            item.put("daily_cost",cost?:JSONObject.NULL)
        }
        val metadata=query("SELECT * FROM metadata ORDER BY kind,id")
        metadata.objects().forEach { it.put("fields",parseArray(it.remove("fields_json"),"分类字段")).put("custom_fields",parseArray(it.remove("custom_fields_json"),"分类自定义字段")) }
        val reminders=query("SELECT * FROM reminders ORDER BY done,due_date,id")
        reminders.objects().forEach { row ->
            val days=row.getString("due_date").takeIf(String::isNotEmpty)?.let{ChronoUnit.DAYS.between(now,LocalDate.parse(it))}
            row.put("days_left",days ?: JSONObject.NULL).put("attention",row.getInt("done")==0&&days!=null&&days<=row.getLong("reminder_days"))
        }
        val lists=query("SELECT * FROM lists ORDER BY id")
        val grouped=query("SELECT e.*,i.location,i.quantity AS available,i.unit,i.archived_at FROM list_entries e LEFT JOIN items i ON i.id=e.item_id ORDER BY e.id").objects().groupBy{it.getLong("list_id")}
        lists.objects().forEach { it.put("entries",JSONArray(grouped[it.getLong("id")]?:emptyList<JSONObject>())) }
        json("items" to items,"metadata" to metadata,"reminders" to reminders,"lists" to lists,
            "members" to query("SELECT id,name,joined_at,CASE WHEN joined_at IS NOT NULL THEN 'active' WHEN invite_token IS NOT NULL THEN 'pending' ELSE 'removed' END AS status FROM members WHERE joined_at IS NOT NULL OR invite_token IS NOT NULL ORDER BY id"),
            "current_member_id" to memberId(),"family_name" to (setting("family_name")?:"我的家"),"reminder_days" to (setting("reminder_days")?.toLongOrNull()?:7),"today" to now.toString(),"demo" to false,"can_manage_members" to false,"units" to configuredUnits())
    }
    internal fun validateItem(d:JSONObject){itemValues(d)}
    private fun importGeneration(expected:String):String {
        aiMemberId()
        if(!Regex("[a-f0-9]{32}").matches(expected)||local("ai:generation")!=expected)
            throw AiActionException("AI_STALE_GENERATION","家庭数据已被替换，请重新预览",409)
        return expected
    }
    private fun importReceipt(id:String,expected:String):JSONObject {
        val generation=importGeneration(expected)
        val saved=local("ai:import:$generation:$id")?:throw AiActionException("AI_RECEIPT_NOT_FOUND","未找到本次导入回执",404)
        val entry=JSONObject(saved)
        if(entry.optBoolean("cancelled"))throw AiActionException("AI_REQUEST_CANCELLED","原导入请求已关闭",409)
        return entry.getJSONObject("receipt")
    }
    private fun cancelImport(id:String,expected:String):JSONObject=transaction{
        val generation=importGeneration(expected)
        val key="ai:import:$generation:$id"
        local(key)?.let{return@transaction JSONObject(it).optJSONObject("receipt")?:json("cancelled" to true)}
        putLocal(key,json("cancelled" to true).toString())
        json("cancelled" to true)
    }
    private fun withImportReceipt(kind:String,input:JSONObject,commit:()->JSONObject):JSONObject=transaction {
        if(!input.has("request_id"))return@transaction commit()
        val id=input.optString("request_id")
        require(Regex("[a-zA-Z0-9_-]{1,80}").matches(id)){"AI 请求编号不正确"}
        val generation=importGeneration(input.optString("generation"))
        val expected=input.optString("revision")
        val key="ai:import:$generation:$id"
        val fingerprint=sha(JSONArray(listOf(kind,input.optString("hash"),expected)).toString())
        local(key)?.let {
            val saved=JSONObject(it)
            if(saved.optBoolean("cancelled"))throw AiActionException("AI_REQUEST_CANCELLED","原导入请求已关闭",409)
            if(saved.getString("fingerprint")!=fingerprint)throw AiActionException("AI_REQUEST_CONFLICT","导入请求编号已用于其他内容",409)
            return@transaction saved.getJSONObject("receipt")
        }
        if(expected!=revision())throw AiActionException("AI_PREVIEW_CHANGED","家庭数据已变化，请重新预览",409)
        val receipt=commit().put("request_id",id).put("generation",generation)
        putLocal(key,json("fingerprint" to fingerprint,"receipt" to receipt).toString())
        receipt
    }
    private data class ItemValues(val columns:List<Any?>, val tags:List<String>)
    private fun itemValues(d:JSONObject):ItemValues {
        val name=text(d,"name","名称");val quantity=number(d.value("quantity",1),0.0,"数量")
        val category=optional(d.value("category"),"分类")
        val rawTags=d.value("tags")?:JSONArray();require(rawTags is JSONArray&&rawTags.length()<=30){"标签格式不正确"}
        val tags=rawTags.values().map{optional(it,"标签")}.filter{it.isNotEmpty()}.distinct()
        val custom=d.value("custom_values")?:JSONObject();require(custom is JSONObject || (custom is JSONArray&&custom.length()==0)){"自定义字段格式不正确"}
        val customObject=if(custom is JSONObject)custom else JSONObject()
        customObject.keys().forEach { optional(customObject.value(it),"自定义字段",false) }
        val config=one("SELECT custom_fields_json FROM metadata WHERE kind='category' AND value=?",category)
        parseArray(config?.value("custom_fields_json")?:"[]","分类字段").objects().forEach { field ->
            val value=customObject.value(field.getString("key"))?:""
            if(value!="")when(field.getString("type")){"number"->number(value,-Double.MAX_VALUE,field.getString("label"));"date"->date(value)}
        }
        val columns=listOf(name,optional(d.value("location"),"位置"),category,optional(d.value("state"),"状态"),optional(d.value("brand"),"品牌"),quantity,
            optional(d.value("unit"),"单位").ifEmpty{"件"},nullableNumber(d.value("min_quantity"),"库存下限"),integer(d.value("reminder_days",setting("reminder_days")?:7),0,"提前天数"),
            date(d.value("due_date")),date(d.value("purchased_date")),if(d.value("shelf_life_days")==null||d.value("shelf_life_days")=="")null else integer(d.value("shelf_life_days"),0,"保质期"),
            nullableNumber(d.value("price"),"购买总价"),optional(d.value("season"),"使用季节"),JSONArray(tags).toString(),customObject.toString(),optional(d.value("note"),"备注",false),memberId(),reminderTime(d.value("reminder_time")))
        return ItemValues(columns,tags)
    }
    internal fun saveItem(d:JSONObject,oldId:Long?):JSONObject {
        if(oldId!=null)requiredItem(oldId)
        val item=itemValues(d)
        val values=item.columns
        val columns=listOf("name","location","category","state","brand","quantity","unit","min_quantity","reminder_days","due_date","purchased_date","shelf_life_days","price","season","tags_json","custom_json","note","updated_by","reminder_time")
        val id=oldId?:insert("INSERT INTO items(${columns.joinToString(",")}) VALUES(${columns.joinToString(","){"?"}})",*values.toTypedArray())
        if(oldId!=null)exec("UPDATE items SET ${columns.joinToString(","){"$it=?"}},updated_at=CURRENT_TIMESTAMP WHERE id=?",*(values+id).toTypedArray())
        mapOf("location" to values[1],"category" to values[2],"state" to values[3],"brand" to values[4]).forEach{(kind,value)->registerMetadata(kind,value.toString())}
        item.tags.forEach{registerMetadata("tag",it)}
        if(d.has("photo")){
            val photo=d.value("photo")
            if(photo==null)exec("DELETE FROM item_photos WHERE item_id=?",id)
            else{require(photo is JSONObject){"图片格式不正确"};val bytes=HouseholdPhoto.validate(photo);exec("INSERT OR REPLACE INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)",id,"image/jpeg",bytes,HouseholdPhoto.hash(bytes))}
        }
        history(id,"save","保存物品资料");return idResult(id)
    }
    private fun registerMetadata(kind:String,value:String){if(value.isNotEmpty())exec("INSERT OR IGNORE INTO metadata(kind,value) VALUES(?,?)",kind,value)}
    internal fun saveMetadata(d:JSONObject,id:Long?):JSONObject {
        val kind=d.optString("kind");require(kind in kinds){"基础资料类型不正确"};val value=text(d,"value","名称")
        val fields=d.value("fields")?:JSONArray();require(fields is JSONArray){"分类字段不正确"}
        require(fields.values().all{it is String&&it in fieldNames}){"分类字段不正确"}
        val fieldArray=JSONArray(fields.values().distinct())
        val rawCustom=d.value("custom_fields")?:JSONArray();require(rawCustom is JSONArray&&rawCustom.length()<=20){"自定义字段最多20个"}
        val seen=HashSet<String>();val custom=JSONArray()
        rawCustom.values().forEach{raw->require(raw is JSONObject){"自定义字段格式不正确"};val key=if(raw.value("key")==null)randomId().take(12) else text(raw,"key","字段标识");require(seen.add(key)){"自定义字段标识不能重复"};val type=raw.optString("type","text");require(type in setOf("text","number","date")){"字段类型不正确"};custom.put(json("key" to key,"label" to text(raw,"label","字段名称"),"type" to type))}
        if(id==null)return idResult(insert("INSERT INTO metadata(kind,value,fields_json,custom_fields_json) VALUES(?,?,?,?)",kind,value,fieldArray.toString(),custom.toString()))
        val old=one("SELECT * FROM metadata WHERE id=?",id);require(old!=null&&old.getString("kind")==kind){"基础资料不存在"}
        exec("UPDATE metadata SET value=?,fields_json=?,custom_fields_json=? WHERE id=?",value,fieldArray.toString(),custom.toString(),id)
        if(old.getString("value")!=value){
            if(kind!="tag")exec("UPDATE items SET $kind=? WHERE $kind=?",value,old.getString("value"))
            else query("SELECT id,tags_json FROM items").objects().forEach{item->
                val tags=parseArray(item.getString("tags_json"),"物品标签").values()
                if(old.getString("value") in tags)exec("UPDATE items SET tags_json=? WHERE id=?",JSONArray(tags.map{if(it==old.getString("value"))value else it}.distinct()).toString(),item.getLong("id"))
            }
        };return idResult(id)
    }
    internal fun saveReminder(d:JSONObject,id:Long?):JSONObject {
        val name=text(d,"name","待办名称")
        val due=date(d.value("due_date")).orEmpty()
        val days=integer(d.value("reminder_days",0),0,"提前天数")
        val unit=d.optString("period_unit","none")
        val interval=integer(d.value("period_interval",1),1,"重复间隔")
        val note=optional(d.value("note"),"备注",false)
        val time=reminderTime(d.value("reminder_time"),allowEmpty=true)
        validateReminderSchedule(due,time,unit)
        if(id!=null){
            require(one("SELECT id FROM reminders WHERE id=?",id)!=null){"待办不存在"}
            exec("UPDATE reminders SET sort_order=CASE WHEN due_date=? THEN sort_order END,name=?,due_date=?,reminder_days=?,period_unit=?,period_interval=?,note=?,reminder_time=? WHERE id=?",due,name,due,days,unit,interval,note,time,id)
            return idResult(id)
        }
        return idResult(insert("INSERT INTO reminders(name,due_date,reminder_days,period_unit,period_interval,note,series_id,reminder_time) VALUES(?,?,?,?,?,?,?,?)",name,due,days,unit,interval,note,randomId().take(24),time))
    }
    private fun validateReminderSchedule(due:String,time:String,unit:String){
        require(unit in units){"重复周期不正确"}
        require(due.isNotEmpty()||time.isEmpty()&&unit=="none"){"设置提醒或重复前，请先选择日期"}
    }
    internal fun reorderReminder(id:Long,anchor:Long,due:String,position:String):JSONObject {
        val rows=query("SELECT id,sort_order FROM reminders WHERE done=0 AND due_date=? ORDER BY sort_order IS NULL,sort_order,reminder_time,id",due).objects()
        val ids=rows.map{it.getLong("id")}
        require(id!=anchor&&id in ids&&anchor in ids){"待办安排已变化，请刷新后重新移动"}
        val ordered=ids.toMutableList()
        ordered.remove(id)
        ordered.add(ordered.indexOf(anchor)+(if(position=="after")1 else 0),id)
        if(ordered!=ids){
            val old=rows.associate{it.getLong("id") to (it.value("sort_order") as? Number)?.toInt()}
            ordered.forEachIndexed{index,rowId->if(old[rowId]!=index)exec("UPDATE reminders SET sort_order=? WHERE id=?",index,rowId)}
        }
        return idResult(id)
    }
    private fun changeReminderCompletion(id:Long,d:JSONObject,deleting:Boolean):JSONObject = transaction {
        val generation=d.value("generation")
        if(generation !is String||generation.isEmpty()||generation!=local("ai:generation"))
            throw AiActionException("AI_STALE_GENERATION","家庭数据已替换，请重新核对")
        val record=one("""
            SELECT l.reminder_id,l.scheduled_date,r.name,r.note,r.done,r.due_date,
                   (SELECT COUNT(*) FROM reminder_logs WHERE reminder_id=r.id) AS log_count
            FROM reminder_logs l JOIN reminders r ON r.id=l.reminder_id WHERE l.id=?
        """.trimIndent(),id)?:bad("完成记录不存在")
        require(d.value("expected_name")==record.getString("name")&&d.value("expected_note")==record.getString("note")){
            "完成记录已变化，请重新打开核对"
        }
        val source=record.getLong("reminder_id")
        val standalone=record.getInt("done")==1&&record.getInt("log_count")==1
        fun useRemainingDate(){
            if(record.getInt("done")!=1||record.getString("due_date")!=record.getString("scheduled_date"))return
            val remaining=one("SELECT scheduled_date FROM reminder_logs WHERE reminder_id=? ORDER BY id DESC LIMIT 1",source)?:return
            val date=remaining.getString("scheduled_date")
            exec("UPDATE reminders SET due_date=?,reminder_time=CASE WHEN ?='' THEN '' ELSE reminder_time END WHERE id=?",date,date,source)
        }
        if(deleting){
            if(standalone)exec("DELETE FROM reminders WHERE id=?",source)
            else{exec("DELETE FROM reminder_logs WHERE id=?",id);useRemainingDate()}
            return@transaction json("deleted" to true)
        }
        val name=text(d,"name","待办名称")
        val note=optional(d.value("note"),"备注",false)
        if(name!=record.getString("name")||note!=record.getString("note")){
            if(standalone)exec("UPDATE reminders SET name=?,note=? WHERE id=?",name,note,source)
            else{
                val copied=insert("INSERT INTO reminders(name,due_date,note,series_id,done,reminder_time) VALUES(?,?,?,?,1,?)",name,record.getString("scheduled_date"),note,randomId().take(24),"")
                exec("UPDATE reminder_logs SET reminder_id=? WHERE id=?",copied,id)
                useRemainingDate()
            }
        }
        idResult(id)
    }
    private fun completeReminder(id:Long,d:JSONObject):JSONObject {
        val r=one("SELECT * FROM reminders WHERE id=? AND done=0",id)?:bad("事项不存在或已完成");var next:String?=null
        if(d.value("renew_date")!=null){next=date(d.value("renew_date"));require(next!=null&&next>r.getString("due_date")){"续期日期应晚于原日期"};exec("UPDATE reminders SET done=1 WHERE id=?",id);exec("INSERT INTO reminders(name,due_date,reminder_days,period_unit,period_interval,note,series_id,reminder_time) VALUES(?,?,?,?,?,?,?,?)",r.getString("name"),next,r.getLong("reminder_days"),r.getString("period_unit"),r.getLong("period_interval"),r.getString("note"),r.getString("series_id"),r.getString("reminder_time"))}
        else if(r.getString("period_unit")=="none")exec("UPDATE reminders SET done=1 WHERE id=?",id)
        else{next=nextDate(maxOf(r.getString("due_date"),today().toString()),r.getString("period_unit"),r.getLong("period_interval"));exec("UPDATE reminders SET due_date=?,sort_order=NULL WHERE id=?",next,id)}
        exec("INSERT INTO reminder_logs(reminder_id,scheduled_date,next_date,member_id) VALUES(?,?,?,?)",id,r.getString("due_date"),next,memberId());return json("next_date" to next)
    }
    internal fun listKind(value:Any?):String {require(value is String&&value in setOf("outing","outfit")){"清单类型不正确"};return value}
    internal fun listScene(kind:String,value:Any?):String? {
        if(kind=="outfit")return null
        val scene=if(value==null||value=="")"custom" else value
        require(scene is String&&scene in setOf("travel","work","sport","custom")){"出门场景不正确"};return scene
    }
    internal fun listSlot(kind:String,value:Any?):String? {
        if(kind=="outing"){require(value==null||value==""){"出门清单不使用穿搭部位"};return null}
        require(value is String&&value in setOf("upper","lower","shoes","accessory")){"请选择有效的穿搭部位"};return value
    }
    internal fun listEntryValues(kind:String,d:JSONObject):List<Any?> {
        val raw=d.value("item_id");val id=if(raw==null||raw==""||raw==0||raw==0L||raw=="0")null else integer(raw,1,"关联物品标识",Long.MAX_VALUE)
        val item=if(id!=null)one("SELECT * FROM items WHERE id=?",id)?:bad("关联物品不存在") else null
        val title=optional(d.value("title"),"清单项目").ifEmpty{item?.getString("name")?:""};require(title.isNotEmpty()){"请选择物品或填写清单项目"}
        val amount=number(d.value("quantity",1),0.000001,"数量");val slot=listSlot(kind,d.value("slot"))
        val checked=d.value("checked",false);require(checked is Boolean||checked in listOf(0,1,0L,1L)){"勾选状态不正确"}
        val selected=checked==true||checked==1||checked==1L
        require(kind!="outfit"||!selected){"穿搭不使用待办勾选"}
        return listOf(id,title,amount,if(selected)1 else 0,slot)
    }
    internal fun saveList(d:JSONObject,id:Long?):JSONObject=transaction {
        val existing=if(id!=null)one("SELECT * FROM lists WHERE id=?",id)?:bad("清单不存在") else null
        val name=text(d,"name","清单名称");val note=optional(d.value("note"),"备注",false)
        val kind=listKind(d.value("kind")?:existing?.value("kind")?:"outing")
        val scene=listScene(kind,if(d.has("scene"))d.value("scene") else existing?.value("scene"))
        val entries=if(d.has("entries")){val rows=d.value("entries");require(rows is JSONArray&&rows.length()<=20000){"清单项目应为最多20000项的数组"};rows.values().map{require(it is JSONObject){"清单项目应为对象"};listEntryValues(kind,it)}} else null
        if(entries==null&&existing!=null&&existing.getString("kind")!=kind)query("SELECT * FROM list_entries WHERE list_id=?",id).objects().forEach{listEntryValues(kind,it)}
        val list=if(id==null)insert("INSERT INTO lists(name,note,kind,scene) VALUES(?,?,?,?)",name,note,kind,scene) else {exec("UPDATE lists SET name=?,note=?,kind=?,scene=? WHERE id=?",name,note,kind,scene,id);id}
        if(entries!=null){exec("DELETE FROM list_entries WHERE list_id=?",list);entries.forEach{values->insert("INSERT INTO list_entries(list_id,item_id,title,quantity,checked,slot) VALUES(?,?,?,?,?,?)",list,*values.toTypedArray())}}
        idResult(list)
    }
    internal fun saveEntry(list:Long,d:JSONObject):JSONObject=transaction {
        val row=one("SELECT kind FROM lists WHERE id=?",list)?:bad("清单不存在")
        idResult(insert("INSERT INTO list_entries(list_id,item_id,title,quantity,checked,slot) VALUES(?,?,?,?,?,?)",list,*listEntryValues(row.getString("kind"),d).toTypedArray()))
    }

    internal fun reminderTime(value:Any?,allowEmpty:Boolean=false):String {
        val time=optional(value,"提醒时刻").ifBlank{if(allowEmpty)return "" else "09:00"}
        require(Regex("^(?:[01][0-9]|2[0-3]):[0-5][0-9]$").matches(time)){"提醒时刻应为 HH:mm"};return time
    }
    internal fun validatedUnits(value:Any?):JSONArray {
        require(value is JSONArray&&value.length()<=100){"常用单位最多100项"}
        val result=value.values().map{require(it is String){"单位应为文字"};it.trim().also{unit->require(unit.isNotEmpty()&&unit.codePointCount(0,unit.length)<=50){"单位不能为空且最多50个字"}}}.distinct()
        return JSONArray(result)
    }
    private fun configuredUnits():JSONArray=setting("units")?.let{validatedUnits(JSONArray(it))}?:JSONArray(listOf("件","个","盒","瓶","包","袋","套","双","克","千克","毫升","升","厘米","米"))
    private fun idArray(value:Any?,allowEmpty:Boolean=false):List<Long> {
        require(value is JSONArray&&(allowEmpty||value.length()>0)&&value.length()<=20000){"请选择有效的物品编号"}
        return value.values().map{require(it is Int||it is Long){"物品编号应为整数"};integer(it,1,"物品编号",Long.MAX_VALUE)}.distinct()
    }
    private fun batchItems(d:JSONObject,allowEmpty:Boolean=false):JSONObject=transaction {
        val operation=d.optString("operation");require(operation in setOf("archive","delete")){"批量操作不正确"}
        val ids=idArray(d.value("ids"),allowEmpty)
        if(d.value("expected_revision")!=null)require(d.getString("expected_revision")==revision()){"物品已经变化，请重新确认"}
        ids.forEach{val item=requiredItem(it);require((operation=="archive"&&item.value("archived_at")==null)||(operation=="delete"&&item.value("archived_at")!=null)){"物品状态已经变化，请重新选择"}}
        ids.forEach{if(operation=="delete")exec("DELETE FROM items WHERE id=?",it) else {exec("UPDATE items SET archived_at=?,updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?",stamp(),memberId(),it);history(it,"archive","归档物品")}}
        json("count" to ids.size,"operation" to operation)
    }

    @Synchronized fun backup():JSONObject=transaction {
        val data=JSONObject();tables.forEach { data.put(it,query("SELECT * FROM $it")) }
        val reminders=data.getJSONArray("reminders").objects()
        val version=if(reminders.any{it.getString("due_date").isEmpty()||it.getString("reminder_time").isEmpty()||it.value("sort_order")!=null}||
            data.getJSONArray("reminder_logs").objects().any{it.getString("scheduled_date").isEmpty()})5 else 4
        reminders.filter{it.value("sort_order")==null}.forEach{it.remove("sort_order")}
        json("format" to "household-backup","version" to version,"exported_at" to OffsetDateTime.now(zone).format(DateTimeFormatter.ISO_OFFSET_DATE_TIME),"data" to data)
    }
    @Synchronized fun revision():String=sha(backup().getJSONObject("data").toString())
    @Synchronized fun restore(snapshot:JSONObject) {
        val data=validateBackup(snapshot)
        transaction {
            exec("PRAGMA defer_foreign_keys=ON")
            tables.reversed().forEach{exec("DELETE FROM $it")}
            tables.forEach{table->
                val columns=query("PRAGMA table_info($table)").objects().map{it.getString("name")}.toSet()
                data.getJSONArray(table).objects().forEach{row->
                    val names=row.keys().asSequence().toList();require(names.isNotEmpty()&&names.all{it in columns}){"备份字段不正确"}
                    insert("INSERT INTO $table (${names.joinToString(",")}) VALUES(${names.joinToString(","){"?"}})",*names.map{if(table=="item_photos"&&it=="data")android.util.Base64.decode(row.getString(it),android.util.Base64.NO_WRAP) else row.value(it)}.toTypedArray())
                }
            }
            require(query("PRAGMA foreign_key_check").length()==0){"备份关联数据不完整"}
            refreshMemberIdentity()
            HouseholdAiActions(this).resetGeneration()
        }
    }
    private fun validateBackup(snapshot:JSONObject):JSONObject {
        val version=snapshot.value("version")
        require(snapshot.optString("format")=="household-backup"&&(version is Int||version is Long)&&snapshot.getInt("version") in setOf(1,2,3,4,5)){"不是此应用的完整备份"}
        val input=snapshot.optJSONObject("data")?:bad("备份缺少数据表")
        val data=JSONObject(input.toString());if(snapshot.getInt("version")==1)data.put("import_sources",JSONArray())
        if(snapshot.getInt("version")<3){data.put("item_photos",JSONArray()).put("import_batches",JSONArray());listOf("items","reminders").forEach{table->data.optJSONArray(table)?.objects()?.forEach{it.put("reminder_time","09:00")}}}
        if(snapshot.getInt("version")<4){data.optJSONArray("lists")?.objects()?.forEach{it.put("kind","outing").put("scene","custom")};data.optJSONArray("list_entries")?.objects()?.forEach{it.put("slot",JSONObject.NULL)}}
        require(data.keys().asSequence().all{it in tables}){"备份包含未知数据表"}
        tables.forEach{table->require(data.value(table) is JSONArray){"备份缺少数据表：$table"}}
        data.keys().forEach{table->val rows=data.value(table);require(rows is JSONArray){"备份数据表应为记录数组"};rows.values().forEach{row->require(row is JSONObject&&row.length()>0){"备份记录格式不正确"};row.keys().forEach{key->val v=row.value(key);require(v !is JSONArray&&v !is JSONObject){"备份字段格式不正确"}}}}
        require(data.getJSONArray("members").objects().any{(it.value("id") is Int||it.value("id") is Long)&&it.getLong("id")==1L}){"备份缺少家庭创建者"}
        val settings=data.getJSONArray("settings").objects().associate{it.getString("key") to it.value("value")}
        integer(settings["reminder_days"]?:7,0,"备份提醒天数",Long.MAX_VALUE)
        settings["units"]?.let{validatedUnits(JSONArray(it.toString()))}
        data.getJSONArray("members").objects().forEach{text(it,"name","备份成员昵称",false)}
        data.getJSONArray("metadata").objects().forEach{row->
            require(row.optString("kind") in kinds){"备份基础资料类型不正确"};text(row,"value","备份基础资料名称",false)
            require(parseArray(row.value("fields_json")?:"[]","备份分类字段").values().all{it is String}){"备份分类字段应为文字"}
            parseArray(row.value("custom_fields_json")?:"[]","备份自定义字段").values().forEach{raw->require(raw is JSONObject&&raw.value("key")!=null&&raw.value("type")!=null){"备份自定义字段缺少标识或类型"};optional(raw.value("key"),"字段标识");text(raw,"label","备份自定义字段名称",false);require(raw.optString("type") in setOf("text","number","date")){"备份自定义字段类型不正确"}}
        }
        data.getJSONArray("items").objects().forEach{row->
            text(row,"name","备份物品名称",false);number(row.value("quantity",1),0.0,"备份物品数量");nullableNumber(row.value("min_quantity"),"备份库存下限");nullableNumber(row.value("price"),"备份购买总价")
            integer(row.value("reminder_days",7),0,"备份提前天数",Long.MAX_VALUE);reminderTime(row.value("reminder_time"))
            if(row.value("shelf_life_days")!=null&&row.value("shelf_life_days")!="")integer(row.value("shelf_life_days"),0,"备份保质期",Long.MAX_VALUE)
            date(row.value("due_date"));date(row.value("purchased_date"))
            require(parseArray(row.value("tags_json")?:"[]","备份物品标签").values().all{it is String}){"备份物品标签应为文字"}
            val custom=parseObject(row.value("custom_json")?:"{}","备份物品自定义字段");custom.keys().forEach{optional(custom.value(it),"备份物品自定义字段",false)}
        }
        data.getJSONArray("reminders").objects().forEach{row->
            text(row,"name","备份待办名称",false)
            validateReminderSchedule(date(row.value("due_date")).orEmpty(),reminderTime(row.value("reminder_time"),allowEmpty=true),row.optString("period_unit","none"))
            row.value("sort_order")?.let{integer(it,0,"备份待办顺序",Long.MAX_VALUE)}
            integer(row.value("reminder_days",7),0,"备份提前天数",Long.MAX_VALUE)
            integer(row.value("period_interval",1),1,"备份重复间隔",Long.MAX_VALUE)
            flag(row.value("done",0),"备份提醒完成状态")
        }
        data.getJSONArray("reminder_logs").objects().forEach{date(it.value("scheduled_date"));date(it.value("next_date"))}
        val listTypes=HashMap<Long,String>()
        data.getJSONArray("lists").objects().forEach{val kind=listKind(it.value("kind"));val scene=it.value("scene");require(if(kind=="outfit")scene==null else scene is String&&scene in setOf("travel","work","sport","custom")){"备份清单场景不正确"};listTypes[it.getLong("id")]=kind;text(it,"name","备份清单名称",false)}
        data.getJSONArray("list_entries").objects().forEach{val kind=listTypes[it.getLong("list_id")]?:bad("备份清单项目关联不完整");text(it,"title","备份清单项目",false);number(it.value("quantity",1),0.000001,"备份清单数量");flag(it.value("checked",0),"备份勾选状态");listSlot(kind,it.value("slot"));if(kind=="outfit")require(it.value("checked",0) in listOf(0,0L,"0",false)){"穿搭不使用待办勾选"}}
        data.getJSONArray("import_sources").objects().forEach{require(it.value("source_key") is String&&Regex("^[a-f0-9]{64}$").matches(it.getString("source_key"))){"备份订单来源标识不正确"}}
        data.getJSONArray("item_photos").objects().forEach { row ->
            integer(row.value("item_id"),1,"图片物品编号",Long.MAX_VALUE)
            val bytes=HouseholdPhoto.validate(row);require(row.value("hash")==HouseholdPhoto.hash(bytes)){"图片校验不正确"}
        }
        data.getJSONArray("import_batches").objects().forEach{require(it.value("hash") is String&&Regex("^[a-f0-9]{64}$").matches(it.getString("hash"))){"导入批次标识不正确"}}
        return data
    }
    private fun flag(value:Any?,label:String){require(value in listOf(0,1,0L,1L,"0","1",false,true)){"$label 不正确"}}
    @Synchronized fun validateSnapshot(snapshot:JSONObject):JSONObject {
        // Validate the full SQLite constraints on an isolated file, never by trial writes to the live DB.
        val name="sync-check-${randomId()}.db"
        try { HouseholdStore(context,name).use{store->store.restore(snapshot);return json("items" to store.query("SELECT COUNT(*) AS n FROM items").getJSONObject(0).getLong("n"),"family_name" to store.setting("family_name"))} }
        finally { listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()} }
    }
    @Synchronized fun recoveryInfo():JSONObject?=local("recovery")?.let{JSONObject(it).apply{remove("snapshot")}}
    @Synchronized fun phonePeers(): JSONArray {
        val rows = query("SELECT key,value FROM local_state WHERE key LIKE 'phone-device:%' ORDER BY key")
        return JSONArray(rows.objects().map { row ->
            json("id" to row.getString("key").substringAfter(':'), "name" to JSONObject(row.getString("value")).getString("name"))
        })
    }
    @Synchronized fun bindPhonePeer(id: String, secret: String, name: String) {
        require(Regex("^[a-f0-9]{32}$").matches(id) && Regex("^[a-f0-9]{64}$").matches(secret)) { "设备凭据不正确" }
        putLocal("phone-device:$id", json("name" to name, "hash" to sha(secret)).toString())
    }
    @Synchronized fun phonePeer(id: String, secret: String): JSONObject {
        require(Regex("^[a-f0-9]{32}$").matches(id) && Regex("^[a-f0-9]{64}$").matches(secret)) { "设备凭据不正确" }
        val record = local("phone-device:$id")?.let(::JSONObject) ?: bad("设备已解绑，请重新扫码")
        require(MessageDigest.isEqual(record.getString("hash").toByteArray(), sha(secret).toByteArray())) { "设备已解绑或重新绑定，请重新扫码" }
        return record
    }
    @Synchronized fun unbindPhonePeer(id: String, secret: String? = null): JSONObject = transaction {
        require(Regex("^[a-f0-9]{32}$").matches(id)) { "设备标识不正确" }
        if (secret != null) phonePeer(id, secret)
        exec("DELETE FROM local_state WHERE key=?", "phone-device:$id")
        json("unbound" to true)
    }
    @Synchronized fun syncBackup(): JSONObject {
        val snapshot = backup()
        snapshot.getJSONObject("data").getJSONArray("members").objects().forEach { it.put("invite_token", JSONObject.NULL) }
        return snapshot
    }
    @Synchronized fun phoneSnapshot(id: String, secret: String): JSONObject = transaction {
        phonePeer(id, secret)
        syncBackup()
    }
    @Synchronized fun phoneReceipt(id: String, secret: String, transfer: String): JSONObject? = transaction {
        phonePeer(id, secret)
        readSyncReceipt(transfer, "phone-receipt:$id:")
    }
    @Synchronized fun applyPhoneSnapshot(device: String, secret: String, id: String, expectedRevision: String, snapshot: JSONObject, source: String): JSONObject {
        val members = snapshot.optJSONObject("data")?.optJSONArray("members")
        require(members?.objects()?.none { it.value("invite_token") != null } == true) { "同步数据不能包含邀请凭据" }
        validateSnapshot(snapshot)
        return transaction {
            phonePeer(device, secret)
            applyValidatedSnapshot(id, expectedRevision, snapshot, source, "phone-receipt:$device:")
        }
    }
    @Synchronized fun receipt(id:String):JSONObject? {
        return readSyncReceipt(id, "receipt:")
    }
    private fun readSyncReceipt(id: String, prefix: String): JSONObject? {
        require(Regex("^[a-f0-9]{32}$").matches(id)){"传输编号不正确"}
        return local("$prefix$id")?.let{JSONObject(it)}
    }
    @Synchronized fun applySnapshot(id:String,expectedRevision:String,snapshot:JSONObject,source:String):JSONObject {
        validateSnapshot(snapshot)
        return applyValidatedSnapshot(id, expectedRevision, snapshot, source, "receipt:")
    }
    private fun applyValidatedSnapshot(id: String, expectedRevision: String, snapshot: JSONObject, source: String, prefix: String): JSONObject {
        require(Regex("^[a-f0-9]{32}$").matches(id)&&Regex("^[a-f0-9]{64}$").matches(expectedRevision)){"同步请求不完整"}
        val hash=sha(snapshot.toString())
        return transaction {
            putLocal("sync-write-lock","1")
            val receipt=readSyncReceipt(id, prefix)
            if(receipt!=null){require(receipt.getString("hash")==hash){"传输编号已使用，请重新发起同步"};return@transaction receipt}
            require(revision()==expectedRevision){"本地数据已经变化，请重新确认覆盖"}
            val before=backup();restore(snapshot)
            putLocal("recovery",json("at" to OffsetDateTime.now(zone).format(DateTimeFormatter.ISO_OFFSET_DATE_TIME),"source" to source,"items" to before.getJSONObject("data").getJSONArray("items").length(),"snapshot" to before).toString())
            val result=json("applied" to true,"transfer_id" to id,"hash" to hash,"revision" to revision())
            putLocal("$prefix$id",result.toString())
            val pattern = if (prefix == "receipt:") "receipt:%" else "phone-receipt:%"
            exec("DELETE FROM local_state WHERE key IN (SELECT key FROM local_state WHERE key LIKE ? ORDER BY rowid DESC LIMIT -1 OFFSET 64)", pattern)
            result
        }
    }
    @Synchronized fun undoSnapshot(expectedRevision:String):JSONObject=transaction {
        putLocal("sync-write-lock","1");require(revision()==expectedRevision){"本地数据已经变化，请重新确认恢复"}
        val point=local("recovery")?.let{JSONObject(it)}?:bad("没有可恢复的覆盖前备份")
        restore(point.getJSONObject("snapshot"));exec("DELETE FROM local_state WHERE key='recovery'");json("restored" to true)
    }
    @Synchronized override fun close(){db.close()}
    companion object {
        internal fun isReadOnlyRequest(path:String,method:String)=method=="GET"||(method=="POST"&&path.substringBefore('?') in setOf("/ai/query","/ai/actions/preview","/ai/household/query","/ai/household/preview","/household-import/preview","/imports/preview","/backup/validate"))
        fun json(vararg pairs:Pair<String,Any?>):JSONObject=JSONObject().apply{pairs.forEach{put(it.first,it.second?:JSONObject.NULL)}}
        fun sha(value:String):String=MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8)).joinToString(""){"%02x".format(it)}
        fun randomId():String=UUID.randomUUID().toString().replace("-","")
        fun nextDate(date:String,unit:String,interval:Long):String {
            val d=LocalDate.parse(date)
            val next=try{when(unit){"day"->d.plusDays(interval);"week"->d.plusWeeks(interval);"month"->d.plusMonths(interval);"year"->d.plusYears(interval);else->bad("重复周期不正确")}}catch(e:Exception){bad("下次提醒超出日期范围，请缩短重复间隔")}
            require(next.year in 0..9999){"下次提醒超出日期范围，请缩短重复间隔"};return next.toString()
        }
        private fun bad(message:String):Nothing=throw IllegalArgumentException(message)
    }
    private class Forbidden(message:String):Exception(message)
    private class NoRoute(message:String):Exception(message)
}

internal fun JSONObject.value(key:String,default:Any?=null):Any?=if(!has(key)||isNull(key))default else get(key)
internal fun JSONArray.values():List<Any?> = (0 until length()).map{if(isNull(it))null else get(it)}
internal fun JSONArray.objects():List<JSONObject> = (0 until length()).map{getJSONObject(it)}
