package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import java.math.BigDecimal

/** Append-only AI household files, intentionally separate from whole-household restore. */
internal class HouseholdImport(private val store:HouseholdStore) {
    private val errors=JSONArray()
    private val warnings=JSONArray()
    private var section=""
    private var row=0
    private val fields=setOf("expiry","purchase","shelf_life","price","season","daily_cost","brand","tags","state","note")
    private val kinds=setOf("location","category","state","tag","brand")
    private fun issue(field:String,message:String,required:Boolean=false){(if(required)errors else warnings).put(HouseholdStore.json("section" to section,"row" to row,"field" to field,"message" to message))}
    private fun <T> optional(d:JSONObject,key:String,default:T,parse:(Any)->T):T {
        val value=d.value(key)?:return default
        if(value is String&&value.isBlank())return default
        return try{parse(value)}catch(e:Exception){issue(key,(e.message?:"选填信息不正确")+"，已忽略");default}
    }
    private fun optText(d:JSONObject,key:String,default:String=""):String=optional(d,key,default){require(it is String||it is Number){"应填写文字"};it.toString().trim().also{v->if(key!="note")require(v.toByteArray(Charsets.UTF_8).size<=500){"文字太长"}}}
    private fun requiredText(d:JSONObject,key:String):String {
        val value=d.value(key)
        if((value !is String&&value !is Number)||value.toString().isBlank()||value.toString().toByteArray(Charsets.UTF_8).size>500){issue(key,"必需填写有效的$key",true);return ""};return value.toString().trim()
    }
    private fun optDate(d:JSONObject,key:String):Any=optional<Any>(d,key,JSONObject.NULL){store.date(it)?:JSONObject.NULL}
    private fun optNumber(d:JSONObject,key:String):Any=optional<Any>(d,key,JSONObject.NULL){store.number(it,0.0,key)}
    private fun optInteger(d:JSONObject,key:String,default:Any):Any=optional(d,key,default){store.integer(it,0,key)}
    fun preview(body:JSONObject):JSONObject {
        val document=body.value("document");require(document is JSONObject){"请选择家庭整理 JSON 文件"}
        require(document.optString("format")=="household-import"&&(document.value("version") is Int||document.value("version") is Long)&&document.optLong("version")==1L){"家庭整理文件版本不正确"}
        require(document.toString().toByteArray(Charsets.UTF_8).size<=5*1024*1024){"家庭整理文件不能超过5MiB"}
        val sourceHash=HouseholdStore.sha(canonical(document))
        val input=linkedMapOf<String,JSONArray>()
        listOf("metadata","items","reminders","lists").forEach{key->val rows=document.value(key)?:JSONArray();require(rows is JSONArray){"$key 应为数组"};input[key]=rows}
        var total=input.values.sumOf{it.length()}
        input.getValue("lists").values().filterIsInstance<JSONObject>().forEach{total+=(it.value("entries") as? JSONArray)?.length()?:0}
        require(total in 1..20000){"家庭整理文件应包含1至20000条记录"}
        val records=JSONObject();val metadata=JSONArray();val items=JSONArray();val reminders=JSONArray();val lists=JSONArray()
        val categories=store.query("SELECT value FROM metadata WHERE kind='category'").objects().map{it.getString("value")}.toMutableSet()
        val existingMetadata=store.query("SELECT kind,value FROM metadata").objects().map{it.getString("kind")+"\u0000"+it.getString("value")}.toMutableSet()
        val knownNames=store.query("SELECT name FROM items").objects().map{it.getString("name")}.toSet()
        val configs=store.state().getJSONArray("metadata").objects().filter{it.getString("kind")=="category"}.associateBy{it.getString("value")}.toMutableMap()
        section="metadata"
        input.getValue(section).values().forEachIndexed{index,raw->
            row=index+1
            if(raw !is JSONObject){issue("","基础资料应为对象",true);return@forEachIndexed}
            val kind=raw.value("kind");val value=requiredText(raw,"value")
            if(kind !in kinds){issue("kind","基础资料类型不正确",true);return@forEachIndexed}
            if(!existingMetadata.add(kind.toString()+"\u0000"+value)){issue("value","已有同名资料，保留现有配置");return@forEachIndexed}
            val target=HouseholdStore.json("kind" to kind,"value" to value)
            val enabled=optional(raw,"fields",JSONArray()){v->require(v is JSONArray&&v.values().all{it is String&&it in fields}){"分类字段不正确"};JSONArray(v.values().distinct())}
            val custom=optional(raw,"custom_fields",JSONArray()){v->
                require(v is JSONArray&&v.length()<=20){"自定义字段最多20个"}
                val seen=HashSet<String>();JSONArray(v.values().mapIndexed{i,f->
                    require(f is JSONObject&&(f.value("label") is String||f.value("label") is Number)&&f.getString("label").isNotBlank()&&f.getString("label").toByteArray(Charsets.UTF_8).size<=500){"自定义字段名称不正确"}
                    val rawKey=f.value("key")?:"field_${i+1}";require(rawKey is String||rawKey is Number){"自定义字段标识不正确"}
                    val key=rawKey.toString().trim();require(key.isNotBlank()&&key.toByteArray(Charsets.UTF_8).size<=500&&seen.add(key)){"自定义字段标识不正确"}
                    val type=f.optString("type","text");require(type in setOf("text","number","date")){"自定义字段类型不正确"}
                    HouseholdStore.json("key" to key,"label" to f.getString("label").trim(),"type" to type)
                })
            }
            target.put("fields",enabled).put("custom_fields",custom);metadata.put(target)
            if(kind=="category"){categories.add(value);if(!configs.containsKey(value))configs[value]=target}
        }
        val keys=HashSet<String>();section="items"
        input.getValue(section).values().forEachIndexed{index,raw->
            row=index+1
            if(raw !is JSONObject){issue("","物品应为对象",true);return@forEachIndexed}
            val target=HouseholdStore.json("name" to requiredText(raw,"name"))
            val quantity=try{require(raw.value("quantity")!=null){"物品数量不能为空"};store.number(raw.value("quantity"),0.0,"数量")}catch(e:Exception){issue("quantity",e.message?:"数量不正确",true);0.0}
            target.put("quantity",quantity)
            val key=optText(raw,"key")
            if(key.isNotEmpty()){if(keys.add(key))target.put("key",key) else issue("key","关联标识重复，已忽略")}
            listOf("location","state","brand","season","note").forEach{target.put(it,optText(raw,it))}
            val category=optText(raw,"category")
            if(category.isNotEmpty()&&category !in categories)issue("category","未知分类已放入未分类")
            target.put("category",if(category in categories)category else "未分类")
            target.put("unit",optText(raw,"unit","件").ifBlank{"件"})
            target.put("min_quantity",optNumber(raw,"min_quantity")).put("price",optNumber(raw,"price"))
            target.put("due_date",optDate(raw,"due_date")).put("purchased_date",optDate(raw,"purchased_date"))
            target.put("shelf_life_days",optInteger(raw,"shelf_life_days",JSONObject.NULL))
            target.put("reminder_days",optInteger(raw,"reminder_days",store.setting("reminder_days")?.toLongOrNull()?:7L))
            target.put("reminder_time",optional(raw,"reminder_time","09:00"){store.reminderTime(it)})
            target.put("tags",optional(raw,"tags",JSONArray()){v->require(v is JSONArray&&v.length()<=30&&v.values().all{it is String}){"标签应为文字数组"};JSONArray(v.values().map{(it as String).trim()}.filter{it.isNotEmpty()}.distinct())})
            val custom=JSONObject()
            val rawCustom=raw.value("custom_values")
            if(rawCustom!=null&&rawCustom !is JSONObject)issue("custom_values","自定义字段应为对象，已忽略")
            if(rawCustom is JSONObject)rawCustom.keys().forEach{key->
                val v=rawCustom.value(key)
                try{
                    if(v==null||v=="")return@forEach
                    require(v is String||v is Number){"自定义字段值不正确"}
                    val type=configs[target.getString("category")]?.optJSONArray("custom_fields")?.objects()?.find{it.optString("key")==key}?.optString("type")
                    val normalized=when(type){"number"->store.number(v,-Double.MAX_VALUE,key);"date"->store.date(v);else->v.toString().trim()}
                    custom.put(key,normalized)
                }catch(e:Exception){issue("custom_values.$key","自定义字段值不正确，已忽略")}
            }
            target.put("custom_values",custom);if(target.getString("name") in knownNames)issue("name","已有同名物品，本次会新增一条记录");items.put(target)
        }
        section="reminders"
        input.getValue(section).values().forEachIndexed{index,raw->
            row=index+1
            if(raw !is JSONObject){issue("","事项应为对象",true);return@forEachIndexed}
            val target=HouseholdStore.json("name" to requiredText(raw,"name"))
            val due=try{store.date(raw.value("due_date")).orEmpty()}catch(e:Exception){issue("due_date",e.message?:"事项日期不正确",true);""}
            target.put("due_date",due).put("note",optText(raw,"note"))
            target.put("reminder_days",optInteger(raw,"reminder_days",0L)).put("reminder_time",optional(raw,"reminder_time",""){store.reminderTime(it,allowEmpty=true)})
            target.put("period_unit",optional(raw,"period_unit","none"){require(it is String&&it in setOf("none","day","week","month","year")){"重复周期不正确"};it})
            target.put("period_interval",optional(raw,"period_interval",1L){store.integer(it,1,"重复间隔")})
            if(due.isEmpty()&&(target.getString("reminder_time").isNotEmpty()||target.getString("period_unit")!="none"))
                issue("due_date","设置提醒或重复前，请先选择日期",true)
            reminders.put(target)
        }
        section="lists"
        input.getValue(section).values().forEachIndexed{index,raw->
            row=index+1
            if(raw !is JSONObject){issue("","清单应为对象",true);return@forEachIndexed}
            val target=HouseholdStore.json("name" to requiredText(raw,"name"),"note" to optText(raw,"note"));val entries=JSONArray()
            val kind=optional(raw,"kind","outing"){store.listKind(it)}
            val scene=if(kind=="outfit")JSONObject.NULL else optional<Any>(raw,"scene","custom"){store.listScene(kind,it)?:"custom"}
            if(kind=="outfit"&&raw.value("scene")!=null&&raw.value("scene")!="")issue("scene","穿搭不使用出门场景，已忽略")
            target.put("kind",kind).put("scene",scene)
            val source=raw.value("entries")?:JSONArray()
            if(source !is JSONArray)issue("entries","清单项目应为数组，已忽略")
            else source.values().forEachIndexed{entryIndex,entry->
                if(entry !is JSONObject){issue("entries.${entryIndex+1}","清单项目应为对象",true);return@forEachIndexed}
                val title=requiredText(entry,"title")
                val record=HouseholdStore.json("title" to title,"quantity" to optional(entry,"quantity",1.0){store.number(it,0.000001,"清单数量")},"checked" to optional(entry,"checked",false){require(it is Boolean){"勾选状态不正确"};it})
                val slot=if(kind=="outfit"){
                    if(entry.value("slot")==null||entry.value("slot")==""){issue("entries.${entryIndex+1}.slot","穿搭部位未填写，已作为配饰");"accessory"}
                    else optional(entry,"slot","accessory"){store.listSlot(kind,it)?:"accessory"}
                }else JSONObject.NULL
                if(kind=="outing"&&entry.value("slot")!=null&&entry.value("slot")!="")issue("entries.${entryIndex+1}.slot","出门清单不使用穿搭部位，已忽略")
                record.put("slot",slot)
                if(kind=="outfit"&&record.getBoolean("checked")){issue("entries.${entryIndex+1}.checked","穿搭不使用待办勾选，已忽略");record.put("checked",false)}
                val key=optText(entry,"item_key")
                if(key.isNotEmpty()){if(key in keys)record.put("item_key",key) else issue("entries.${entryIndex+1}.item_key","关联物品不存在，已作为文字项目")}
                entries.put(record)
            }
            target.put("entries",entries);lists.put(target)
        }
        records.put("metadata",metadata).put("items",items).put("reminders",reminders).put("lists",lists)
        val summary=HouseholdStore.json("metadata" to metadata.length(),"items" to items.length(),"reminders" to reminders.length(),"lists" to lists.length(),"list_entries" to lists.objects().sumOf{it.getJSONArray("entries").length()},"total_quantity" to items.objects().sumOf{it.getDouble("quantity")})
        if(metadata.length()+items.length()+reminders.length()+lists.length()==0&&errors.length()==0){section="document";row=0;issue("","没有可新增的记录",true)}
        val duplicate=store.one("SELECT hash FROM import_batches WHERE hash=?",sourceHash)!=null
        return HouseholdStore.json("records" to records,"summary" to summary,"errors" to errors,"warnings" to warnings,"source_hash" to sourceHash,"hash" to HouseholdStore.sha(canonical(HouseholdStore.json("document" to document,"records" to records))),"duplicate" to duplicate,"can_commit" to (errors.length()==0&&!duplicate))
    }
    fun commit(body:JSONObject):JSONObject=store.transaction {
        val preview=preview(body)
        if(preview.getBoolean("duplicate"))return@transaction HouseholdStore.json("count" to 0,"summary" to preview.getJSONObject("summary"),"skipped" to true,"duplicate" to true)
        require(preview.getJSONArray("errors").length()==0){"请修正必需字段后重新预览"}
        require(body.optString("hash")==preview.getString("hash")){"导入内容或基础资料已经变化，请重新预览"}
        val records=preview.getJSONObject("records")
        appendRecords(records)
        store.exec("INSERT INTO import_batches(hash) VALUES(?)",preview.getString("source_hash"))
        HouseholdStore.json("count" to records.getJSONArray("items").length(),"summary" to preview.getJSONObject("summary"),"skipped" to false,"duplicate" to false)
    }
    /** Append validated records without coupling AI request IDs to file hashes. */
    fun appendRecords(records:JSONObject):JSONObject=store.transaction {
        val before=store.query("SELECT id FROM metadata").objects().map{it.getLong("id")}.toSet()
        records.getJSONArray("metadata").objects().forEach{d->if(store.one("SELECT id FROM metadata WHERE kind=? AND value=?",d.getString("kind"),d.getString("value"))==null)store.saveMetadata(d,null)}
        val ids=HashMap<String,Long>();val itemIds=JSONArray();val reminderIds=JSONArray();val listIds=JSONArray();val entryIds=JSONArray()
        records.getJSONArray("items").objects().forEach{d->val id=store.saveItem(d,null).getLong("id");itemIds.put(id);d.value("key")?.let{ids[it.toString()]=id}}
        records.getJSONArray("reminders").objects().forEach{reminderIds.put(store.saveReminder(it,null).getLong("id"))}
        records.getJSONArray("lists").objects().forEach{source->
            val d=JSONObject(aiCanonical(source))
            d.getJSONArray("entries").objects().forEach{entry->entry.value("item_key")?.let{ids[it.toString()]?.let{id->entry.put("item_id",id)}}}
            val id=store.saveList(d,null).getLong("id");listIds.put(id)
            store.query("SELECT id FROM list_entries WHERE list_id=? ORDER BY id",id).objects().forEach{entryIds.put(it.getLong("id"))}
        }
        val metadataIds=JSONArray(store.query("SELECT id FROM metadata ORDER BY id").objects().map{it.getLong("id")}.filter{it !in before})
        HouseholdStore.json("item_ids" to itemIds,"metadata_ids" to metadataIds,"reminder_ids" to reminderIds,"list_ids" to listIds,"list_entry_ids" to entryIds)
    }
    companion object {
        fun canonical(value:Any?):String=when(value){
            null,JSONObject.NULL->"null"
            is JSONObject->value.keys().asSequence().toList().sorted().joinToString(",","{","}"){JSONObject.quote(it)+":"+canonical(value.get(it))}
            is JSONArray->value.values().joinToString(",","[","]"){canonical(it)}
            is Number->JSONObject.numberToString(value)
            is Boolean->value.toString()
            else->JSONObject.quote(value.toString()).replace("\\/","/")
        }
        /** PHP-compatible AI hashes, without changing legacy file dedup hashes. */
        fun aiCanonical(value:Any?):String=when(value){
            null,JSONObject.NULL->"null"
            is JSONObject->value.keys().asSequence().toList().sortedWith{a,b->compareUtf8(a,b)}.joinToString(",","{","}"){aiQuote(it)+":"+aiCanonical(value.get(it))}
            is JSONArray->value.values().joinToString(",","[","]"){aiCanonical(it)}
            is Byte,is Short,is Int,is Long->value.toString()
            is Number->aiNumber(value)
            is Boolean->value.toString()
            else->aiQuote(value.toString())
        }
        private fun aiQuote(value:String)=JSONObject.quote(value).replace("\\/","/").replace("\u2028","\\u2028").replace("\u2029","\\u2029")
        private fun compareUtf8(a:String,b:String):Int {
            val left=a.toByteArray(Charsets.UTF_8);val right=b.toByteArray(Charsets.UTF_8)
            for(i in 0 until minOf(left.size,right.size)){val difference=(left[i].toInt() and 255)-(right[i].toInt() and 255);if(difference!=0)return difference}
            return left.size-right.size
        }
        private fun aiNumber(value:Number):String {
            val number=value.toDouble();require(number.isFinite()){"AI 数值必须有限"}
            if(number==0.0)return if(java.lang.Double.doubleToRawLongBits(number)==Long.MIN_VALUE)"-0" else "0"
            val decimal=BigDecimal.valueOf(number).stripTrailingZeros()
            val exponent=decimal.precision()-decimal.scale()-1
            if(exponent in -4..16)return decimal.toPlainString()
            val mantissa=decimal.movePointLeft(exponent).toPlainString().let{if('.' in it)it else "$it.0"}
            return mantissa+"e"+(if(exponent>=0)"+" else "")+exponent
        }
    }
}
