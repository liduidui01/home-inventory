package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import java.math.BigDecimal
import java.net.URI
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.text.SimpleDateFormat
import java.util.Locale
import java.util.TimeZone

internal class AiFault(val code:String,val timing:JSONObject?=null):RuntimeException(code)
internal data class AiEndpoint(val id:String,val baseUrl:String,val model:String,val protocol:String,val key:String,val compatibilityMode:Boolean,
    val provider:String="custom",val capabilityProvider:String?=null,val reasoning:JSONObject=AiData.json("mode" to "default"),val configurationSnapshot:String?=null,
    val authType:String="bearer",val modelCatalogMode:String="standard")

/** Exact, reviewed model IDs only. Unknown models retain their provider defaults. */
internal object AiReasoning {
    private val openaiOff=setOf("gpt-6-luna","gpt-6-sol","gpt-6.1-terra","gpt-5.5")
    private val openaiModels=openaiOff+setOf("gpt-6.1-sol","gpt-6-astra")
    private val qwenModels=setOf("qwen-flash","qwen3.8-flash")
    private val deepseekModels=setOf("deepseek-flash","deepseek-v4-pro")
    fun validate(provider:String,capability:String?,protocol:String,model:String,value:Any?):JSONObject {
        if(capability!=null&&(provider!="custom"||capability !in setOf("openai","qwen","deepseek")))throw AiFault("invalid_configuration")
        val raw=AiData.obj(value)
        AiData.keys(raw,"mode","effort")
        val mode=AiData.text(raw.opt("mode"),20,false,false)
        if(mode !in setOf("default","off","on","effort")||(mode!="effort"&&raw.has("effort")))throw AiFault("invalid_configuration")
        if(mode=="default")return AiData.json("mode" to mode)
        val vendor=if(provider=="custom")capability else provider
        when(vendor){
            "openai"->{
                if(model !in openaiModels||protocol !in setOf("responses","chat_completions")||mode=="on"||(mode=="off"&&model !in openaiOff))throw AiFault("invalid_configuration")
                if(mode=="effort"){
                    val effort=AiData.text(raw.opt("effort"),20,false,false)
                    if(effort !in setOf("low","medium","high","xhigh","max")||(model=="gpt-5.5"&&effort=="max"))throw AiFault("invalid_configuration")
                    return AiData.json("mode" to mode,"effort" to effort)
                }
            }
            "qwen"->if(protocol!="chat_completions"||model !in qwenModels||mode !in setOf("off","on"))throw AiFault("invalid_configuration")
            "deepseek"->{
                if(protocol!="chat_completions"||model !in deepseekModels)throw AiFault("invalid_configuration")
                if(mode=="effort"){
                    val effort=AiData.text(raw.opt("effort"),20,false,false)
                    if(effort !in setOf("low","high","max"))throw AiFault("invalid_configuration")
                    return AiData.json("mode" to mode,"effort" to effort)
                }
            }
            else->throw AiFault("invalid_configuration")
        }
        return AiData.json("mode" to mode)
    }
    fun parameters(endpoint:AiEndpoint):JSONObject {
        val value=validate(endpoint.provider,endpoint.capabilityProvider,endpoint.protocol,endpoint.model,endpoint.reasoning)
        val mode=value.getString("mode");val output=JSONObject()
        if(mode=="default")return output
        when(if(endpoint.provider=="custom")endpoint.capabilityProvider else endpoint.provider){
            "openai"->{
                val effort=if(mode=="off")"none" else value.getString("effort")
                if(endpoint.protocol=="responses")output.put("reasoning",AiData.json("effort" to effort))else output.put("reasoning_effort",effort)
            }
            "qwen"->output.put("enable_thinking",mode=="on")
            "deepseek"->{output.put("thinking",AiData.json("type" to if(mode=="off")"disabled" else "enabled"));if(mode=="effort")output.put("reasoning_effort",value.getString("effort"))}
        }
        return output
    }
    fun promptJsonOnly(endpoint:AiEndpoint):Boolean {
        val vendor=if(endpoint.provider=="custom")endpoint.capabilityProvider else endpoint.provider
        val mode=endpoint.reasoning.optString("mode","default")
        return vendor=="qwen"&&endpoint.protocol=="chat_completions"&&endpoint.model in qwenModels&&
            (mode=="on"||(endpoint.model=="qwen3.8-flash"&&mode=="default"))
    }
}

internal object AiData {
    const val LIMIT=8*1024*1024
    fun json(vararg pairs:Pair<String,Any?>)=JSONObject().apply { pairs.forEach { put(it.first,it.second?:JSONObject.NULL) } }
    fun obj(value:Any?)=value as? JSONObject?:throw AiFault("invalid_configuration")
    fun array(value:Any?)=value as? JSONArray?:throw AiFault("invalid_configuration")
    fun value(value:JSONObject,key:String):Any?=value.opt(key).let{if(it===JSONObject.NULL)null else it}
    fun keys(value:JSONObject,vararg allowed:String){val set=allowed.toSet();value.keys().forEach{if(it !in set)throw AiFault("invalid_configuration")}}
    fun text(value:Any?,max:Int,empty:Boolean=false,trim:Boolean=true):String {
        if(value !is String||value.length>max||value.any{it.isISOControl()})throw AiFault("invalid_configuration")
        return (if(trim)value.trim() else value).also{if(!empty&&it.isEmpty())throw AiFault("invalid_configuration")}
    }
    fun id(value:Any?):String=text(value,80).also{if(!Regex("^[a-zA-Z0-9_-]+$").matches(it))throw AiFault("invalid_configuration")}
    fun bool(value:Any?)=value as? Boolean?:throw AiFault("invalid_configuration")
    fun version(value:JSONObject){if(value.opt("version") !is Int||value.opt("version")!=1)throw AiFault("invalid_configuration")}
    fun configVersion(value:JSONObject,maximum:Int=3):Int {
        val version=value.opt("version");if(version !is Int||version !in 1..maximum)throw AiFault("invalid_configuration");return version
    }
    fun catalog(raw:Any?):JSONArray {
        if(raw==null||raw===JSONObject.NULL)return JSONArray()
        val values=array(raw);if(values.length()>10000)throw AiFault("invalid_configuration")
        val ids=mutableSetOf<String>();val output=JSONArray()
        for(index in 0 until values.length()){
            val model=obj(values.opt(index));keys(model,"id","name")
            val id=text(model.opt("id"),200,false,false);if(id!=id.trim())throw AiFault("invalid_configuration")
            val name=text(model.opt("name"),200,false,false);if(name!=name.trim())throw AiFault("invalid_configuration")
            if(ids.add(id))output.put(json("id" to id,"name" to name))
        }
        return output
    }
    /** Provider metadata never crosses the bridge; only exact IDs and display names do. */
    fun modelResponse(response:JSONObject):JSONObject {
        try {
            val codex=!response.has("data")&&response.has("models")
            val raw=(if(codex)response.opt("models")else response.opt("data")) as? JSONArray?:throw AiFault("invalid_response")
            if(raw.length()>10000)throw AiFault("invalid_response")
            val ids=mutableSetOf<String>();val output=JSONArray()
            for(index in 0 until raw.length()){
                val item=obj(raw.opt(index))
                val id=text(if(codex)value(item,"slug")?:item.opt("id")else item.opt("id"),200,false,false)
                if(id!=id.trim())throw AiFault("invalid_response")
                val candidate=if(codex)value(item,"display_name")else value(item,"name")?:value(item,"display_name")
                val name=if(candidate is String&&candidate.trim().isNotEmpty()&&candidate.length<=200&&candidate.none{it.isISOControl()})candidate.trim()else id
                if(ids.add(id))output.put(json("id" to id,"name" to name))
            }
            return json("data" to output)
        }catch(_:Exception){throw AiFault("invalid_response")}
    }
    fun relay(protocol:String,auth:String,catalogMode:String){
        if(auth !in setOf("bearer","x_api_key")||(auth=="x_api_key"&&protocol!="anthropic_messages")||catalogMode !in setOf("standard","codex"))throw AiFault("invalid_configuration")
    }
    fun timestamp(raw:Any?):Any {
        if(raw==null||raw===JSONObject.NULL)return JSONObject.NULL
        val value=text(raw,24,false,false)
        if(!Regex("^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:\\.\\d{3})?Z$").matches(value))throw AiFault("invalid_configuration")
        val pattern=if(value.contains('.'))"yyyy-MM-dd'T'HH:mm:ss.SSS'Z'" else "yyyy-MM-dd'T'HH:mm:ss'Z'"
        val format=SimpleDateFormat(pattern,Locale.ROOT).apply{timeZone=TimeZone.getTimeZone("UTC");isLenient=false}
        try{
            val date=format.parse(value)?:throw AiFault("invalid_configuration");if(format.format(date)!=value)throw AiFault("invalid_configuration")
            return SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'",Locale.ROOT).apply{timeZone=TimeZone.getTimeZone("UTC")}.format(date)
        }
        catch(_:Exception){throw AiFault("invalid_configuration")}
    }
    fun nowTimestamp():String=SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'",Locale.ROOT).apply{timeZone=TimeZone.getTimeZone("UTC")}.format(java.util.Date())
    fun baseUrl(value:Any?):String {
        val raw=text(value,2048)
        if(raw.any{it.isWhitespace()||it=='\\'})throw AiFault("invalid_configuration")
        try {
            val uri=URI(raw)
            if(!uri.scheme.equals("https",true)||uri.host.isNullOrEmpty()||uri.rawUserInfo!=null||uri.rawQuery!=null||uri.rawFragment!=null||uri.port !in -1..65535)throw AiFault("invalid_configuration")
            // URI.normalize matches the URL parser's dot-segment treatment.
            val path=uri.normalize().rawPath.orEmpty().trimEnd('/')
            if(Regex("/(responses|chat/completions|messages|models)$",RegexOption.IGNORE_CASE).containsMatchIn(path))throw AiFault("invalid_configuration")
            val host=uri.host.lowercase();val authority=if(uri.port==-1||uri.port==443)host else "$host:${uri.port}"
            return "https://$authority$path"
        }catch(e:AiFault){throw e}catch(e:Exception){throw AiFault("invalid_configuration")}
    }
    fun secret(value:Any?):String=text(value,8192,false,false).trim().also{if(it.isEmpty()||it.any(Char::isWhitespace))throw AiFault("invalid_configuration")}
    fun profile(value:JSONObject,version:Int=2):JSONObject {
        val provider=text(value.opt("provider"),30);val protocol=text(value.opt("protocol"),30)
        if(provider !in setOf("openai","deepseek","qwen","custom")||protocol !in (if(version==3)setOf("responses","chat_completions","anthropic_messages")else setOf("responses","chat_completions"))||(provider=="qwen"&&protocol!="chat_completions"))throw AiFault("invalid_configuration")
        val model=text(value.opt("model"),200,true,false)
        if(model!=model.trim())throw AiFault("invalid_configuration")
        val base = baseUrl(value.opt("base_url"))
        val authType=value.optString("auth_type","bearer")
        val capability=value(value,"capability_provider")?.let{text(it,30,false,false)}
            ?: if(provider=="custom"&&(isHxGpt(provider,protocol,authType,base)||isCodexRelay(provider,protocol,authType,base))) "openai" else null
        val reasoning=AiReasoning.validate(provider,capability,protocol,model,if(value.has("reasoning"))value.opt("reasoning")else json("mode" to "default"))
        val result=json("id" to id(value.opt("id")),"name" to text(value.opt("name"),80),"provider" to provider,"protocol" to protocol,
            "base_url" to base,"model" to model,"compatibility_mode" to bool(value.opt("compatibility_mode")),
            "capability_provider" to capability,"reasoning" to reasoning,"model_catalog" to catalog(value(value,"model_catalog")),"models_fetched_at" to timestamp(value(value,"models_fetched_at")))
        if(version==3){
            val auth=text(value.opt("auth_type"),30,false,false);val catalogMode=text(value.opt("model_catalog_mode"),30,false,false)
            relay(protocol,auth,catalogMode);result.put("auth_type",auth);result.put("model_catalog_mode",catalogMode)
        }
        return result
    }
    fun isCodexRelay(provider:String,protocol:String,authType:String,baseUrl:String):Boolean =
        (provider=="custom"||provider=="openai")&&protocol=="responses"&&authType=="bearer"&&
            (baseUrl=="https://ai.maok.shop/v1"||baseUrl=="https://gptch.cloud/v1")
    private fun isHxGpt(provider:String,protocol:String,authType:String,baseUrl:String):Boolean =
        (provider=="custom"||provider=="openai")&&(protocol=="responses"||protocol=="chat_completions")&&
            authType=="bearer"&&baseUrl=="https://ai.maok.shop/v1"
    fun canKeepKey(prior:JSONObject,profile:JSONObject):Boolean{
        val base=profile.getString("base_url")
        val auth=profile.optString("auth_type","bearer")
        if(prior.getString("base_url")!=base||prior.optString("auth_type","bearer")!=auth)return false
        val protocol=profile.getString("protocol")
        val former=prior.getString("protocol")
        return former==protocol||isHxGpt(prior.getString("provider"),former,auth,base)&&isHxGpt(profile.getString("provider"),protocol,auth,base)
    }
    fun utf8(bytes:ByteArray):String=Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(bytes)).toString()
    fun decode(text:String,code:String="invalid_configuration"):JSONObject {
        try {
            if(text.toByteArray(Charsets.UTF_8).size>LIMIT)throw AiFault(code)
            return Parser(text).read()
        }catch(e:Exception){throw AiFault(code)}
    }
    // Android's JsonReader still accepts bare control characters inside strings
    // with lenient=false. Use the same strict grammar on every Android version.
    private class Parser(private val source:String) {
        private var offset=0
        fun read():JSONObject {
            val result=value(0) as? JSONObject?:throw AiFault("invalid_configuration")
            white();if(offset!=source.length)throw AiFault("invalid_configuration");return result
        }
        private fun white(){while(offset<source.length&&source[offset] in " \t\r\n")offset++}
        private fun take(expected:Char):Boolean=if(offset<source.length&&source[offset]==expected){offset++;true}else false
        private fun need(expected:Char){if(!take(expected))throw AiFault("invalid_configuration")}
        private fun value(depth:Int):Any {
            if(depth>=512)throw AiFault("invalid_configuration")
            white();if(offset>=source.length)throw AiFault("invalid_configuration")
            return when(source[offset]) {
                '{' -> JSONObject().apply {
                    offset++;white();if(take('}'))return@apply
                    while(true){
                        white();val key=string();if(has(key))throw AiFault("invalid_configuration")
                        white();need(':');put(key,value(depth+1));white()
                        if(take('}'))break
                        need(',')
                    }
                }
                '[' -> JSONArray().apply {
                    offset++;white();if(take(']'))return@apply
                    while(true){put(value(depth+1));white();if(take(']'))break;need(',')}
                }
                '"' -> string()
                't' -> {literal("true");true}
                'f' -> {literal("false");false}
                'n' -> {literal("null");JSONObject.NULL}
                '-',in '0'..'9' -> number()
                else -> throw AiFault("invalid_configuration")
            }
        }
        private fun literal(expected:String){expected.forEach{need(it)}}
        private fun digits(){val start=offset;while(offset<source.length&&source[offset] in '0'..'9')offset++;if(start==offset)throw AiFault("invalid_configuration")}
        private fun number():Number {
            val start=offset;take('-');if(!take('0'))digits()
            if(take('.'))digits()
            if(take('e')||take('E')){if(!take('+'))take('-');digits()}
            val raw=source.substring(start,offset)
            if(!raw.contains('.')&&!raw.contains('e',true)){
                raw.toIntOrNull()?.let{return it};raw.toLongOrNull()?.let{return it}
            }
            val approximate=raw.toDoubleOrNull()?:throw AiFault("invalid_configuration")
            if(!approximate.isFinite())throw AiFault("invalid_configuration")
            return BigDecimal(raw)
        }
        private fun string():String {
            need('"');val result=StringBuilder()
            while(offset<source.length){
                val c=source[offset++];if(c=='"')return result.toString()
                if(c<' ')throw AiFault("invalid_configuration")
                if(c!='\\'){result.append(c);continue}
                if(offset>=source.length)throw AiFault("invalid_configuration")
                when(val escape=source[offset++]){
                    'u' -> {var code=0;repeat(4){if(offset>=source.length)throw AiFault("invalid_configuration");val digit=source[offset++].digitToIntOrNull(16)?:throw AiFault("invalid_configuration");code=code*16+digit};result.append(code.toChar())}
                    '"','\\','/' -> result.append(escape)
                    'b' -> result.append('\b')
                    'f' -> result.append('\u000c')
                    'n' -> result.append('\n')
                    'r' -> result.append('\r')
                    't' -> result.append('\t')
                    else -> throw AiFault("invalid_configuration")
                }
            }
            throw AiFault("invalid_configuration")
        }
    }
}
