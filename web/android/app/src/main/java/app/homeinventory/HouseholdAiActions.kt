package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

internal class AiActionException(val codeName:String,message:String,val status:Int=409):IllegalArgumentException(message)

/** Device-local action receipts and one subset undo point, never AI credentials. */
internal class HouseholdAiActions(private val store:HouseholdStore) {
    private fun obj(vararg pairs:Pair<String,Any?>)=HouseholdStore.json(*pairs)
    private fun <T> transaction(block:()->T):T=synchronized(store){store.transaction(block)}
    private fun lock(){store.putLocal("ai:write-lock","1")}
    private fun member(){store.aiMemberId()}
    private fun currentGeneration():String {
        val current=store.local("ai:generation")?:HouseholdStore.randomId().also{store.putLocal("ai:generation",it)}
        check(Regex("^[a-f0-9]{32}$").matches(current)){"AI local generation is invalid"}
        return current
    }
    private fun expected(value:Any?):String {
        val current=currentGeneration()
        require(value is String&&Regex("^[a-f0-9]{32}$").matches(value)){"AI 数据代次不正确，请重新读取"}
        if(value!=current)throw AiActionException("AI_STALE_GENERATION","家庭数据已被替换，请重新整理后再登记")
        return current
    }
    private fun validateId(value:Any?):String {
        require(value is String&&Regex("^[a-zA-Z0-9_-]{1,80}$").matches(value)){"AI 请求编号不正确"}
        return value
    }
    private fun keys(value:JSONObject,vararg allowed:String){
        require(value.keys().asSequence().all{it in allowed}){"AI 数据包含不支持的字段"}
    }
    private fun sensitive(key:String)=Regex("api.?key|secret|password|token|credential|auth|permission|admin|owner|photo|image",RegexOption.IGNORE_CASE).containsMatchIn(key)
    private fun document(value:Any?,mode:String):JSONObject {
        if(mode=="organize")return HouseholdAiOrganizer.document(value)
        require(value is JSONObject){"AI 整理文档应为对象"}
        keys(value,"format","version","metadata","items","reminders","lists")
        val version=value.value("version")
        require(value.value("format")=="household-import"&&(version is Int||version is Long)&&(version as Number).toLong()==1L){"AI 整理文档版本不正确"}
        require(HouseholdImport.aiCanonical(value).toByteArray(Charsets.UTF_8).size<=5*1024*1024){"AI 整理文档不能超过5 MiB"}
        val arrays=linkedMapOf<String,JSONArray>()
        for(section in listOf("metadata","items","reminders","lists")){
            val rows=if(value.has(section))value.opt(section)else JSONArray()
            require(rows is JSONArray){"$section 应为数组"}
            if(section in setOf("reminders","lists"))require(rows.length()==0){"AI 本次只支持物品和收纳资料"}
            arrays[section]=rows
        }
        val metadata=arrays.getValue("metadata");val items=arrays.getValue("items")
        require(metadata.length().toLong()+items.length() in 1L..20000L&&(mode!="daily"||items.length()>0)){"AI 整理文档需要有效记录，一次最多20,000条"}
        for(raw in metadata.values()){
            require(raw is JSONObject){"AI 基础资料应为对象"}
            keys(raw,"kind","value","fields","custom_fields")
            val name=raw.value("value")
            require(raw.value("kind") in setOf("location","category","state","tag","brand")&&name is String&&name.trim().isNotEmpty()){"AI 基础资料名称或类型不正确"}
            val custom=raw.value("custom_fields")
            val customFields=when(custom){is JSONArray->custom.values();is JSONObject->custom.keys().asSequence().map{custom.value(it)}.toList();else->emptyList()}
            for(field in customFields){
                if(field is JSONObject){
                    keys(field,"key","label","type")
                    val key=field.value("key")
                    require(key !is String||!sensitive(key)){"AI 自定义字段不能包含凭据、权限或图片"}
                }else require(field !is JSONArray||field.length()==0){"AI 数据包含不支持的字段"}
            }
        }
        for(raw in items.values()){
            require(raw is JSONObject){"AI 物品应为对象"}
            keys(raw,"key","name","quantity","location","category","state","brand","unit","min_quantity","reminder_days","reminder_time","due_date","purchased_date","shelf_life_days","price","season","tags","custom_values","note")
            val name=raw.value("name");val quantity=raw.value("quantity")
            require(name is String&&name.trim().isNotEmpty()&&quantity is Number&&quantity.toDouble().isFinite()&&quantity.toDouble()>=0){"AI 物品需要名称和有效的实际数量"}
            raw.value("custom_values")?.let{custom->
                require(custom is JSONObject){"AI 自定义字段应为对象"}
                val customKeys=custom.keys().asSequence().toList()
                require(customKeys.isEmpty()||customKeys!=(0 until customKeys.size).map{it.toString()}){"AI 自定义字段应为对象"}
                customKeys.forEach{key->
                    val child=custom.value(key)
                    require(!sensitive(key)&&(child==null||child is String||child is Number||child is Boolean)){"AI 自定义字段不能包含嵌套数据、凭据、权限或图片"}
                }
            }
        }
        return value
    }
    private fun input(body:JSONObject,commit:Boolean):Pair<String,JSONObject> {
        val organize=body.value("mode")=="organize"
        val allowed=listOf("generation","mode","document")+if(organize)listOf("version")else emptyList()
        keys(body,*(allowed+if(commit)listOf("request_id","preview_hash")else emptyList()).toTypedArray())
        val mode=body.value("mode")
        if(organize){val version=body.value("version");require((version is Int||version is Long)&&(version as Number).toLong()==3L){"AI 整理操作版本不正确"}}
        else require(mode=="daily"||mode=="setup"){"AI 整理模式不正确"}
        val parsedMode=mode as String
        return parsedMode to document(body.value("document"),parsedMode)
    }
    private fun hash(value:Any?)=HouseholdStore.sha(HouseholdImport.aiCanonical(value))
    private fun timestamp()=OffsetDateTime.now(ZoneId.of("Asia/Shanghai")).withNano(0).format(DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ssXXX"))
    private fun previewFor(generation:String,mode:String,document:JSONObject):JSONObject {
        val result=HouseholdImport(store).preview(obj("document" to document))
        result.put("source_hash",hash(document))
        result.put("duplicate",false).put("can_commit",result.getJSONArray("errors").length()==0)
        val fingerprint=obj("generation" to generation,"mode" to mode,"document" to document,"records" to result.getJSONObject("records"))
        if(mode=="organize"){fingerprint.put("version",3);result.put("version",3)}
        result.put("hash",hash(fingerprint))
        return result.put("generation",generation).put("mode",mode)
    }
    fun context():JSONObject=transaction{lock();member();obj("generation" to currentGeneration(),"intent_version" to 2,"features" to JSONArray(listOf("organizer_full","household_tools_v4")),"supported_operations" to JSONArray(listOf("ask","query","add_items","setup_draft","update_items","archive_items")))}
    fun resetGeneration(){transaction{lock();store.putLocal("ai:generation",HouseholdStore.randomId());store.exec("DELETE FROM local_state WHERE key IN ('ai:latest','ai:undo')")}}
    fun preview(body:JSONObject):JSONObject {
        if(body.has("version")&&body.value("mode")!="organize")return HouseholdAiMutations(store).preview(body)
        val (mode,document)=input(body,false)
        return transaction{lock();member();previewFor(expected(body.value("generation")),mode,document)}
    }
    private fun stored(id:String)=store.local("ai:receipt:$id")?.let{JSONObject(it)}
    private fun rows(table:String,column:String,ids:JSONArray):JSONArray {
        val result=JSONArray()
        ids.values().chunked(400).forEach{chunk->
            val sql="SELECT * FROM $table WHERE $column IN (${chunk.joinToString(","){"?"}}) ORDER BY id"
            store.query(sql,*chunk.toTypedArray()).objects().forEach{result.put(it)}
        }
        return result
    }
    private fun requestHash(mode:String,document:JSONObject):String {
        val request=obj("mode" to mode,"document" to document)
        if(mode=="organize")request.put("version",3)
        return hash(request)
    }
    private fun reminderSeries(reminders:JSONArray):JSONArray {
        val series=reminders.objects().map{it.getString("series_id")}.distinct()
        return JSONArray(series.chunked(400).flatMap{chunk->store.query("SELECT * FROM reminders WHERE series_id IN (${chunk.joinToString(","){"?"}}) ORDER BY id",*chunk.toTypedArray()).objects()}.sortedBy{it.getLong("id")})
    }
    fun cancel(id:String,body:JSONObject):JSONObject {
        if(body.value("mode")!="organize")return HouseholdAiMutations(store).cancel(id,body)
        val (mode,document)=input(body,false);val checkedId=validateId(id);val requestHash=requestHash(mode,document)
        return transaction{
            lock();member();val generation=expected(body.value("generation"));val old=stored(checkedId)
            if(old!=null){
                if(old.getJSONObject("receipt").getString("generation")!=generation||old.getString("request_hash")!=requestHash)throw AiActionException("AI_REQUEST_CONFLICT","此请求编号已经用于其他操作")
                return@transaction obj("version" to 3,"cancelled" to false,"request_id" to checkedId,"generation" to generation,"mode" to mode,"receipt" to renderReceipt(old.getJSONObject("receipt")))
            }
            val cancelled=HouseholdAiMutations(store).cancelled(checkedId)
            if(cancelled!=null){if(cancelled.optString("generation")!=generation||cancelled.optString("request_hash")!=requestHash)throw AiActionException("AI_REQUEST_CONFLICT","此请求编号已经用于其他操作")}
            else store.putLocal("ai:cancelled:$checkedId",HouseholdImport.aiCanonical(obj("generation" to generation,"request_hash" to requestHash)))
            obj("version" to 3,"cancelled" to true,"request_id" to checkedId,"generation" to generation,"mode" to mode)
        }
    }
    fun commit(body:JSONObject):JSONObject {
        if(body.has("version")&&body.value("mode")!="organize")return HouseholdAiMutations(store).commit(body)
        val (mode,document)=input(body,true);val id=validateId(body.value("request_id"))
        val requestHash=requestHash(mode,document)
        return transaction{
            lock();member();val generation=expected(body.value("generation"))
            val old=stored(id)
            if(old!=null){
                if(old.getJSONObject("receipt").getString("generation")!=generation)throw AiActionException("AI_REQUEST_CONFLICT","此请求编号属于旧家庭数据，请使用新编号")
                if(old.getString("request_hash")!=requestHash)throw AiActionException("AI_REQUEST_CONFLICT","此请求编号已用于其他内容，请重新登记")
                return@transaction renderReceipt(old.getJSONObject("receipt"))
            }
            HouseholdAiMutations(store).cancelled(id)?.let{cancelled->
                if(mode=="organize"&&cancelled.optString("generation")==generation&&cancelled.optString("request_hash")==requestHash)throw AiActionException("AI_REQUEST_CANCELLED","此操作请求已被放弃，迟到的提交不会再执行")
                throw AiActionException("AI_REQUEST_CONFLICT","此请求编号已用于已取消的操作")
            }
            val preview=previewFor(generation,mode,document);val previewHash=body.value("preview_hash")
            require(previewHash is String&&Regex("^[a-f0-9]{64}$").matches(previewHash)){"请先核对 AI 预览再登记"}
            if(preview.getString("hash")!=previewHash)throw AiActionException("AI_PREVIEW_CHANGED","AI 预览已变化，请重新核对")
            require(preview.getBoolean("can_commit")){"AI 必填信息有误或没有新增记录，请修正后重新预览"}
            val records=preview.getJSONObject("records");val created=HouseholdImport(store).appendRecords(records)
            val itemIds=created.getJSONArray("item_ids");val metadataIds=created.getJSONArray("metadata_ids")
            val reminderIds=created.getJSONArray("reminder_ids");val listIds=created.getJSONArray("list_ids")
            val items=rows("items","id",itemIds);val metadata=rows("metadata","id",metadataIds)
            val reminders=rows("reminders","id",reminderIds);val lists=rows("lists","id",listIds);val entries=rows("list_entries","list_id",listIds)
            val summary=preview.getJSONObject("summary").put("items",items.length()).put("metadata",metadata.length()).put("total_quantity",items.objects().sumOf{it.getDouble("quantity")})
            val publicItems=JSONArray(items.objects().map{source->JSONObject(HouseholdImport.aiCanonical(source)).apply{
                put("tags",JSONArray(getString("tags_json")));put("custom_values",JSONObject(getString("custom_json")))
                remove("tags_json");remove("custom_json")
            }})
            val publicMetadata=JSONArray(metadata.objects().map{row->obj("id" to row.getLong("id"),"kind" to row.getString("kind"),"value" to row.getString("value"),"fields" to JSONArray(row.getString("fields_json")),"custom_fields" to JSONArray(row.getString("custom_fields_json")))})
            val result=obj("id" to id,"request_id" to id,"generation" to generation,"mode" to mode,"document_hash" to hash(records),"status" to "committed","created_at" to timestamp(),"undone_at" to null,"item_ids" to itemIds,"metadata_ids" to metadataIds,"items" to publicItems,"metadata" to publicMetadata,"summary" to summary,"warnings" to preview.getJSONArray("warnings"))
            if(mode=="organize"){
                val byList=entries.objects().groupBy{it.getLong("list_id")}
                result.put("version",3).put("reminder_ids",reminderIds).put("list_ids",listIds).put("reminders",reminders).put("lists",JSONArray(lists.objects().map{list->JSONObject(HouseholdImport.aiCanonical(list)).put("entries",JSONArray(byList[list.getLong("id")].orEmpty()))}))
            }
            store.putLocal("ai:receipt:$id",HouseholdImport.aiCanonical(obj("request_hash" to requestHash,"receipt" to result)))
            // JSONObject.toString turns some large SQL REAL values into integer
            // tokens. Preserve their canonical representation across reopening
            // so a fresh batch cannot falsely appear modified before undo.
            val point=obj("request_id" to id,"generation" to generation,"items" to items,"metadata" to metadata,"item_history" to rows("item_history","item_id",itemIds))
            if(mode=="organize")point.put("version",3).put("reminders",reminders).put("lists",lists).put("list_entries",entries).put("reminder_logs",rows("reminder_logs","reminder_id",reminderIds)).put("reminder_series",reminderSeries(reminders))
            store.putLocal("ai:undo",HouseholdImport.aiCanonical(point))
            store.putLocal("ai:latest",id);store.exec("DELETE FROM local_state WHERE key='ai:household-latest'")
            renderReceipt(result).also{store.markAiBusinessChanged()}
        }
    }
    private fun undoConflict(point:JSONObject):String? {
        val items=point.getJSONArray("items");val metadata=point.getJSONArray("metadata")
        val ids=JSONArray(items.objects().map{it.getLong("id")})
        if(HouseholdImport.aiCanonical(items)!=HouseholdImport.aiCanonical(rows("items","id",ids)))return "本批物品已被修改或删除，不能整批撤销"
        if(HouseholdImport.aiCanonical(point.getJSONArray("item_history"))!=HouseholdImport.aiCanonical(rows("item_history","item_id",ids)))return "本批物品已有后续操作记录，不能整批撤销"
        val ownLists=point.optJSONArray("lists")?.objects()?.map{it.getLong("id")}?.toSet().orEmpty()
        for(table in listOf("item_photos","list_entries","import_sources"))for(chunk in ids.values().chunked(400)){
            val references=store.query("SELECT * FROM $table WHERE item_id IN (${chunk.joinToString(","){"?"}})",*chunk.toTypedArray()).objects()
            if(references.any{table!="list_entries"||it.getLong("list_id") !in ownLists})return "本批物品已有图片、清单或订单关联，不能整批撤销"
        }
        if(point.optInt("version",1)==3){
            val reminders=point.getJSONArray("reminders");val reminderIds=JSONArray(reminders.objects().map{it.getLong("id")})
            if(HouseholdImport.aiCanonical(reminders)!=HouseholdImport.aiCanonical(rows("reminders","id",reminderIds)))return "本批事项已被修改、完成或删除，不能整批撤销"
            if(HouseholdImport.aiCanonical(point.getJSONArray("reminder_logs"))!=HouseholdImport.aiCanonical(rows("reminder_logs","reminder_id",reminderIds))||HouseholdImport.aiCanonical(point.getJSONArray("reminder_series"))!=HouseholdImport.aiCanonical(reminderSeries(reminders)))return "本批事项已有完成或续期记录，不能整批撤销"
            val lists=point.getJSONArray("lists");val listIds=JSONArray(lists.objects().map{it.getLong("id")})
            if(HouseholdImport.aiCanonical(lists)!=HouseholdImport.aiCanonical(rows("lists","id",listIds))||HouseholdImport.aiCanonical(point.getJSONArray("list_entries"))!=HouseholdImport.aiCanonical(rows("list_entries","list_id",listIds)))return "本批清单或项目已被修改或删除，不能整批撤销"
        }
        val metadataIds=JSONArray(metadata.objects().map{it.getLong("id")})
        if(HouseholdImport.aiCanonical(metadata)!=HouseholdImport.aiCanonical(rows("metadata","id",metadataIds)))return "本批新增资料已被修改或删除，不能整批撤销"
        if(metadata.length()>0){
            val owned=items.objects().map{it.getLong("id")}.toSet()
            val wanted=metadata.objects().groupBy{it.getString("kind")}.mapValues{(_,values)->values.map{it.getString("value")}.toSet()}
            for(item in store.query("SELECT id,location,category,state,brand,tags_json FROM items").objects()){
                if(item.getLong("id") in owned)continue
                for(kind in listOf("location","category","state","brand"))if(item.getString(kind) in wanted[kind].orEmpty())return "本批新增资料已被其他物品使用，不能整批撤销"
                for(tag in JSONArray(item.getString("tags_json")).values())if(tag is String&&tag in wanted["tag"].orEmpty())return "本批新增标签已被其他物品使用，不能整批撤销"
            }
        }
        return null
    }
    internal fun renderReceipt(source:JSONObject):JSONObject {
        val result=JSONObject(HouseholdImport.aiCanonical(source));val id=result.getString("request_id")
        var reason:String?=null;var canUndo=false
        if(result.getString("status")=="undone")reason="本批已经撤销"
        else if(store.local("ai:latest")!=id)reason="已有更新的 AI 登记或本批撤销资格已失效"
        else{
            val point=store.local("ai:undo")?.let{JSONObject(it)}
            if(point==null||point.optString("request_id")!=id||point.optString("generation")!=result.getString("generation"))reason="本批撤销点已失效"
            else{reason=if(point.optInt("version",1)==2)HouseholdAiMutations(store).undoConflict(point)else undoConflict(point);canUndo=reason==null}
        }
        return result.put("can_undo",canUndo).put("undo_reason",reason?:JSONObject.NULL)
    }
    fun action(id:String,generation:String?=null):JSONObject {
        val checkedId=validateId(id)
        return transaction{
            lock();member();val current=if(generation==null)currentGeneration()else expected(generation)
            val stored=stored(checkedId)?:run{
                val cancelled=HouseholdAiMutations(store).cancelled(checkedId)
                if(cancelled?.optString("generation")==current)throw AiActionException("AI_REQUEST_CANCELLED","此操作请求已被放弃，迟到的提交不会再执行")
                throw AiActionException("AI_ACTION_NOT_FOUND","没有找到此 AI 登记回执",404)
            }
            if(stored.getJSONObject("receipt").getString("generation")!=current)throw AiActionException("AI_STALE_GENERATION","此回执属于替换前的家庭数据")
            renderReceipt(stored.getJSONObject("receipt"))
        }
    }
    fun undo(id:String,body:JSONObject):JSONObject {
        val checkedId=validateId(id);keys(body,"generation")
        return transaction{
            lock();member();val generation=expected(body.value("generation"))
            val stored=stored(checkedId)?:throw AiActionException("AI_ACTION_NOT_FOUND","没有找到此 AI 登记回执",404)
            val receipt=stored.getJSONObject("receipt")
            if(receipt.getString("generation")!=generation)throw AiActionException("AI_STALE_GENERATION","此回执属于替换前的家庭数据")
            if(receipt.getString("status")=="undone")return@transaction renderReceipt(receipt)
            if(store.local("ai:latest")!=checkedId)throw AiActionException("AI_NOT_LATEST","只能撤销最近一批 AI 登记")
            val point=store.local("ai:undo")?.let{JSONObject(it)}
            if(point==null||point.optString("request_id")!=checkedId||point.optString("generation")!=generation)throw AiActionException("AI_UNDO_CONFLICT","本批撤销点已失效")
            if(point.optInt("version",1)==2)return@transaction HouseholdAiMutations(store).undo(stored,point)
            undoConflict(point)?.let{throw AiActionException("AI_UNDO_CONFLICT",it)}
            if(point.optInt("version",1)==3){
                receipt.getJSONArray("list_ids").values().forEach{store.exec("DELETE FROM list_entries WHERE list_id=?",it);store.exec("DELETE FROM lists WHERE id=?",it)}
                receipt.getJSONArray("reminder_ids").values().forEach{store.exec("DELETE FROM reminders WHERE id=?",it)}
            }
            receipt.getJSONArray("item_ids").values().forEach{store.exec("DELETE FROM items WHERE id=?",it)}
            receipt.getJSONArray("metadata_ids").values().forEach{store.exec("DELETE FROM metadata WHERE id=?",it)}
            receipt.put("status","undone").put("undone_at",timestamp())
            store.putLocal("ai:receipt:$checkedId",HouseholdImport.aiCanonical(stored))
            store.exec("DELETE FROM local_state WHERE key IN ('ai:latest','ai:undo')")
            renderReceipt(receipt).also{store.markAiBusinessChanged()}
        }
    }
}
