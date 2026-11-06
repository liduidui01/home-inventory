package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import java.math.BigDecimal
import java.net.URI
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction

internal class AiFault(val code:String):RuntimeException(code)
internal data class AiEndpoint(val id:String,val baseUrl:String,val model:String,val protocol:String,val key:String,val compatibilityMode:Boolean)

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
    fun baseUrl(value:Any?):String {
        val raw=text(value,2048)
        if(raw.any{it.isWhitespace()||it=='\\'})throw AiFault("invalid_configuration")
        try {
            val uri=URI(raw)
            if(!uri.scheme.equals("https",true)||uri.host.isNullOrEmpty()||uri.rawUserInfo!=null||uri.rawQuery!=null||uri.rawFragment!=null||uri.port !in -1..65535)throw AiFault("invalid_configuration")
            // URI.normalize matches the URL parser's dot-segment treatment.
            val path=uri.normalize().rawPath.orEmpty().trimEnd('/')
            if(Regex("/(responses|chat/completions|models)$",RegexOption.IGNORE_CASE).containsMatchIn(path))throw AiFault("invalid_configuration")
            val host=uri.host.lowercase();val authority=if(uri.port==-1||uri.port==443)host else "$host:${uri.port}"
            return "https://$authority$path"
        }catch(e:AiFault){throw e}catch(e:Exception){throw AiFault("invalid_configuration")}
    }
    fun secret(value:Any?):String=text(value,8192,false,false).trim().also{if(it.isEmpty()||it.any(Char::isWhitespace))throw AiFault("invalid_configuration")}
    fun profile(value:JSONObject):JSONObject {
        val provider=text(value.opt("provider"),30);val protocol=text(value.opt("protocol"),30)
        if(provider !in setOf("openai","deepseek","custom")||protocol !in setOf("responses","chat_completions"))throw AiFault("invalid_configuration")
        val model=text(value.opt("model"),200,true,false)
        if(model!=model.trim())throw AiFault("invalid_configuration")
        return json("id" to id(value.opt("id")),"name" to text(value.opt("name"),80),"provider" to provider,"protocol" to protocol,
            "base_url" to baseUrl(value.opt("base_url")),"model" to model,"compatibility_mode" to bool(value.opt("compatibility_mode")))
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
