package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import java.math.BigDecimal
import java.math.RoundingMode
import java.text.Normalizer
import java.time.LocalDate
import java.time.temporal.ChronoUnit
import java.util.Locale

internal class AiQueryInputException(message:String):IllegalArgumentException(message)

/** Typed, local read-only tools. The caller's generation and SQLite snapshot bind every result. */
internal class HouseholdAiQuery(private val store:HouseholdStore,private val clock:()->LocalDate={LocalDate.now()}) {
    private val fields=listOf("id","name","category","location","state","brand","quantity","unit","min_quantity","due_date","purchased_date","reminder_days","reminder_time")
    private val queryFields=setOf("text","ids","categories","semantic_group","location","scope","status","purchased_from","purchased_to","due_from","due_to","quantity_min","quantity_max")
    private fun obj(vararg p:Pair<String,Any?>)=HouseholdStore.json(*p)
    private fun keys(value:JSONObject,allowed:Set<String>){require(value.keys().asSequence().all{it in allowed}){"查询包含不支持的字段"}}
    private fun validString(value:Any?,limit:Int):String {
        require(value is String&&value.codePointCount(0,value.length)<=limit&&!Regex("[\\u0000-\\u0008\\u000b\\u000c\\u000e-\\u001f\\u007f-\\u009f]").containsMatchIn(value)){"查询文字格式或长度不正确"}
        var index=0
        while(index<value.length){val c=value[index++];if(Character.isHighSurrogate(c)){require(index<value.length&&Character.isLowSurrogate(value[index])){"查询文字不正确"};index++}else require(!Character.isLowSurrogate(c)){"查询文字不正确"}}
        return value
    }
    private fun normalized(value:String)=Normalizer.normalize(value,Normalizer.Form.NFKC).lowercase(Locale.ROOT).replace(Regex("[\\s\\p{Z}]+")," ").trim()
    private fun path(value:String):String {
        val parts=normalized(value).split('/').map{it.trim()}
        require(parts.all{it.isNotEmpty()}){"查询位置需要有效路径"}
        return parts.joinToString(" / ")
    }
    private fun integer(value:Any?,min:Long,max:Long):Long {
        require((value is Int||value is Long)&&value.toString().toLong() in min..max){"查询整数不正确"}
        return (value as Number).toLong()
    }
    private fun date(value:Any?):String {
        require(value is String&&Regex("^[0-9]{4}-[0-9]{2}-[0-9]{2}$").matches(value)){"查询日期应为有效YYYY-MM-DD"}
        val parsed=try{LocalDate.parse(value)}catch(_:Exception){throw IllegalArgumentException("查询日期应为有效YYYY-MM-DD")}
        require(parsed.year in 1..9999){"查询日期应为有效YYYY-MM-DD"}
        return value
    }
    private fun validated(raw:Any?):JSONObject {
        require(raw is JSONObject){"query应为对象"};keys(raw,queryFields)
        val result=JSONObject()
        for(key in raw.keys()){
            val value=raw.value(key)
            result.put(key,when(key){
                "text"->normalized(validString(value,500))
                "location"->path(validString(value,1000))
                "ids"->{require(value is JSONArray&&value.length()<=200){"查询编号列表不正确"};JSONArray(value.values().map{integer(it,1,9007199254740991)}.distinct())}
                "categories"->{require(value is JSONArray&&value.length()<=100){"查询分类列表不正确"};JSONArray(value.values().map{normalized(validString(it,200)).also{v->require(v.isNotEmpty()){"查询分类不能为空"}}}.distinct())}
                "semantic_group"->{require(value=="food"||value=="electronics"){"查询物品组不正确"};value}
                "scope"->{require(value in setOf("active","archived","all")){"查询范围不正确"};value}
                "status"->{require(value in setOf("all","expired","expiring","low_stock")){"查询状态不正确"};value}
                "purchased_from","purchased_to","due_from","due_to"->date(value)
                else->{require(value is Number&&value.toDouble().isFinite()&&value.toDouble()>=0){"查询数量不正确"};value}
            })
        }
        for(prefix in listOf("purchased","due"))if(result.has("${prefix}_from")&&result.has("${prefix}_to"))require(result.getString("${prefix}_from")<=result.getString("${prefix}_to")){"查询日期范围倒置"}
        if(result.has("quantity_min")&&result.has("quantity_max"))require(result.getDouble("quantity_min")<=result.getDouble("quantity_max")){"查询数量范围倒置"}
        return result
    }
    private fun row(source:JSONObject):JSONObject=JSONObject().apply {
        fields.forEach{put(it,source.get(it))}
        put("tags",JSONArray(source.getString("tags_json")))
        put("archived_at",source.get("archived_at"));put("photo_hash",source.get("photo_hash"))
    }
    private fun summary(source:JSONObject):JSONObject=JSONObject().apply{(fields+"tags").forEach{put(it,source.get(it))}}
    private fun matches(item:JSONObject,q:JSONObject,today:LocalDate,rules:JSONObject):Boolean {
        val archived=item.value("archived_at")!=null
        when(q.optString("scope","active")){"active"->if(archived)return false;"archived"->if(!archived)return false}
        if(q.has("ids")&&q.getJSONArray("ids").values().none{(it as Number).toLong()==item.getLong("id")})return false
        val category=normalized(item.getString("category"))
        if(q.has("categories")&&q.getJSONArray("categories").values().none{it==category})return false
        if(q.has("location")){
            val location=try{path(item.getString("location"))}catch(_:IllegalArgumentException){return false}
            val wanted=q.getString("location");if(location!=wanted&&!location.startsWith("$wanted / "))return false
        }
        val search=normalized((listOf("name","category","location","brand","state").map{item.getString(it)}+item.getJSONArray("tags").values().map{it.toString()}).joinToString(" "))
        if(q.has("text")&&q.getString("text").split(' ').filter{it.isNotEmpty()}.any{!search.contains(it)})return false
        if(q.has("semantic_group")&&!semantic(item,q.getString("semantic_group"),rules))return false
        val due=item.value("due_date")?.toString()
        when(q.optString("status","all")){
            "expired"->if(due==null||due>=today.toString())return false
            "expiring"->if(due==null||ChronoUnit.DAYS.between(today,LocalDate.parse(due)) !in 0..item.getLong("reminder_days"))return false
            "low_stock"->if(item.value("min_quantity")==null||item.getDouble("quantity")>item.getDouble("min_quantity"))return false
        }
        for((prefix,field) in listOf("purchased" to "purchased_date","due" to "due_date")){
            val value=item.value(field)?.toString()
            if(q.has("${prefix}_from")&&(value==null||value<q.getString("${prefix}_from")))return false
            if(q.has("${prefix}_to")&&(value==null||value>q.getString("${prefix}_to")))return false
        }
        if(q.has("quantity_min")&&item.getDouble("quantity")<q.getDouble("quantity_min"))return false
        if(q.has("quantity_max")&&item.getDouble("quantity")>q.getDouble("quantity_max"))return false
        return true
    }
    private fun semantic(item:JSONObject,group:String,rules:JSONObject):Boolean {
        val category=normalized(item.getString("category"))
        fun contains(text:String,key:String)=rules.getJSONArray(key).values().any{text.contains(normalized(it.toString()))}
        if(contains(category,"electronics_categories"))return group=="electronics"
        if(contains(category,"food_categories"))return group=="food"
        if(contains(category,"excluded_categories"))return false
        val names=normalized((listOf(item.getString("name"))+item.getJSONArray("tags").values().map{it.toString()}).joinToString(" "))
        fun nameContains(key:String)=rules.getJSONArray(key).values().any{Regex(Regex.escape(normalized(it.toString()))+"(?:$|[\\s\\p{Z}\\p{P}\\p{S}a-z0-9])").containsMatchIn(names)}
        if(nameContains("electronics_names"))return group=="electronics"
        return nameContains("food_names")&&group=="food"
    }
    fun query(body:JSONObject):JSONObject=try{synchronized(store){store.transaction {
        keys(body,setOf("version","generation","query","page","page_size","revision"))
        require(integer(body.value("version"),1,1)==1L){"查询版本不正确"}
        val gen=body.value("generation")
        require(gen is String&&Regex("^[a-f0-9]{32}$").matches(gen)){"AI 数据代次不正确"}
        store.aiMemberId()
        if(store.local("ai:generation")!=gen)throw AiActionException("AI_STALE_GENERATION","家庭数据已被替换，请重新查询")
        val q=validated(body.value("query"));val page=if(body.has("page"))integer(body.value("page"),1,1000000).toInt()else 1
        val pageSize=if(body.has("page_size"))integer(body.value("page_size"),1,60).toInt()else 60
        val expected=if(body.has("revision"))body.value("revision").also{require(it is String&&Regex("^[a-f0-9]{64}$").matches(it)){"查询数据版本不正确"}}else null
        val revision=store.revision();if(expected!=null&&expected!=revision)throw AiActionException("AI_QUERY_CHANGED","家庭物品已变化，请重新查询")
        val now=clock();val rules=store.aiQueryRules()
        val rows=store.query("SELECT i.${fields.joinToString(",i.")},i.tags_json,i.archived_at,p.hash AS photo_hash FROM items i LEFT JOIN item_photos p ON p.item_id=i.id").objects().map(::row).filter{matches(it,q,now,rules)}.sortedWith(compareByDescending<JSONObject>{it.value("purchased_date")?.toString()?:""}.thenByDescending{it.getLong("id")})
        val totals=linkedMapOf<String,BigDecimal>()
        rows.forEach{val unit=it.getString("unit");totals[unit]=(totals[unit]?:BigDecimal.ZERO).add(BigDecimal.valueOf(it.getDouble("quantity")))}
        val units=JSONObject();totals.toSortedMap().forEach{(unit,quantity)->val number=quantity.setScale(12,RoundingMode.HALF_UP).toDouble();require(number.isFinite()){"查询数量汇总超出范围"};units.put(unit,number)}
        val brief=JSONArray(rows.take(50).map(::summary));val quantity=JSONObject(units.toString())
        val provider=obj("local_date" to now.toString(),"matched_count" to rows.size,"quantity_by_unit" to quantity,"shown_count" to brief.length(),"truncated" to (rows.size>brief.length()),"items" to brief)
        obj("version" to 1,"generation" to gen,"revision" to revision,"local_date" to now.toString(),"matched_count" to rows.size,"page" to page,"page_size" to pageSize,"items" to JSONArray(rows.drop((page-1)*pageSize).take(pageSize)),"quantity_by_unit" to units,"provider_context" to provider)
    }}}catch(e:AiActionException){throw e}catch(e:IllegalArgumentException){throw AiQueryInputException(e.message?:"查询输入不正确")}
}
