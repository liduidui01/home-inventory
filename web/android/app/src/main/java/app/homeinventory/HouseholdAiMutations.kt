package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/** Confirmed local subset mutations. Authorization and whole-family recovery are never restored. */
internal class HouseholdAiMutations(private val store:HouseholdStore) {
    private fun obj(vararg pairs:Pair<String,Any?>)=HouseholdStore.json(*pairs)
    private fun <T> transaction(block:()->T):T=synchronized(store){store.transaction(block)}
    private fun canonical(value:Any?)=HouseholdImport.aiCanonical(value)
    private fun clone(value:JSONObject)=JSONObject(canonical(value))
    private fun hash(value:Any?)=HouseholdStore.sha(canonical(value))
    private fun lock(){store.putLocal("ai:write-lock","1")}
    private val columns=linkedMapOf("name" to "name","location" to "location","category" to "category","state" to "state","brand" to "brand","quantity" to "quantity","unit" to "unit","min_quantity" to "min_quantity","reminder_days" to "reminder_days","reminder_time" to "reminder_time","due_date" to "due_date","purchased_date" to "purchased_date","shelf_life_days" to "shelf_life_days","price" to "price","season" to "season","tags" to "tags_json","custom_values" to "custom_json","note" to "note")
    private fun keys(value:JSONObject,allowed:Set<String>){require(value.keys().asSequence().all{it in allowed}){"AI 数据包含不支持的字段"}}
    private fun id(value:Any?):String {require(value is String&&Regex("^[a-zA-Z0-9_-]{1,80}$").matches(value)){"AI 请求编号不正确"};return value}
    private fun integer(value:Any?):Long {require((value is Int||value is Long)&&(value as Number).toLong() in 0..100000L){"AI 修改整数格式不正确"};return (value as Number).toLong()}
    private fun compareUtf8(a:String,b:String):Int {
        val left=a.toByteArray(Charsets.UTF_8);val right=b.toByteArray(Charsets.UTF_8)
        for(i in 0 until minOf(left.size,right.size)){val difference=(left[i].toInt() and 255)-(right[i].toInt() and 255);if(difference!=0)return difference}
        return left.size-right.size
    }
    private fun number(value:Any?):Number {require(value is Number&&value.toDouble().isFinite()&&value.toDouble()>=0){"AI 修改数字格式不正确"};return value}
    private fun trim(value:String)=value.trim{it in charArrayOf(' ','\t','\r','\n','\u0000','\u000b')}
    private fun text(value:Any?):String {
        require(value is String){"AI 修改文字格式不正确"}
        var index=0
        while(index<value.length){val c=value[index++];if(c.isHighSurrogate()){require(index<value.length&&value[index].isLowSurrogate()){"AI 修改文字编码不正确"};index++}else require(!c.isLowSurrogate()){"AI 修改文字编码不正确"}}
        return value
    }
    private fun date(value:Any?):String? {
        if(value==null||value=="")return null
        require(value is String&&Regex("^[0-9]{4}-[0-9]{2}-[0-9]{2}$").matches(value)){"AI 修改日期格式不正确"}
        val parsed=try{LocalDate.parse(value)}catch(_:Exception){throw IllegalArgumentException("AI 修改日期格式不正确")}
        require(parsed.year in 1..9999){"AI 修改日期格式不正确"};return value
    }
    private fun changes(raw:Any?):JSONObject {
        require(raw is JSONObject&&raw.length()>0){"AI 修改字段应为非空对象"};keys(raw,columns.keys)
        val out=JSONObject()
        for(key in raw.keys().asSequence().toList().sorted()){
            val value=raw.value(key)
            val normalized:Any?=when(key){
                "name","location","category","state","brand","unit","season","note"->{val v=text(value).let{if(key=="note")it else trim(it)};require(key!="name"||v.isNotEmpty()){"物品名称不能为空"};if(key=="unit"&&v.isEmpty())"件" else v}
                "quantity"->number(value)
                "reminder_days"->integer(value)
                "min_quantity","price"->if(value==null||value=="")null else number(value)
                "shelf_life_days"->if(value==null||value=="")null else integer(value)
                "due_date","purchased_date"->date(value)
                "reminder_time"->{require(value is String&&Regex("^(?:[01][0-9]|2[0-3]):[0-5][0-9]$").matches(value)){"AI 修改提醒时间格式不正确"};value}
                "tags"->{require(value is JSONArray&&value.length()<=30){"AI 修改标签应为文字数组"};JSONArray(value.values().map{trim(text(it))}.filter{it.isNotEmpty()}.distinct())}
                "custom_values"->{require(value is JSONObject){"AI 自定义字段应为对象"};val customKeys=value.keys().asSequence().toList()
                    require(customKeys.isEmpty()||customKeys!=(0 until customKeys.size).map{it.toString()}){"AI 自定义字段应为对象"}
                    val custom=JSONObject();for(field in customKeys){
                    val child=value.value(field)
                    require(!Regex("api.?key|secret|password|token|credential|auth|permission|admin|owner|photo|image",RegexOption.IGNORE_CASE).containsMatchIn(field)&&(child==null||child is String||child is Number&&child.toDouble().isFinite())){"AI 自定义字段不能包含嵌套数据、凭据、权限或图片"}
                    if(child is String)text(child);custom.put(field,child?:JSONObject.NULL)
                };custom}
                else->throw IllegalArgumentException("AI 修改字段不正确")
            }
            out.put(key,normalized?:JSONObject.NULL)
        }
        return out
    }
    private fun plan(body:JSONObject,commit:Boolean):JSONObject {
        val version=body.value("version");val operation=body.value("operation")
        if((version !is Int&&version !is Long)||(version as Number).toLong()!=2L||operation !in setOf("update_items","archive_items"))throw AiActionException("AI_UNSUPPORTED_OPERATION","当前不支持此 AI 操作",422)
        val field=if(operation=="update_items")"updates" else "ids"
        keys(body,setOf("version","generation","operation",field)+if(commit)setOf("request_id","preview_hash")else emptySet())
        val entries=body.value(field);require(entries is JSONArray&&entries.length() in 1..200){"AI 操作一次需要1至200件物品"}
        val parsed=entries.values().map{entry->
            val rawId:Any?;val patch:JSONObject
            if(operation=="update_items"){require(entry is JSONObject){"AI 修改目标格式不正确"};keys(entry,setOf("id","changes"));rawId=entry.value("id");patch=changes(entry.value("changes"))}
            else{rawId=entry;patch=JSONObject()}
            require((rawId is Int||rawId is Long)&&(rawId as Number).toLong() in 1..9007199254740991L){"AI 目标编号需要有效且不能重复"}
            obj("id" to rawId,"changes" to patch)
        }.sortedBy{it.getLong("id")}
        require(parsed.map{it.getLong("id")}.distinct().size==parsed.size){"AI 目标编号不能重复"}
        return obj("version" to 2,"operation" to operation,field to JSONArray(if(operation=="update_items")parsed else parsed.map{it.getLong("id")}))
    }
    private fun expected(value:Any?):String {
        store.aiMemberId();require(value is String&&Regex("^[a-f0-9]{32}$").matches(value)){"AI 数据代次不正确"}
        if(store.local("ai:generation")!=value)throw AiActionException("AI_STALE_GENERATION","家庭数据已被替换，请重新预览")
        return value
    }
    private fun ids(plan:JSONObject):List<Long> = if(plan.getString("operation")=="archive_items")plan.getJSONArray("ids").values().map{(it as Number).toLong()}else plan.getJSONArray("updates").objects().map{it.getLong("id")}
    private fun rows(table:String,column:String,ids:List<Long>):JSONArray=JSONArray(ids.chunked(400).flatMap{chunk->store.query("SELECT * FROM $table WHERE $column IN (${chunk.joinToString(","){"?"}}) ORDER BY id",*chunk.toTypedArray()).objects()})
    private fun publicItem(row:JSONObject)=clone(row).apply{put("tags",JSONArray(getString("tags_json")));put("custom_values",JSONObject(getString("custom_json")));remove("tags_json");remove("custom_json")}
    private fun publicMetadata(row:JSONObject)=obj("id" to row.getLong("id"),"kind" to row.getString("kind"),"value" to row.getString("value"),"fields" to JSONArray(row.getString("fields_json")),"custom_fields" to JSONArray(row.getString("custom_fields_json")))
    private fun stamp()=LocalDateTime.now(ZoneId.of("Asia/Shanghai")).format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss"))
    private fun timestamp()=OffsetDateTime.now(ZoneId.of("Asia/Shanghai")).withNano(0).format(DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ssXXX"))
    private data class Change(val before:JSONObject,val after:JSONObject,val patch:JSONObject)
    private data class Preview(val result:JSONObject,val changed:List<Change>,val metadata:JSONArray)
    private fun previewFor(generation:String,plan:JSONObject):Preview {
        val ids=ids(plan);val targets=rows("items","id",ids).objects()
        if(targets.size!=ids.size||targets.any{it.value("archived_at")!=null})throw AiActionException("AI_TARGET_CHANGED","目标不存在或已归档，请重新选择当前物品")
        val operation=plan.getString("operation");val changes=mutableListOf<Change>();val records=JSONArray();val wanted=linkedSetOf<Pair<String,String>>()
        targets.forEachIndexed{index,before->
            val after=clone(before);var patch=JSONObject()
            if(operation=="update_items"){
                val requested=plan.getJSONArray("updates").getJSONObject(index).getJSONObject("changes")
                val name=if(requested.has("name"))requested.getString("name")else before.getString("name")
                require(trim(name).isNotEmpty()&&name.toByteArray(Charsets.UTF_8).size<=500){"物品名称为空或太长"}
                val mergedCustom=JSONObject(before.getString("custom_json"));requested.optJSONObject("custom_values")?.let{v->v.keys().forEach{key->mergedCustom.put(key,v.opt(key))}}
                val category=if(requested.has("category"))requested.getString("category")else before.getString("category")
                store.one("SELECT custom_fields_json FROM metadata WHERE kind='category' AND value=?",category)?.let{config->
                    for(field in JSONArray(config.getString("custom_fields_json")).objects()){
                        val value=mergedCustom.value(field.getString("key"))?:""
                        if(value!="")when(field.getString("type")){"number"->store.number(value,-Double.MAX_VALUE,field.getString("label"));"date"->date(value)}
                    }
                }
                for(key in requested.keys()){
                    val column=columns.getValue(key)
                    val newValue:Any?=when(key){"tags"->canonical(requested.getJSONArray(key));"custom_values"->canonical(mergedCustom);else->requested.value(key)}
                    val oldCompare=when(key){"tags"->JSONArray(before.getString(column));"custom_values"->JSONObject(before.getString(column));else->before.value(column)}
                    val newCompare=when(key){"tags"->requested.getJSONArray(key);"custom_values"->mergedCustom;else->newValue}
                    if(canonical(oldCompare)!=canonical(newCompare)){after.put(column,newValue?:JSONObject.NULL);patch.put(key,requested.opt(key))}
                }
                if(patch.length()==0)return@forEachIndexed
            }
            val publicAfter=publicItem(after)
            records.put(obj("id" to before.getLong("id"),"before" to publicItem(before),"after" to if(operation=="archive_items")null else publicAfter,"changes" to patch))
            changes.add(Change(before,after,patch))
            if(operation=="update_items"){
                for(kind in listOf("location","category","state","brand")){val value=after.getString(kind);if(value.isNotEmpty())wanted.add(kind to value)}
                for(tag in publicAfter.getJSONArray("tags").values())wanted.add("tag" to tag.toString())
            }
        }
        val metadata=store.query("SELECT * FROM metadata ORDER BY id")
        for(row in metadata.objects())wanted.remove(row.getString("kind") to row.getString("value"))
        val needed=JSONArray(wanted.sortedWith{a,b->compareUtf8(a.first,b.first).let{if(it==0)compareUtf8(a.second,b.second)else it}}.map{(kind,value)->obj("kind" to kind,"value" to value,"fields" to JSONArray(),"custom_fields" to JSONArray())})
        val photos=JSONArray(ids.mapNotNull{store.one("SELECT item_id,hash,mime FROM item_photos WHERE item_id=?",it)})
        val revision=store.revision()
        val fingerprint=hash(obj("version" to 2,"generation" to generation,"revision" to revision,"plan" to plan,"targets" to JSONArray(targets),"photos" to photos,"metadata" to metadata))
        return Preview(obj("version" to 2,"operation" to operation,"generation" to generation,"revision" to revision,"hash" to fingerprint,"can_commit" to (records.length()>0),"errors" to JSONArray(),"warnings" to JSONArray(),"summary" to obj("items" to records.length(),"metadata" to needed.length(),"total_quantity" to changes.sumOf{it.after.getDouble("quantity")}),"records" to obj("items" to records,"metadata" to needed)),changes,metadata)
    }
    fun preview(body:JSONObject):JSONObject {val plan=plan(body,false);return transaction{previewFor(expected(body.value("generation")),plan).result}}
    private fun stored(id:String)=store.local("ai:receipt:$id")?.let{JSONObject(it)}
    fun cancelled(id:String)=store.local("ai:cancelled:$id")?.let{JSONObject(it)}
    private fun related(rows:List<JSONObject>):JSONArray {
        val wanted=linkedSetOf<Pair<String,String>>()
        for(row in rows){for(kind in listOf("location","category","state","brand"))wanted.add(kind to row.getString(kind));for(tag in JSONArray(row.getString("tags_json")).values())wanted.add("tag" to tag.toString())}
        return JSONArray(store.query("SELECT * FROM metadata ORDER BY id").objects().filter{(it.getString("kind") to it.getString("value")) in wanted})
    }
    private fun bundle(ids:List<Long>,relatedRows:List<JSONObject>):JSONObject=obj("items" to rows("items","id",ids),"history" to rows("item_history","item_id",ids),"photos" to JSONArray(ids.mapNotNull{store.one("SELECT item_id,hash,mime FROM item_photos WHERE item_id=?",it)}),"lists" to JSONArray(ids.flatMap{store.query("SELECT * FROM list_entries WHERE item_id=? ORDER BY id",it).objects()}),"sources" to JSONArray(ids.flatMap{store.query("SELECT * FROM import_sources WHERE item_id=? ORDER BY source_key",it).objects()}),"related_metadata" to related(relatedRows))
    fun cancel(id:String,body:JSONObject):JSONObject {
        val checked=id(id);val plan=plan(body,false);val requestHash=hash(plan)
        return transaction{
            lock();val generation=expected(body.value("generation"));val old=stored(checked)
            if(old!=null){if(old.getJSONObject("receipt").getString("generation")!=generation||old.getString("request_hash")!=requestHash)throw AiActionException("AI_REQUEST_CONFLICT","此请求编号已经用于其他操作");return@transaction obj("cancelled" to false,"request_id" to checked,"generation" to generation,"operation" to plan.getString("operation"),"receipt" to HouseholdAiActions(store).renderReceipt(old.getJSONObject("receipt")))}
            val cancelled=cancelled(checked)
            if(cancelled!=null){if(cancelled.optString("generation")!=generation||cancelled.optString("request_hash")!=requestHash)throw AiActionException("AI_REQUEST_CONFLICT","此请求编号已经用于其他操作")}
            else store.putLocal("ai:cancelled:$checked",canonical(obj("generation" to generation,"request_hash" to requestHash)))
            obj("cancelled" to true,"request_id" to checked,"generation" to generation,"operation" to plan.getString("operation"))
        }
    }
    fun commit(body:JSONObject):JSONObject {
        val plan=plan(body,true);val id=id(body.value("request_id"));val requestHash=hash(plan)
        return transaction{
            lock();val generation=expected(body.value("generation"));val old=stored(id)
            if(old!=null){if(old.getJSONObject("receipt").getString("generation")!=generation||old.getString("request_hash")!=requestHash)throw AiActionException("AI_REQUEST_CONFLICT","此请求编号已经用于其他操作");return@transaction HouseholdAiActions(store).renderReceipt(old.getJSONObject("receipt"))}
            cancelled(id)?.let{if(it.optString("generation")!=generation||it.optString("request_hash")!=requestHash)throw AiActionException("AI_REQUEST_CONFLICT","此请求编号已经用于其他操作");throw AiActionException("AI_REQUEST_CANCELLED","此操作请求已被放弃，迟到的提交不会再执行")}
            val prepared=previewFor(generation,plan);val shown=body.value("preview_hash")
            require(shown is String&&Regex("^[a-f0-9]{64}$").matches(shown)){"请先预览并确认本次操作"}
            if(shown!=prepared.result.getString("hash"))throw AiActionException("AI_TARGET_CHANGED","数据在预览后已变化，请重新预览并确认")
            require(prepared.result.getBoolean("can_commit")){"本次没有实际变化，未保存操作或撤销点"}
            val actor=store.aiMemberId();val before=prepared.changed.map{it.before};val ids=before.map{it.getLong("id")}
            for(change in prepared.changed){val id=change.before.getLong("id")
                if(plan.getString("operation")=="archive_items")store.exec("UPDATE items SET archived_at=?,updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?",stamp(),actor,id)
                else{
                    val fields=change.patch.keys().asSequence().map{columns.getValue(it)}.toList()
                    store.exec("UPDATE items SET ${fields.joinToString(","){"$it=?"}},updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?",*(fields.map{change.after.value(it)}+actor+id).toTypedArray())
                    for(kind in listOf("location","category","state","brand"))registerMetadata(kind,change.after.getString(kind))
                    for(tag in JSONArray(change.after.getString("tags_json")).values())registerMetadata("tag",tag.toString())
                }
                history(id,if(plan.getString("operation")=="archive_items")"archive" else "save",if(plan.getString("operation")=="archive_items")"AI 确认归档物品" else "AI 确认修改物品")
            }
            val existing=prepared.metadata.objects().map{it.getLong("id")}.toSet();val newMetadata=store.query("SELECT * FROM metadata ORDER BY id").objects().filter{it.getLong("id") !in existing}
            val after=rows("items","id",ids).objects();val related=before+after
            val receipt=obj("version" to 2,"operation" to plan.getString("operation"),"id" to id,"request_id" to id,"generation" to generation,"mode" to "daily","document_hash" to requestHash,"status" to "committed","created_at" to timestamp(),"undone_at" to null,"item_ids" to JSONArray(ids),"metadata_ids" to JSONArray(newMetadata.map{it.getLong("id")}),"items" to JSONArray(after.map(::publicItem)),"metadata" to JSONArray(newMetadata.map(::publicMetadata)),"summary" to obj("items" to ids.size,"metadata" to newMetadata.size,"total_quantity" to after.sumOf{it.getDouble("quantity")}),"warnings" to JSONArray())
            store.putLocal("ai:receipt:$id",canonical(obj("request_hash" to requestHash,"receipt" to receipt)))
            store.putLocal("ai:undo",canonical(obj("version" to 2,"operation" to plan.getString("operation"),"request_id" to id,"generation" to generation,"before" to JSONArray(before),"metadata" to JSONArray(newMetadata),"related_rows" to JSONArray(related),"after" to bundle(ids,related))))
            store.putLocal("ai:latest",id);store.exec("DELETE FROM local_state WHERE key='ai:household-latest'");val result=HouseholdAiActions(store).renderReceipt(receipt);store.markAiBusinessChanged();result
        }
    }
    private fun registerMetadata(kind:String,value:String){if(value.isNotEmpty())store.exec("INSERT OR IGNORE INTO metadata(kind,value) VALUES(?,?)",kind,value)}
    private fun history(id:Long,action:String,detail:String){store.exec("INSERT INTO item_history(item_id,action,detail,member_id) VALUES(?,?,?,?)",id,action,detail,store.aiMemberId())}
    fun undoConflict(point:JSONObject):String? {
        val before=point.getJSONArray("before").objects();val ids=before.map{it.getLong("id")}
        if(canonical(point.getJSONObject("after"))!=canonical(bundle(ids,point.getJSONArray("related_rows").objects())))return "本批物品、历史、图片、清单、订单或分类配置已有后续变化，不能整批撤销"
        val owned=ids.toSet();val wanted=point.getJSONArray("metadata").objects().map{it.getString("kind") to it.getString("value")}.toSet()
        if(wanted.isNotEmpty())for(row in store.query("SELECT id,location,category,state,brand,tags_json FROM items").objects()){
            if(row.getLong("id") in owned)continue
            for(kind in listOf("location","category","state","brand"))if((kind to row.getString(kind)) in wanted)return "本批新增资料已被其他物品使用，不能撤销"
            for(tag in JSONArray(row.getString("tags_json")).values())if(("tag" to tag.toString()) in wanted)return "本批新增标签已被其他物品使用，不能撤销"
        }
        return null
    }
    fun undo(stored:JSONObject,point:JSONObject):JSONObject {
        undoConflict(point)?.let{throw AiActionException("AI_UNDO_CONFLICT",it)}
        for(row in point.getJSONArray("before").objects()){
            val fields=columns.values.toList()+"archived_at"
            store.exec("UPDATE items SET ${fields.joinToString(","){"$it=?"}},updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?",*(fields.map{row.value(it)}+store.aiMemberId()+row.getLong("id")).toTypedArray())
            history(row.getLong("id"),if(point.getString("operation")=="archive_items")"restore" else "save",if(point.getString("operation")=="archive_items")"撤销 AI 归档物品" else "撤销 AI 修改物品")
        }
        for(row in point.getJSONArray("metadata").objects())store.exec("DELETE FROM metadata WHERE id=?",row.getLong("id"))
        val receipt=stored.getJSONObject("receipt");receipt.put("status","undone").put("undone_at",timestamp())
        store.putLocal("ai:receipt:${receipt.getString("id")}",canonical(stored));store.exec("DELETE FROM local_state WHERE key IN ('ai:latest','ai:undo')")
        val result=HouseholdAiActions(store).renderReceipt(receipt);store.markAiBusinessChanged();return result
    }
}
