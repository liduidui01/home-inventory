package app.homeinventory

import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.util.Locale

private class UnknownOrderFormat(message:String,val tableText:String=""):IllegalArgumentException(message)

internal class HouseholdOrderImport(private val store:HouseholdStore) {
    private val rules=store.orderImportRules()
    private val aliases=rules.getJSONObject("aliases")
    private val maximumRows=20_000
    private val maximumFile=8*1024*1024
    private data class Source(val value:Any?,val row:Int,val file:String,val sheet:String="",val order:Boolean=false)
    private data class FileCounts(var rows:Int=0,var records:Int=0)
    private fun key(value:String)=value.removePrefix("\uFEFF").trim().let{aliases.optString(it,it)}

    fun preview(body:JSONObject):JSONObject {
        val errors=JSONArray()
        val warnings=JSONArray()
        val raw=mutableListOf<Source>()
        val files=linkedMapOf<String,FileCounts>()
        var unknown:UnknownOrderFormat?=null
        val inspect=body.optBoolean("assistant_inspect")
        when {
            body.has("files")->{
                val batch=body.getJSONArray("files")
                require(batch.length() in 1..30){"请选择1至30个文件"}
                var total=0L
                batch.objects().forEachIndexed { index,file ->
                    val name=file.optString("name","文件${index+1}").replace('\\','/').substringAfterLast('/')
                    files.getOrPut(name){FileCounts()}
                    try {
                        val encoded=file.getString("content_base64")
                        require(encoded.length<=((maximumFile+2)/3)*4){"单文件最多8MB"}
                        val bytes=Base64.decode(encoded,Base64.DEFAULT)
                        total+=bytes.size
                        require(bytes.isNotEmpty()&&bytes.size<=maximumFile&&total<=25L*1024*1024){"单文件最多8MB，整批最多25MB"}
                        raw+=read(bytes,name.substringAfterLast('.', "").lowercase(Locale.ROOT),name)
                    }catch(e:Exception){
                        if(batch.length()==1&&e is UnknownOrderFormat)unknown=e
                        errors.put(obj("row" to 0,"file" to name,"message" to (e.message?:"无法读取表格")))
                    }
                }
            }
            body.has("records")->body.getJSONArray("records").values().forEachIndexed{index,row->raw+=Source(row,index+2,"手动记录")}
            else->try {
                raw+=read(body.optString("content").toByteArray(Charsets.UTF_8),body.optString("format","csv").lowercase(Locale.ROOT),"粘贴内容")
            }catch(e:UnknownOrderFormat){
                if(!inspect)throw e
                unknown=e
                errors.put(obj("row" to 0,"message" to e.message))
            }
        }
        require(raw.size<=maximumRows){"一次最多导入20,000条物品"}
        val knownSources=store.query("SELECT source_key FROM import_sources").objects().map{it.getString("source_key")}.toSet()
        val knownNames=store.query("SELECT DISTINCT name FROM items").objects().map{it.getString("name")}.toSet()
        val seen=hashSetOf<String>()
        val rows=JSONArray()
        val categories=linkedMapOf<String,Pair<Int,Double>>()
        var totalQuantity=0.0
        var duplicates=0
        var already=0
        var missingExpiry=0
        for(source in raw) {
            val file=files.getOrPut(source.file){FileCounts()};file.rows++
            fun issue(message:String)=obj("row" to source.row,"file" to source.file,"sheet" to source.sheet,"message" to message)
            try {
                val record=normalize(source)
                store.validateItem(record)
                val sourceKey=record.value("_source_key") as? String
                val duplicate=sourceKey!=null&&!seen.add(sourceKey)
                val imported=sourceKey in knownSources
                if(duplicate)duplicates++ else if(imported)already++
                record.put("_duplicate_in_batch",duplicate).put("_already_imported",imported)
                rows.put(record);file.records++
                val quantity=record.getDouble("quantity");totalQuantity+=quantity
                val category=record.getString("category")
                val count=categories[category]?: (0 to 0.0)
                categories[category]=(count.first+1) to (count.second+quantity)
                if(record.getString("_expiry_policy")=="needs_expiry")missingExpiry++
                if(record.getBoolean("_quantity_defaulted"))warnings.put(issue("未提供数量列，按1件录入，请核对"))
                if(sourceKey==null&&!source.order&&record.getString("name") in knownNames)warnings.put(issue("已有同名物品，会新增一条记录"))
            }catch(e:IllegalArgumentException){errors.put(issue(e.message?:"物品资料不正确"))}
        }
        if(raw.isEmpty()&&errors.length()==0)errors.put(obj("row" to 0,"message" to "没有读取到物品记录"))
        val summary=obj("source_rows" to raw.size,"records" to rows.length(),"total_quantity" to totalQuantity,
            "uncategorized" to (categories["未分类"]?.first?:0),"duplicates" to duplicates,"already_imported" to already,"shelf_life_missing" to missingExpiry,
            "category_counts" to JSONArray(categories.map{(category,count)->obj("category" to category,"count" to count.first,"quantity" to count.second)}),
            "files" to JSONArray(files.map{(name,count)->obj("name" to name,"rows" to count.rows,"records" to count.records)}))
        return obj("records" to rows,"errors" to errors,"warnings" to warnings,"summary" to summary,
            "hash" to hash(rows),"can_commit" to (errors.length()==0&&rows.length()>duplicates+already)).also {
            if(inspect)it.put("recognized",unknown==null).put("extraction_text",unknown?.tableText?:JSONObject.NULL).put("revision",store.revision())
        }
    }

    fun commit(body:JSONObject):JSONObject=store.transaction {
        val rows=body.getJSONArray("records")
        require(rows.length() in 1..maximumRows&&body.optString("hash")==hash(rows)){"预览已变化，请重新预览"}
        val knownSources=store.query("SELECT source_key FROM import_sources").objects().map{it.getString("source_key")}.toHashSet()
        val categories=hashSetOf<String>()
        val ids=JSONArray()
        var skipped=0
        rows.objects().forEach { row ->
            val key=row.value("_source_key")
            require(key==null||key is String&&Regex("[a-f0-9]{64}").matches(key)){"订单来源标识不正确"}
            if(key is String&&!knownSources.add(key)){skipped++;return@forEach}
            val category=row.getString("category")
            if(categories.add(category)&&store.one("SELECT id FROM metadata WHERE kind='category' AND value=?",category)==null) {
                val fields=when(category){
                    "衣物"->listOf("purchase","price","season","daily_cost","brand","tags","state","note")
                    "食品","药品","日用品"->listOf("expiry","purchase","shelf_life","price","brand","tags","state","note")
                    else->listOf("purchase","price","brand","tags","state","note")
                }
                store.saveMetadata(obj("kind" to "category","value" to category,"fields" to JSONArray(fields)),null)
            }
            val id=store.saveItem(row,null).getLong("id");ids.put(id)
            if(key!=null)store.exec("INSERT INTO import_sources(source_key,item_id,source_file,source_row) VALUES(?,?,?,?)",
                key,id,row.optString("_source_file"),row.optInt("_row"))
        }
        obj("count" to ids.length(),"skipped" to skipped,"total" to rows.length(),"item_ids" to ids)
    }

    private fun hash(rows:JSONArray)=HouseholdStore.sha(HouseholdImport.aiCanonical(rows))
    private fun read(bytes:ByteArray,format:String,file:String):List<Source> {
        if(format=="xlsx") {
            val result=mutableListOf<Source>()
            val unrecognized=mutableListOf<UnknownOrderFormat>()
            var recognized=false
            for(sheet in HouseholdWorkbook.read(bytes)){
                if(sheet.rows.none{row->row.cells.values.any{it.isNotBlank()}})continue
                try {result+=table(sheet.rows,file,sheet.name);recognized=true}
                catch(e:UnknownOrderFormat){unrecognized+=e}
            }
            if(unrecognized.isNotEmpty()){
                if(recognized)throw IllegalArgumentException(unrecognized.first().message)
                throw UnknownOrderFormat(unrecognized.first().message.orEmpty(),unrecognized.joinToString("\n"){it.tableText}.take(60_000))
            }
            return result
        }
        val text=bytes.toString(Charsets.UTF_8).removePrefix("\uFEFF")
        if(format=="json"){
            val parsed=org.json.JSONTokener(text).nextValue()
            if(parsed !is JSONArray||parsed.length()>0&&parsed.values().none{it is JSONObject&&it.keys().asSequence().any{k->key(k)=="name"}})
                throw UnknownOrderFormat("JSON应为物品数组")
            return parsed.values().mapIndexed{index,row->Source(row,index+1,file)}
        }
        require(format=="csv"){"请使用.xlsx、.csv或.json文件；旧版.xls请先另存为.xlsx"}
        return table(csv(text),file,"")
    }

    private fun table(rows:List<HouseholdWorkbook.Row>,file:String,sheet:String):List<Source> {
        var headers:Map<Int,String>?=null
        val result=mutableListOf<Source>()
        for(row in rows) {
            if(row.cells.values.all{it.isBlank()})continue
            val columns=headers
            if(columns==null){
                val candidate=row.cells.mapValues{key(it.value)}.filterValues{it.isNotEmpty()}
                if("name" !in candidate.values){if(row.number>50)break;continue}
                require(candidate.values.toSet().size==candidate.size){"表头中存在重复列"}
                headers=candidate
            }else {
                val data=JSONObject()
                columns.forEach{(column,name)->data.put(name,row.cells[column]?:"")}
                result+=Source(data,row.number,file,sheet,"_order_id" in columns.values)
            }
        }
        if(headers==null)throw UnknownOrderFormat(
            (if(sheet.isEmpty())"" else "工作表“$sheet”：")+"找不到物品名称列",
            if(sheet.isEmpty())"" else buildString {
                appendLine(sheet)
                for(row in rows){if(length>60_000)break;appendLine(row.cells.values.joinToString("\t"))}
            }.take(60_000))
        return result
    }

    private fun csv(text:String):List<HouseholdWorkbook.Row> {
        val rows=mutableListOf<HouseholdWorkbook.Row>()
        val cells=mutableListOf<String>()
        val cell=StringBuilder()
        var quoted=false
        var index=0
        fun finishRow(){
            cells.add(cell.toString());cell.clear()
            rows.add(HouseholdWorkbook.Row(rows.size+1,cells.mapIndexed{column,value->column to value}.toMap()))
            cells.clear()
            require(rows.size<=maximumRows+100){"一次最多导入20,000条物品"}
        }
        while(index<text.length){
            val next=text[index++]
            when {
                next=='"'&&quoted&&text.getOrNull(index)=='"'->{cell.append('"');index++}
                next=='"'&&(quoted||cell.isEmpty())->quoted=!quoted
                !quoted&&next==','->{cells.add(cell.toString());cell.clear()}
                !quoted&&(next=='\n'||next=='\r')->{if(next=='\r'&&text.getOrNull(index)=='\n')index++;finishRow()}
                else->cell.append(next)
            }
        }
        require(!quoted){"CSV 的引号缺少结束符"}
        if(cells.isNotEmpty()||cell.isNotEmpty())finishRow()
        return rows
    }

    private fun normalize(source:Source):JSONObject {
        val input=source.value as? JSONObject?:throw IllegalArgumentException("物品记录格式不正确")
        val row=JSONObject()
        input.keys().forEach{row.put(key(it),input.get(it))}
        fun text(key:String,default:String=""):String {
            val value=row.value(key)?:return default
            require(value is String||value is Number||value is Boolean){"表格字段应为文字、数字或日期"}
            return when(value){true->"1";false->"";else->value.toString()}.trim()
        }
        val orderId=text("_order_id");val order=source.order||orderId.isNotEmpty()
        val name=store.text(row,"name","名称")
        val (inferred,reason,inferredPolicy)=classify(name)
        val category=text("category").ifEmpty{inferred}.let{if(it in setOf("衣服","服装","服饰"))"衣物" else it}
        var unit=text("unit")
        val defaulted=!row.has("quantity")||row.value("quantity")==""
        val rawQuantity=if(defaulted)1 else row.value("quantity")
        val withUnit=(rawQuantity as? String)?.let{Regex("""^\s*(\d+(?:\.\d+)?)\s*(件|个|盒|瓶|包|袋|套|双|条|本|支|节|卷|块|只|把|台|张)\s*$""").matchEntire(it)}
        if(unit.isEmpty()&&withUnit!=null)unit=withUnit.groupValues[2]
        val quantity=store.number(withUnit?.groupValues?.get(1)?:rawQuantity,0.0,"数量")
        require(!order||quantity>0){"订单商品数量必须大于0"}
        val purchase=date(text("purchased_date"))
        var due=date(text("due_date"))
        var shelf:Int?=null
        var shelfNote=""
        val rawShelf=text("shelf_life_days")
        if(rawShelf.isNotEmpty()){
            val days=Regex("""^(\d+)\s*(天|日)?$""").matchEntire(rawShelf)
            if(days!=null){
                shelf=days.groupValues[1].toIntOrNull()
                require(shelf!=null&&shelf<=100000){"保质期需要填写有效天数"}
            }else if(Regex("""^\d+\s*(个月|月|年)$""").matches(rawShelf))shelfNote="表中保质期：$rawShelf；请核对实际到期日"
            else throw IllegalArgumentException("保质期请填写天数，或明确的“月/年”")
        }
        if(due==null&&shelf!=null)due=date(text("produced_date"))?.let{LocalDate.parse(it).plusDays(shelf.toLong()).toString()}
        val policy=when {
            category=="衣物"->{due=null;shelf=null;"purchase_only"}
            due!=null->"explicit_expiry"
            shelf!=null->"shelf_life_known"
            category==inferred->inferredPolicy
            else->policy(category,name)
        }
        val tags=when(val raw=row.value("tags")){
            is String->JSONArray(raw.split(Regex("[|、,，]")).map{it.trim()}.filter{it.isNotEmpty()})
            null->JSONArray()
            else->raw
        }
        val notes=mutableListOf<String>()
        if(!order)notes+=text("note")
        else {
            notes+="数量为订单购买件数，当前余量待核对"
            val sheet=source.sheet.takeIf{it.isNotEmpty()}?.let{" / $it"}?:""
            notes+="订单导入：${source.file}$sheet / 第${source.row}行"
        }
        if(policy=="needs_expiry")notes+="保质期待补充：订单未提供可靠的生产日期或到期日期"
        notes+=shelfNote
        return obj("name" to name,"quantity" to quantity,"unit" to unit.ifEmpty{"件"},"category" to category,
            "purchased_date" to purchase,"due_date" to due,"shelf_life_days" to shelf,"location" to text("location"),
            "state" to text("state",if(order)"待核对" else ""),"brand" to text("brand"),"tags" to tags,
            "note" to notes.filter{it.isNotEmpty()}.joinToString("\n"),"price" to (if(order)null else row.value("price")),
            "min_quantity" to row.value("min_quantity"),"reminder_days" to (row.value("reminder_days")?:store.setting("reminder_days")?.toIntOrNull()?:7),
            "season" to text("season"),"custom_values" to (row.value("custom_values")?:JSONObject()),
            "_row" to source.row,"_source_file" to source.file,"_sheet" to source.sheet,
            "_classification_reason" to (if(category==inferred)reason else "沿用表格分类"),"_expiry_policy" to policy,"_quantity_defaulted" to defaulted).also {
            if(orderId.isNotEmpty()){
                val sourceKey=HouseholdImport.aiCanonical(JSONArray(listOf("order-line-v1",orderId,name,text("_sku")))).replace("/","\\/")
                it.put("_source_key",HouseholdStore.sha(sourceKey))
            }
        }
    }

    private fun date(input:String):String? {
        if(input.isBlank())return null
        val value=input.trim().trim('\'')
        val serial=value.toDoubleOrNull()
        if(serial!=null&&serial>10000&&serial<100000)return LocalDate.of(1899,12,30).plusDays(serial.toLong()).toString()
        val normalized=value.replace('年','-').replace('/','-').replace('月','-').replace("日","")
        val match=Regex("""^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T].*)?$""").matchEntire(normalized)
        return store.date(if(match==null)normalized else "%04d-%02d-%02d".format(Locale.ROOT,match.groupValues[1].toInt(),match.groupValues[2].toInt(),match.groupValues[3].toInt()))
    }

    private fun classify(name:String):Triple<String,String,String> {
        val text=name.lowercase(Locale.ROOT)
        if(Regex(rules.getString("virtual")).containsMatchIn(text))return Triple("未分类","服务或虚拟记录，保留为未分类","none")
        val keywords=rules.getJSONObject("keywords")
        val matches=linkedMapOf<String,Pair<Int,String>>()
        keywords.keys().forEach { category ->
            for(word in keywords.getJSONArray(category).values().filterIsInstance<String>()){
                val score=100+word.length.coerceAtMost(8)
                if(word in text&&score>(matches[category]?.first?:0))matches[category]=score to word
            }
        }
        rules.getJSONArray("overrides").objects().forEach{rule->
            Regex(rule.getString("pattern")).find(text)?.let{matches[rule.getString("category")]=(10*rule.getInt("score")) to it.value}
        }
        if(Regex("(?<![a-z])(?:pla|petg|tpu|abs)(?![a-z])").containsMatchIn(text))matches["工具"]=maxOf(110,matches["工具"]?.first?:0) to "打印材料"
        val ranked=matches.entries.sortedByDescending{it.value.first}
        val best=ranked.firstOrNull()?:return Triple("未分类","未匹配明确商品关键词","none")
        if(ranked.getOrNull(1)?.value?.first==best.value.first)return Triple("未分类","关键词跨类别且无法可靠区分","none")
        return Triple(best.key,"匹配“${best.value.second}”",policy(best.key,name))
    }

    private fun policy(category:String,name:String):String=when(category){
        "衣物","家电","工具"->"purchase_only"
        "食品","药品"->"needs_expiry"
        "日用品"->if(Regex(rules.getString("durable_daily")).containsMatchIn(name))"purchase_only" else "needs_expiry"
        else->"none"
    }
    private fun obj(vararg values:Pair<String,Any?>)=HouseholdStore.json(*values)
}
