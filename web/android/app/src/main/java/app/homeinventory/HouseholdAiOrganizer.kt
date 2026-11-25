package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject

/** Primitive-only household-import drafts. Business normalization remains in HouseholdImport. */
internal object HouseholdAiOrganizer {
    private fun keys(raw:JSONObject,vararg allowed:String){require(raw.keys().asSequence().all{it in allowed}){"AI 数据包含不支持的字段"}}
    private fun objectRow(raw:Any?):JSONObject {require(raw is JSONObject){"AI 整理记录应为对象"};return raw}
    private fun text(raw:JSONObject,key:String,required:Boolean=false){
        val value=raw.value(key)
        require(if(required)value is String&&value.trim().isNotEmpty() else value==null||value is String||value is Number&&value.toDouble().isFinite()){"AI 整理文字格式不正确"}
    }
    private fun number(raw:JSONObject,key:String){val value=raw.value(key);require(value==null||value is String||value is Number&&value.toDouble().isFinite()){"AI 整理数值格式不正确"}}
    private fun sensitive(key:String)=Regex("api.?key|secret|password|token|credential|auth|permission|admin|owner|photo|image",RegexOption.IGNORE_CASE).containsMatchIn(key)
    fun document(value:Any?):JSONObject {
        require(value is JSONObject){"AI 整理文档应为对象"}
        keys(value,"format","version","metadata","items","reminders","lists")
        val version=value.value("version")
        require(value.value("format")=="household-import"&&(version is Int||version is Long)&&(version as Number).toLong()==1L){"AI 整理文档版本不正确"}
        require(HouseholdImport.aiCanonical(value).toByteArray(Charsets.UTF_8).size<=5*1024*1024){"AI 整理文档不能超过5 MiB"}
        val out=JSONObject(HouseholdImport.aiCanonical(value))
        for(section in listOf("metadata","items","reminders","lists")){
            val rows=if(out.has(section))out.opt(section)else JSONArray()
            require(rows is JSONArray){"$section 应为数组"};out.put(section,rows)
        }
        var total=listOf("metadata","items","reminders","lists").sumOf{out.getJSONArray(it).length().toLong()}
        for(raw in out.getJSONArray("metadata").values()){
            val row=objectRow(raw);keys(row,"kind","value","fields","custom_fields")
            require(row.value("kind") in setOf("location","category","state","tag","brand")){"AI 基础资料类型不正确"};text(row,"value",true)
            row.value("fields")?.let{require(it is JSONArray&&it.values().all{field->field is String}){"AI 分类字段应为文字数组"}}
            row.value("custom_fields")?.let{custom->
                require(custom is JSONArray){"AI 自定义字段应为数组"}
                for(rawField in custom.values()){
                    val field=objectRow(rawField);keys(field,"key","label","type")
                    for(key in listOf("key","label","type"))if(field.has(key))text(field,key)
                    val key=field.value("key");require(key==null||!sensitive(key.toString())){"AI 自定义字段不能包含凭据、权限或图片"}
                }
            }
        }
        for(raw in out.getJSONArray("items").values()){
            val row=objectRow(raw);keys(row,"key","name","quantity","location","category","state","brand","unit","min_quantity","reminder_days","reminder_time","due_date","purchased_date","shelf_life_days","price","season","tags","custom_values","note")
            text(row,"name",true);val quantity=row.value("quantity")
            require(quantity is Number&&quantity.toDouble().isFinite()&&quantity.toDouble()>=0){"AI 物品需要有效的实际数量"}
            for(key in listOf("key","location","category","state","brand","unit","reminder_time","due_date","purchased_date","season","note"))if(row.has(key))text(row,key)
            for(key in listOf("min_quantity","reminder_days","shelf_life_days","price"))if(row.has(key))number(row,key)
            row.value("tags")?.let{require(it is JSONArray&&it.values().all{tag->tag is String}){"AI 标签应为文字数组"}}
            row.value("custom_values")?.let{custom->
                require(custom is JSONObject){"AI 自定义字段应为对象"}
                val customKeys=custom.keys().asSequence().toList()
                require(customKeys.isEmpty()||customKeys!=(0 until customKeys.size).map{it.toString()}){"AI 自定义字段应为对象"}
                for(key in customKeys){
                    val child=custom.value(key)
                    require(!sensitive(key)&&(child==null||child is String||child is Number&&child.toDouble().isFinite())){"AI 自定义字段不能包含嵌套数据、凭据、权限或图片"}
                }
            }
        }
        for(raw in out.getJSONArray("reminders").values()){
            val row=objectRow(raw);keys(row,"name","due_date","reminder_days","reminder_time","period_unit","period_interval","note")
            text(row,"name",true);if(row.has("due_date"))text(row,"due_date")
            for(key in listOf("reminder_time","period_unit","note"))if(row.has(key))text(row,key)
            for(key in listOf("reminder_days","period_interval"))if(row.has(key))number(row,key)
        }
        for(raw in out.getJSONArray("lists").values()){
            val row=objectRow(raw);keys(row,"name","kind","scene","note","entries");text(row,"name",true)
            for(key in listOf("kind","scene","note"))if(row.has(key))text(row,key)
            val entries=if(row.has("entries"))row.opt("entries")else JSONArray();require(entries is JSONArray){"AI 清单项目应为数组"}
            total+=entries.length();row.put("entries",entries)
            for(rawEntry in entries.values()){
                val entry=objectRow(rawEntry);keys(entry,"title","quantity","checked","slot","item_key");text(entry,"title",true)
                for(key in listOf("slot","item_key"))if(entry.has(key))text(entry,key)
                if(entry.has("quantity"))number(entry,"quantity")
                entry.value("checked")?.let{require(it is Boolean||it is String||it is Number&&it.toDouble().isFinite()){"AI 清单勾选状态格式不正确"}}
            }
        }
        require(total in 1L..20000L){"AI 整理文档需要有效记录，一次最多20,000条"}
        require(HouseholdImport.aiCanonical(out).toByteArray(Charsets.UTF_8).size<=5*1024*1024){"AI 整理文档不能超过5 MiB"}
        return out
    }
}
