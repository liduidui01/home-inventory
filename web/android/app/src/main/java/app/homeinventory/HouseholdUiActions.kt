package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject

/** User initiated transactions do not require a configured model or use AI receipt state. */
internal class HouseholdUiActions(private val store:HouseholdStore) {
    private val tools get()=HouseholdAiHousehold(store,"ui")
    fun context():JSONObject=store.transaction {
        store.aiMemberId();val gen=store.local("ai:generation")?:HouseholdAiActions(store).context().getString("generation")
        HouseholdStore.json("generation" to gen,"revision" to store.revision())
    }
    private fun plan(d:JSONObject):JSONArray {
        require(d.keys().asSequence().all{it in setOf("request_id","generation","revision","action","ids","values")}){"操作包含不支持的字段"}
        val ids=d.optJSONArray("ids")?:throw IllegalArgumentException("请选择记录")
        require(ids.length() in 1..10000&&ids.values().all{(it is Int||it is Long)&&(it as Number).toLong()>0}&&ids.values().map{it.toString()}.distinct().size==ids.length()){"请选择1至10000条不重复记录"}
        val action=d.optString("action");val v=if(d.has("values"))d.optJSONObject("values")?:throw IllegalArgumentException("操作字段不正确") else JSONObject();var op=action;var resource="items"
        val fields=when(action){
            "consume","restock"->{store.number(v.value("quantity"),0.000001,"数量");setOf("quantity")}
            "move","categorize"->{val field=if(action=="move")"location"else"category";require(v.value(field) is String){"请选择目标"};op="update";setOf(field)}
            "archive","restore"->emptySet()
            "complete"->{resource="reminders";emptySet()}
            "reorder_reminder"->{
                val anchor=v.value("anchor")
                val due=v.value("date")
                require(ids.length()==1&&(anchor is Int||anchor is Long)&&(anchor as Number).toLong()>0&&due is String&&v.value("position") in setOf("before","after")){"请选择待办的新位置"}
                store.date(due)
                resource="reminders";op="reorder";setOf("anchor","date","position")
            }
            else->throw IllegalArgumentException("不支持的直接操作")
        }
        require(v.keys().asSequence().all{it in fields}){"操作字段不正确"}
        return JSONArray(ids.values().map{HouseholdStore.json("resource" to resource,"action" to op,"id" to it,"values" to v)})
    }
    private fun save(d:JSONObject):JSONObject=store.transaction {
        require(d.keys().asSequence().all{it in setOf("request_id","generation","revision","action","ids","values")}){"表单包含不支持的字段"}
        store.aiMemberId();val gen=d.optString("generation");if(gen!=store.local("ai:generation"))throw AiActionException("AI_STALE_GENERATION","家庭数据已替换")
        val rid=d.optString("request_id");require(Regex("^[a-zA-Z0-9_-]{1,80}$").matches(rid)){"请求编号不正确"}
        val ids=d.optJSONArray("ids")?:throw IllegalArgumentException("记录编号不正确");require(ids.length()<=1&&ids.values().all{(it is Int||it is Long)&&(it as Number).toLong()>0}){"记录编号不正确"}
        val values=d.optJSONObject("values")?:throw IllegalArgumentException("表单数据不正确");val action=d.getString("action");val hash=HouseholdStore.sha(HouseholdImport.aiCanonical(JSONArray().put(action).put(ids).put(values)))
        store.local("ui:form:$rid")?.let{raw->val r=JSONObject(raw);if(r.optString("generation")!=gen||r.optString("request_hash")!=hash)throw AiActionException("UI_REQUEST_CONFLICT","请求编号已用于其他内容");return@transaction r}
        if(store.local("ui:household:$rid")!=null)throw AiActionException("UI_REQUEST_CONFLICT","请求编号已用于其他操作")
        if(store.local("ui:household-cancel:$rid")!=null)throw AiActionException("AI_REQUEST_CANCELLED","这次操作已取消")
        if(d.value("revision")!=store.revision())throw AiActionException("UI_TARGET_CHANGED","家庭数据有更新，请核对后重新保存")
        val resource=mapOf("save_item" to "items","save_reminder" to "reminders","save_list" to "lists").getValue(action)
        val target=if(ids.length()>0)ids.getLong(0)else null
        val before=target?.let{store.one("SELECT * FROM $resource WHERE id=?",it)}
        val result=store.dispatch("/$resource"+(if(target!=null)"/$target"else ""),if(target!=null)"PUT"else"POST",values)
        val actual=target?:((result as? JSONObject)?.value("id") as? Number)?.toLong()
        val after=actual?.let{store.one("SELECT * FROM $resource WHERE id=?",it)}
        listOfNotNull(before,after).forEach{it.remove("updated_by");it.remove("created_by")}
        tools.journal("ui form save",HouseholdStore.json("resource" to resource,"id" to actual,"before" to before,"after" to after));store.markAiBusinessChanged()
        val r=HouseholdStore.json("version" to 1,"request_id" to rid,"request_hash" to hash,"generation" to gen,"status" to "committed","results" to JSONArray().put(result),"can_undo" to false);store.putLocal("ui:form:$rid",r.toString());store.exec("DELETE FROM local_state WHERE key IN (SELECT key FROM local_state WHERE key LIKE 'ui:form:%' ORDER BY rowid DESC LIMIT -1 OFFSET 64)");r
    }
    fun commit(d:JSONObject):JSONObject=store.transaction {
        val action=d.optString("action");val rid=d.optString("request_id");val gen=d.optString("generation")
        val newReminder=action=="save_reminder"&&d.optJSONArray("ids")?.length()==0
        if(action in setOf("save_item","save_reminder","save_list")&&(!newReminder||store.local("ui:form:$rid")!=null))return@transaction save(d)
        val ops=if(newReminder){
            require(d.keys().asSequence().all{it in setOf("request_id","generation","revision","action","ids","values")}){"表单包含不支持的字段"}
            val values=d.optJSONObject("values")?:throw IllegalArgumentException("表单数据不正确")
            JSONArray().put(HouseholdStore.json("resource" to "reminders","action" to "create","values" to values))
        }else plan(d)
        if(store.local("ui:form:$rid")!=null)throw AiActionException("UI_REQUEST_CONFLICT","请求编号已用于其他操作")
        val request=HouseholdStore.json("version" to 4,"generation" to gen,"request_id" to rid,"operations" to ops)
        if(store.local("ui:household:$rid")!=null){tools.commit(request);return@transaction receipt(rid,gen)}
        if(d.value("revision")!=store.revision())throw AiActionException("UI_TARGET_CHANGED","家庭数据有更新，请刷新后重新操作")
        val prepared=tools.preview(HouseholdStore.json("version" to 4,"generation" to gen,"operations" to ops));request.put("preview_hash",prepared.getString("hash"))
        val r=tools.commit(request).put("after_revision",store.revision());store.putLocal("ui:household:$rid",r.toString())
        store.exec("DELETE FROM local_state WHERE key IN (SELECT key FROM local_state WHERE key LIKE 'ui:household:%' ORDER BY rowid DESC LIMIT -1 OFFSET 64)")
        r
    }
    fun receipt(rid:String,gen:String):JSONObject=store.transaction {store.aiMemberId();if(gen!=store.local("ai:generation"))throw AiActionException("AI_STALE_GENERATION","家庭数据已替换");store.local("ui:form:$rid")?.let{return@transaction JSONObject(it)};val r=tools.receipt(rid,gen);r.put("can_undo",r.getBoolean("can_undo")&&r.optString("after_revision")==store.revision());r}
    fun cancel(rid:String,d:JSONObject):JSONObject=store.transaction {if(store.local("ui:form:$rid")!=null)HouseholdStore.json("cancelled" to false,"receipt" to receipt(rid,d.optString("generation")))else tools.cancel(rid,d)}
    fun undo(rid:String,d:JSONObject):JSONObject=store.transaction {
        val r=receipt(rid,d.optString("generation"));if(r.optString("status")=="undone")return@transaction r
        if(!r.getBoolean("can_undo"))throw AiActionException("UI_UNDO_CONFLICT","数据已有后续修改，不能撤销；请查看当前记录")
        tools.undo(rid,d)
    }
}
