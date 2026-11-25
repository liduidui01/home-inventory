package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId

/** Household tool transactions reuse the same business dispatch as manual editing. */
internal class HouseholdAiHousehold(private val store:HouseholdStore,private val scope:String="ai") {
    private val tables=listOf("metadata","items","reminders","lists","item_history","reminder_logs","list_entries","import_sources")
    private val resources=setOf("items","metadata","reminders","lists","list_entries")
    private fun obj(vararg p:Pair<String,Any?>)=HouseholdStore.json(*p)
    private fun canonical(v:Any?)=HouseholdImport.aiCanonical(v)
    private fun keys(v:JSONObject,vararg allowed:String){require(v.keys().asSequence().all{it in allowed}){"家庭操作包含不支持的字段"}}
    private fun generation(v:Any?):String{store.aiMemberId();val current=store.local("ai:generation");if(v !is String||!Regex("^[a-f0-9]{32}$").matches(v)||v!=current)throw AiActionException("AI_STALE_GENERATION","家庭数据已替换，请重新查询");return v}
    private fun id(v:Any?):String{require(v is String&&Regex("^[a-zA-Z0-9_-]{1,80}$").matches(v)){"请求编号不正确"};return v}
    private fun snapshot()=obj(*tables.map{t->t to store.query("SELECT * FROM $t ORDER BY ${if(t=="import_sources")"source_key" else "id"}")}.toTypedArray())
    private fun diff(before:JSONObject,after:JSONObject):JSONArray{
        val out=JSONArray();tables.forEach{table->val key=if(table=="import_sources")"source_key" else "id";val a=before.getJSONArray(table).objects().associateBy{it.get(key).toString()};val b=after.getJSONArray(table).objects().associateBy{it.get(key).toString()};(a.keys+b.keys).forEach{k->if(canonical(a[k])!=canonical(b[k]))out.put(obj("table" to table,"id" to (a[k]?:b[k])!!.get(key),"before" to a[k],"after" to b[k]))}};return out
    }
    fun journal(action:String,details:JSONObject){val gen=store.local("ai:generation")?:HouseholdAiActions(store).context().getString("generation");val eid=HouseholdStore.randomId();store.putLocal("ai:event:$eid",obj("id" to eid,"generation" to gen,"action" to action,"created_at" to OffsetDateTime.now().toString(),"details" to details).toString())}
    fun query(d:JSONObject):JSONObject=store.transaction{
        val gen=generation(d.value("generation"));val resource=d.optString("resource","history");val limit=store.integer(d.value("limit",100),1,"条数",200).toInt();val offset=store.integer(d.value("offset",0),0,"偏移",1000000).toInt();val text=d.value("text","");require(text is String){"查询关键词应为文字"}
        val rows=mutableListOf<JSONObject>()
        if(resource=="history"){
            store.query("SELECT value FROM local_state WHERE key LIKE 'ai:event:%' OR key LIKE 'ai:receipt:%'").objects().forEach{row->var v=JSONObject(row.getString("value"));if(v.has("receipt")){val r=v.getJSONObject("receipt");val items=JSONArray();r.getJSONArray("items").objects().forEach{i->items.put(obj(*listOf("id","name","quantity","unit","category","purchased_date","due_date").map{k->k to i.value(k)}.toTypedArray()))};v=obj("id" to r.getString("id"),"generation" to r.getString("generation"),"action" to r.value("operation","add"),"status" to r.getString("status"),"created_at" to r.getString("created_at"),"details" to obj("items" to items,"summary" to r.getJSONObject("summary")))};if(v.optString("generation")==gen){val rid=v.optJSONObject("details")?.optString("request_id");if(!rid.isNullOrEmpty())(store.local("ai:household:$rid")?:store.local("ui:household:$rid"))?.let{raw->val receipt=JSONObject(raw);v.put("status",receipt.getString("status"));v.getJSONObject("details").put("changes",JSONArray(receipt.getJSONArray("changes").objects().map{c->val row=c.optJSONObject("after")?:c.optJSONObject("before")?:JSONObject();obj("resource" to c.getString("table"),"id" to c.get("id"),"name" to row.value("name",row.value("title",row.value("value",""))))}))};rows.add(v)}}
            store.query("SELECT h.id,h.item_id,h.action,h.detail,h.created_at,i.name FROM item_history h JOIN items i ON i.id=h.item_id ORDER BY h.id DESC LIMIT 500").objects().forEach{r->rows.add(obj("id" to "item_${r.getLong("id")}","action" to r.getString("action"),"created_at" to r.getString("created_at"),"details" to obj("item_id" to r.getLong("item_id"),"name" to r.getString("name"),"detail" to r.getString("detail"))))};rows.sortByDescending{it.optString("created_at")}
        }else{require(resource in resources){"不支持的家庭数据类型"};rows.addAll(store.query("SELECT * FROM $resource ORDER BY id DESC").objects());rows.forEach{r->r.remove("updated_by");r.remove("created_by");mapOf("tags_json" to "tags","custom_json" to "custom_values","fields_json" to "fields","custom_fields_json" to "custom_fields").forEach{(from,to)->if(r.has(from)){val raw=r.getString(from);r.put(to,if(raw.startsWith("["))JSONArray(raw)else JSONObject(raw));r.remove(from)}}}}
        val ids=d.optJSONArray("ids")?.values()?.map{it.toString()};val filtered=rows.filter{r->val date=r.optString("created_at").take(10);(ids==null||r.get("id").toString() in ids)&&(!d.has("from")||date>=d.getString("from"))&&(!d.has("to")||date<=d.getString("to"))&&(text.isEmpty()||r.toString().contains(text,true))}
        obj("version" to 4,"generation" to gen,"resource" to resource,"matched_count" to filtered.size,"offset" to offset,"rows" to JSONArray(filtered.drop(offset).take(limit)),"history_note" to "旧版物品历史与本机回执可能重叠；历史不完整时不能据此断言从未操作。")
    }
    private fun plan(d:JSONObject):JSONArray{
        keys(d,"version","generation","operations","request_id","preview_hash","confirmed_delete");require(d.value("version")==4){"家庭操作版本不正确"};val ops=d.optJSONArray("operations")?:throw IllegalArgumentException("家庭操作应为数组");require(ops.length() in 1..(if(scope=="ui")10000 else 100)){"家庭操作需要1至100项"};ops.objects().forEach{op->keys(op,"resource","action","id","values");if(op.has("id"))require(op.value("id") is Number&&op.getDouble("id")==op.getLong("id").toDouble()&&op.getLong("id")>0){"目标编号不正确"};if(op.has("values"))require(op.opt("values") is JSONObject){"操作字段应为对象"}};return ops
    }
    private fun apply(op:JSONObject):JSONObject{
        val resource=op.optString("resource");val action=op.optString("action");require(resource in resources){"不支持的家庭数据类型"};val id=op.optLong("id",0);val old=if(id>0)store.one("SELECT * FROM $resource WHERE id=?",id)else null
        if(action!="create"&&old==null)throw AiActionException("AI_TARGET_CHANGED","目标不存在，请重新查询")
        val values=JSONObject((op.optJSONObject("values")?:JSONObject()).toString())
        if(resource=="reminders"&&action=="reorder"&&scope=="ui")return store.reorderReminder(id,values.getLong("anchor"),values.getString("date"),values.getString("position"))
        val allowed=when(resource){"items"->"name location category state brand quantity unit min_quantity reminder_days reminder_time due_date purchased_date shelf_life_days price season tags custom_values note";"metadata"->"kind value fields custom_fields";"reminders"->"name due_date reminder_days reminder_time period_unit period_interval note renew_date";"lists"->"name kind scene note entries";else->"list_id item_id title quantity checked slot"};keys(values,*allowed.split(" ").toTypedArray())
        if(resource=="items"&&action=="restock"){
            keys(values,"quantity");val amount=store.number(values.value("quantity"),0.000001,"补货数量");require(old!!.value("archived_at")==null){"请先恢复归档物品"};val next=kotlin.math.round((old.getDouble("quantity")+amount)*1e6)/1e6;require(next.isFinite()&&next<=1e12){"补货数量过大"};store.exec("UPDATE items SET quantity=?,updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?",next,store.aiMemberId(),id);store.exec("INSERT INTO item_history(item_id,action,detail,member_id) VALUES(?,?,?,?)",id,"restock","补货 $amount ${old.getString("unit")}",store.aiMemberId());return obj("id" to id,"quantity" to next)
        }
        if(resource=="items"&&action=="delete"&&old!!.value("archived_at")==null)store.dispatch("/items/$id/archive","POST",JSONObject())
        if(action in setOf("create","update")){
            val merged=if(action=="update")JSONObject(old!!.toString())else JSONObject();if(resource=="list_entries"&&old!=null)merged.put("checked",old.optInt("checked")!=0);if(resource=="items"&&old!=null){merged.put("tags",JSONArray(old.getString("tags_json")));merged.put("custom_values",JSONObject(old.getString("custom_json")))};if(resource=="metadata"&&old!=null){merged.put("fields",JSONArray(old.getString("fields_json")));merged.put("custom_fields",JSONArray(old.getString("custom_fields_json")))};if(resource=="items"&&action=="update"&&values.opt("custom_values") is JSONObject){val custom=merged.getJSONObject("custom_values");val patch=values.getJSONObject("custom_values");patch.keys().forEach{k->custom.put(k,patch.get(k))};values.put("custom_values",custom)};values.keys().forEach{k->merged.put(k,values.get(k))}
            if(resource=="items"){val category=merged.optString("category");if(category.isNotBlank()&&store.one("SELECT id FROM metadata WHERE kind='category' AND value=?",category)==null){val fields=when(category){"衣物"->listOf("purchase","price","season","daily_cost","brand","tags","state","note");"食品","药品","日用品"->listOf("expiry","purchase","shelf_life","price","brand","tags","state","note");else->listOf("purchase","price","brand","tags","state","note")};store.saveMetadata(obj("kind" to "category","value" to category,"fields" to JSONArray(fields),"custom_fields" to JSONArray()),null)}}
            if(resource=="items"&&action=="create"){val q=merged.value("quantity");require(q is Number&&q.toDouble().isFinite()&&q.toDouble()>=0){"新增物品需要实际数量"}}
            if(resource=="items"&&action=="create"&&merged.value("purchased_date")==null)merged.put("purchased_date",LocalDate.now(ZoneId.systemDefault()).toString())
            if(resource=="metadata"&&action=="create"){store.one("SELECT id FROM metadata WHERE kind=? AND value=?",values.optString("kind"),values.optString("value"))?.let{return it}}
            if(resource=="list_entries"){
                if(action=="create"){val list=values.optLong("list_id",0);require(list>0){"请选择清单"};return store.dispatch("/lists/$list/entries","POST",values) as JSONObject}
                if(values.length()==1&&values.has("checked"))return store.dispatch("/list-entries/$id","PUT",values) as JSONObject
                val list=store.one("SELECT kind FROM lists WHERE id=?",old!!.getLong("list_id"))!!;val entry=store.listEntryValues(list.getString("kind"),merged);store.exec("UPDATE list_entries SET item_id=?,title=?,quantity=?,checked=?,slot=? WHERE id=?",*entry.toTypedArray(),id);return obj("id" to id)
            }
            return store.dispatch("/$resource"+if(action=="update")"/$id"else "",if(action=="update")"PUT"else "POST",merged) as JSONObject
        }
        val route=when(action){"delete"->"/${if(resource=="list_entries")"list-entries"else resource}/$id";"archive","restore","consume"->{require(resource=="items"){"不支持的家庭操作"};"/items/$id/$action"};"complete","renew"->{require(resource=="reminders"){"不支持的家庭操作"};"/reminders/$id/complete"};"reset"->{require(resource=="lists"){"不支持的家庭操作"};"/lists/$id/reset"};else->throw IllegalArgumentException("不支持的家庭操作")}
        return store.dispatch(route,if(action=="delete")"DELETE"else "POST",values) as JSONObject
    }
    private fun prepare(ops:JSONArray,gen:String):JSONObject{
        val before=snapshot();val revision=store.revision();store.exec("SAVEPOINT household_preview");val changes:JSONArray
        try{ops.objects().forEach{apply(it)};changes=diff(before,snapshot())}finally{store.exec(";ROLLBACK TO household_preview") // Leading empty statement keeps Android SQLiteSession from treating ROLLBACK TO as a full transaction rollback.
;store.exec("RELEASE household_preview")}
        return obj("version" to 4,"generation" to gen,"hash" to HouseholdStore.sha(canonical(JSONArray().put(gen).put(revision).put(ops))),"can_commit" to (changes.length()>0),"operations" to ops,"changes" to changes,"irreversible" to ops.objects().any{it.optString("action")=="delete"},"errors" to JSONArray())
    }
    private fun requireManualDeletion(ops:JSONArray) {
        require(scope!="ai"||ops.objects().none{it.optString("action")=="delete"}){"永久删除请在对应页面核对并确认"}
    }
    fun preview(d:JSONObject):JSONObject=store.transaction{
        val ops=plan(d)
        requireManualDeletion(ops)
        prepare(ops,generation(d.value("generation")))
    }
    fun commit(d:JSONObject):JSONObject=store.transaction{
        val ops=plan(d);val rid=id(d.value("request_id"));val gen=generation(d.value("generation"));val hash=HouseholdStore.sha(canonical(ops))
        store.local("$scope:household:$rid")?.let{val old=JSONObject(it);if(old.getString("generation")!=gen||old.getString("request_hash")!=hash)throw AiActionException("AI_REQUEST_CONFLICT","请求编号已用于其他操作");return@transaction old}
        if(store.local("$scope:household-cancel:$rid")!=null)throw AiActionException("AI_REQUEST_CANCELLED","这次操作已取消")
        requireManualDeletion(ops)
        val p=prepare(ops,gen);if(d.optString("preview_hash")!=p.getString("hash"))throw AiActionException("AI_TARGET_CHANGED","数据已变化，请重新预览并确认");require(p.getBoolean("can_commit")){"本次没有实际变化"};require(!p.getBoolean("irreversible")||d.value("confirmed_delete")==true){"请确认永久删除的目标和影响"}
        val before=snapshot();val results=JSONArray();ops.objects().forEach{results.put(apply(it))};val changes=diff(before,snapshot());val receipt=obj("version" to 4,"request_id" to rid,"generation" to gen,"request_hash" to hash,"status" to "committed","created_at" to OffsetDateTime.now().toString(),"operations" to ops,"results" to results,"changes" to changes,"can_undo" to !p.getBoolean("irreversible"));store.putLocal("$scope:household:$rid",receipt.toString());store.putLocal("$scope:household-latest",rid);if(scope=="ai")store.exec("DELETE FROM local_state WHERE key IN ('ai:latest','ai:undo')");journal("household",obj("request_id" to rid,"operations" to ops));store.markAiBusinessChanged();receipt
    }
    fun receipt(rid:String,gen:String):JSONObject{
        generation(gen);val r=store.local("$scope:household:${id(rid)}")?.let{JSONObject(it)}?:throw AiActionException("AI_ACTION_NOT_FOUND","未找到本次操作回执",404);if(r.getString("generation")!=gen)throw AiActionException("AI_STALE_GENERATION","家庭数据已替换");r.put("can_undo",r.getBoolean("can_undo")&&r.getString("status")=="committed"&&store.local("$scope:household-latest")==rid);return r
    }
    fun cancel(rid:String,d:JSONObject):JSONObject=store.transaction{val gen=generation(d.value("generation"));id(rid);if(store.local("$scope:household:$rid")!=null)obj("cancelled" to false,"receipt" to receipt(rid,gen))else{store.putLocal("$scope:household-cancel:$rid","1");obj("cancelled" to true)}}
    fun undo(rid:String,d:JSONObject):JSONObject=store.transaction{
        val r=receipt(rid,d.optString("generation"));if(r.getString("status")=="undone")return@transaction r
        if(!r.getBoolean("can_undo"))throw AiActionException("AI_UNDO_CONFLICT","这次操作不可撤销")
        val changes=r.getJSONArray("changes").objects();val changed=changes.groupBy{it.getString("table")}.mapValues{(_,v)->v.map{it.get("id").toString()}.toSet()}
        changes.forEach{c->val table=c.getString("table");val key=if(table=="import_sources")"source_key"else "id";if(canonical(store.one("SELECT * FROM $table WHERE $key=?",c.get("id")))!=canonical(c.value("after")))throw AiActionException("AI_UNDO_CONFLICT","相关数据已被后续修改")
            if(c.value("before")==null&&table=="items"){val item=c.get("id");store.query("SELECT id FROM list_entries WHERE item_id=?",item).objects().forEach{ref->if(ref.get("id").toString() !in (changed["list_entries"]?:emptySet()))throw AiActionException("AI_UNDO_CONFLICT","物品已被其他清单引用")};if(store.one("SELECT item_id FROM item_photos WHERE item_id=?",item)!=null||store.one("SELECT item_id FROM import_sources WHERE item_id=?",item)!=null)throw AiActionException("AI_UNDO_CONFLICT","物品已有图片或订单关联")}
            if(c.value("before")==null&&table in setOf("items","lists","reminders")){val ref=when(table){"items"->"item_history" to "item_id";"lists"->"list_entries" to "list_id";else->"reminder_logs" to "reminder_id"};store.query("SELECT id FROM ${ref.first} WHERE ${ref.second}=?",c.get("id")).objects().forEach{row->if(row.get("id").toString() !in (changed[ref.first]?:emptySet()))throw AiActionException("AI_UNDO_CONFLICT","记录已有后续关联，不能撤销")}}
            if(table=="metadata"&&(c.value("before")==null||c.optJSONObject("before")?.value("value")!=c.optJSONObject("after")?.value("value"))){val m=c.getJSONObject("after");store.query("SELECT * FROM items").objects().forEach{item->if(item.get("id").toString() !in (changed["items"]?:emptySet())&&if(m.getString("kind")=="tag")JSONArray(item.getString("tags_json")).values().contains(m.getString("value"))else item.optString(m.getString("kind"))==m.getString("value"))throw AiActionException("AI_UNDO_CONFLICT","分类或位置已被其他物品使用")}}
        }
        changes.reversed().forEach{c->val table=c.getString("table");val key=if(table=="import_sources")"source_key"else "id";val before=c.optJSONObject("before");if(before==null)store.exec("DELETE FROM $table WHERE $key=?",c.get("id"))else{val columns=before.keys().asSequence().toList();val values=columns.map{before.value(it)};if(store.one("SELECT * FROM $table WHERE $key=?",c.get("id"))!=null)store.exec("UPDATE $table SET "+columns.joinToString(","){"$it=?"}+" WHERE $key=?",*(values+c.get("id")).toTypedArray())else store.exec("INSERT INTO $table (${columns.joinToString(",")}) VALUES(${columns.joinToString(","){"?"}})",*values.toTypedArray())}}
        r.put("status","undone").put("can_undo",false);store.putLocal("$scope:household:$rid",r.toString());journal("undo",obj("request_id" to rid));store.markAiBusinessChanged();r
    }
}
