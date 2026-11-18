package app.homeinventory

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.nio.file.Files
import java.nio.file.NoSuchFileException
import java.nio.file.StandardCopyOption
import java.nio.file.attribute.BasicFileAttributes
import java.security.KeyStore
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal interface AiCipher {
    fun protect(plain:ByteArray,purpose:String):ByteArray
    fun unprotect(encrypted:ByteArray,purpose:String):ByteArray
}

/** Only this independent AndroidKeyStore alias can decrypt this device's AI data. */
internal class AiKeystoreCipher(private val alias:String="app.homeinventory.ai-local.v1"):AiCipher {
    companion object { private val gate=Any() }
    private fun key(create:Boolean):SecretKey=synchronized(gate){
        val store=KeyStore.getInstance("AndroidKeyStore").apply{load(null)}
        (store.getKey(alias,null) as? SecretKey)?.let{return@synchronized it}
        if(!create)throw IOException("missing key")
        KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore").run{
            init(KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT).setKeySize(256)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true).build());generateKey()
        }
    }
    override fun protect(plain:ByteArray,purpose:String):ByteArray {
        val cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.ENCRYPT_MODE,key(true));cipher.updateAAD(purpose.toByteArray(Charsets.UTF_8))
        return byteArrayOf(1)+cipher.iv+cipher.doFinal(plain)
    }
    override fun unprotect(encrypted:ByteArray,purpose:String):ByteArray {
        if(encrypted.size<29||encrypted[0]!=1.toByte())throw IOException("bad envelope")
        val cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.DECRYPT_MODE,key(false),GCMParameterSpec(128,encrypted.copyOfRange(1,13)))
        cipher.updateAAD(purpose.toByteArray(Charsets.UTF_8));return cipher.doFinal(encrypted.copyOfRange(13,encrypted.size))
    }
}

internal interface AiFiles {
    fun write(path:File,bytes:ByteArray)
    fun create(path:File,bytes:ByteArray)
    fun delete(path:File)
}

internal class AiAtomicFiles:AiFiles {
    private fun directory(path:File){val parent=path.parentFile?:throw IOException();if(!parent.isDirectory&&!parent.mkdirs())throw IOException()}
    override fun write(path:File,bytes:ByteArray) {
        directory(path)
        val temporary=File(path.parentFile,path.name+".new-"+UUID.randomUUID().toString())
        try {
            create(temporary,bytes)
            // Same-directory rename is the commit point. It never exposes a half file.
            Files.move(temporary.toPath(),path.toPath(),StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING)
        }finally{try{temporary.delete()}catch(_:Exception){}}
    }
    override fun create(path:File,bytes:ByteArray) {
        directory(path)
        if(!path.createNewFile())throw IOException()
        try{FileOutputStream(path).use{it.write(bytes);it.flush();it.fd.sync()}}catch(e:Exception){path.delete();throw e}
    }
    override fun delete(path:File){if(path.exists()&&!path.delete())throw IOException()}
}

/** Config, immutable credentials and history live outside household DB and backups. */
internal class AiStore internal constructor(private val directory:File,private val cipher:AiCipher=AiKeystoreCipher(),private val files:AiFiles=AiAtomicFiles(),private val openInitialKeys:()->InputStream?={null}) {
    constructor(context:Context):this(File(context.noBackupFilesDir,"ai"),openInitialKeys={
        val resource=context.resources.getIdentifier("home_inventory_private_ai_defaults","raw",context.packageName)
        if(resource==0)null else context.resources.openRawResource(resource)
    })
    companion object { private const val HISTORY_LIMIT=5*1024*1024;private val gate=Any() }
    private val configFile=File(directory,"ai-config.json")
    private val historyFile=File(directory,"history.bin")
    fun readConfig():JSONObject=synchronized(gate){
        val config=readStoredConfig()
        val marker=File(directory,"ai-defaults-v1.applied")
        try {
            if(exists(marker))return@synchronized publicConfig(config)
            val keys=openInitialKeys()?.use { input ->
                val bytes=input.readBytes()
                try{if(bytes.size>20000)throw IOException();AiData.decode(AiData.utf8(bytes),"storage_error")}finally{bytes.fill(0)}
            }?:return@synchronized publicConfig(config)
            AiData.keys(keys,"hx_api_key","cherry_api_key")
            val profiles=objects(config.getJSONArray("profiles")).map { profile ->
                profile.remove("secret_ref")
                profile.put("auth_type",profile.optString("auth_type","bearer"))
                profile.put("model_catalog_mode",profile.optString("model_catalog_mode","standard"))
                profile.put("key_action","keep")
            }.toMutableList()
            val cherry=addInitialProfile(profiles,"builtin_cherry","Cherry","https://gptch.cloud/v1","deepseek-v4.1-flash",null,AiData.secret(keys.opt("cherry_api_key")))
            addInitialProfile(profiles,"builtin_hx","HX","https://ai.maok.shop/v1","gpt-6.1-sol","openai",AiData.secret(keys.opt("hx_api_key")))
            val result=saveConfig(AiData.json("version" to 3,"active_profile_id" to (AiData.value(config,"active_profile_id")?:cherry),
                "profiles" to JSONArray(profiles)))
            files.write(marker,byteArrayOf(1))
            result
        }catch(_:Exception){throw AiFault("storage_error")}
    }
    private fun addInitialProfile(profiles:MutableList<JSONObject>,id:String,name:String,url:String,model:String,vendor:String?,key:String):String? {
        val match=profiles.firstOrNull { profile -> profile.getString("id")==id ||
            (profile.getString("base_url")==url&&profile.getString("protocol")=="chat_completions"&&profile.optString("auth_type","bearer")=="bearer") }
        if(match!=null)return match.getString("id")
        if(profiles.size==50)return null
        val reasoning=if(vendor=="openai")AiData.json("mode" to "effort","effort" to "low")else AiData.json("mode" to "default")
        profiles.add(AiData.json("id" to id,"name" to name,"provider" to "custom","base_url" to url,"protocol" to "chat_completions",
            "model" to model,"compatibility_mode" to false,"capability_provider" to vendor,"reasoning" to reasoning,
            "auth_type" to "bearer","model_catalog_mode" to "standard","key_action" to "replace","api_key" to key))
        return id
    }
    fun saveConfig(body:JSONObject):JSONObject=synchronized(gate){
        val old=readStoredConfig();val previous=objects(old.getJSONArray("profiles")).associateBy{it.getString("id")}
        AiData.keys(body,"version","active_profile_id","profiles");val version=AiData.configVersion(body)
        if(old.getInt("version")==3&&version<3)throw AiFault("invalid_configuration")
        val input=AiData.array(body.opt("profiles"));if(input.length()>50)throw AiFault("invalid_configuration")
        val profiles=JSONArray();val replacements=linkedMapOf<String,String>();val ids=mutableSetOf<String>()
        objects(input).forEach { raw ->
            if(version==1)AiData.keys(raw,"id","name","provider","protocol","base_url","model","compatibility_mode","key_action","api_key")
            else AiData.keys(raw,*arrayOf("id","name","provider","protocol","base_url","model","compatibility_mode","key_action","api_key","reasoning","capability_provider","model_catalog","models_fetched_at",*if(version==3)arrayOf("auth_type","model_catalog_mode")else emptyArray()))
            val profile=AiData.profile(raw,version);val id=profile.getString("id");val action=AiData.text(raw.opt("key_action"),10)
            if(!ids.add(id)||action !in setOf("keep","replace","clear")||(action!="replace"&&raw.has("api_key")))throw AiFault("invalid_configuration")
            val prior=previous[id];val reference=prior?.let{AiData.value(it,"secret_ref")}
            if(prior!=null&&reference!=null&&action=="keep"&&!AiData.canKeepKey(prior,profile))throw AiFault("invalid_configuration")
            if(version==1&&prior!=null&&listOf("provider","protocol","model").all{prior.opt(it)==profile.opt(it)}){
                for(field in listOf("reasoning","capability_provider"))if(!raw.has(field))profile.put(field,prior.opt(field))
            }
            if(version==1&&prior!=null&&listOf("provider","protocol","base_url").all{prior.opt(it)==profile.opt(it)})for(field in listOf("model_catalog","models_fetched_at"))if(!raw.has(field))profile.put(field,prior.opt(field))
            if(prior!=null&&(listOf("base_url","provider","protocol").any{prior.opt(it)!=profile.opt(it)}||prior.optString("auth_type","bearer")!=profile.optString("auth_type","bearer")||prior.optString("model_catalog_mode","standard")!=profile.optString("model_catalog_mode","standard"))){profile.put("model_catalog",JSONArray());profile.put("models_fetched_at",JSONObject.NULL)}
            // Validate again after preserving v2-only fields for an older client.
            AiData.profile(profile,version)
            profile.put("secret_ref",if(action=="keep")reference?:JSONObject.NULL else JSONObject.NULL)
            if(action=="replace")replacements[id]=AiData.secret(raw.opt("api_key"))
            profiles.put(profile)
        }
        val next=AiData.json("version" to maxOf(2,version),"active_profile_id" to active(body,ids),"profiles" to profiles)
        val created=mutableListOf<String>();var committed=false
        try {
            objects(profiles).forEach { profile -> replacements[profile.getString("id")]?.let{profile.put("secret_ref",writeSecret(it,created))} }
            val result=publicConfig(next);val encoded=next.toString().toByteArray(Charsets.UTF_8)
            if(encoded.size>AiData.LIMIT)throw AiFault("invalid_configuration")
            files.write(configFile,encoded);committed=true
            val retained=references(next);references(old).filter{it !in retained}.forEach{tryDelete(keyPath(it))}
            result
        }catch(e:AiFault){throw e}catch(e:Exception){throw AiFault("storage_error")}
        finally{if(!committed)created.forEach{tryDelete(keyPath(it))}}
    }
    /** Select from the latest config rather than saving a stale settings snapshot. */
    fun selectConfig(body:JSONObject):JSONObject=synchronized(gate){
        AiData.keys(body,"profile_id","model","reasoning")
        val id=AiData.id(body.opt("profile_id"));if(body.opt("profile_id")!=id)throw AiFault("invalid_configuration")
        val model=AiData.text(body.opt("model"),200,false,false);if(model!=model.trim())throw AiFault("invalid_configuration")
        val next=readStoredConfig()
        val profile=objects(next.getJSONArray("profiles")).firstOrNull{it.getString("id")==id}?:throw AiFault("invalid_configuration")
        val reasoning=AiReasoning.validate(profile.getString("provider"),AiData.value(profile,"capability_provider") as? String,
            profile.getString("protocol"),model,body.opt("reasoning"))
        profile.put("model",model);profile.put("reasoning",reasoning);next.put("active_profile_id",id)
        val result=publicConfig(next);val encoded=next.toString().toByteArray(Charsets.UTF_8)
        if(encoded.size>AiData.LIMIT)throw AiFault("invalid_configuration")
        try{files.write(configFile,encoded)}catch(_:Exception){throw AiFault("storage_error")}
        result
    }
    fun resolve(profileId:String):AiEndpoint=synchronized(gate){
        val id=AiData.id(profileId)
        val profile=objects(readStoredConfig().getJSONArray("profiles")).firstOrNull{it.getString("id")==id}?:throw AiFault("invalid_configuration")
        val reference=AiData.value(profile,"secret_ref") as? String?:throw AiFault("unauthorized")
        var plain:ByteArray?=null
        try {
            plain=cipher.unprotect(readBytes(keyPath(reference),64*1024),"key:$reference")
            val secret=AiData.utf8(plain);if(AiData.secret(secret)!=secret)throw AiFault("storage_error")
            AiEndpoint(id,profile.getString("base_url"),profile.getString("model"),profile.getString("protocol"),secret,profile.getBoolean("compatibility_mode"),
                profile.getString("provider"),AiData.value(profile,"capability_provider") as? String,JSONObject(profile.getJSONObject("reasoning").toString()),profile.toString(),
                profile.optString("auth_type","bearer"),profile.optString("model_catalog_mode","standard"))
        }catch(e:Exception){throw AiFault("storage_error")}finally{plain?.fill(0)}
    }
    fun cacheModels(endpoint:AiEndpoint,response:JSONObject):JSONObject=synchronized(gate){
        val catalog=AiData.modelResponse(response).getJSONArray("data")
        val config=readStoredConfig()
        val profile=objects(config.getJSONArray("profiles")).firstOrNull{it.getString("id")==endpoint.id}?:throw AiFault("cancelled")
        if(endpoint.configurationSnapshot==null||profile.toString()!=endpoint.configurationSnapshot)throw AiFault("cancelled")
        profile.put("model_catalog",catalog);profile.put("models_fetched_at",AiData.nowTimestamp())
        val encoded=config.toString().toByteArray(Charsets.UTF_8)
        if(encoded.size>AiData.LIMIT)throw AiFault("invalid_response")
        try{files.write(configFile,encoded)}catch(_:Exception){throw AiFault("storage_error")}
        publicConfig(config)
    }
    fun assistantState(body:JSONObject?=null):JSONObject=synchronized(gate){
        val file=File(directory,"assistant.bin");var plain:ByteArray?=null
        try{
            if(body!=null){AiData.keys(body,"document");val document=AiData.obj(body.opt("document"));val bytes=document.toString().toByteArray(Charsets.UTF_8);plain=bytes;if(bytes.size>1024*1024)throw AiFault("invalid_configuration");files.write(file,cipher.protect(bytes,"assistant"));document}
            else if(!exists(file))JSONObject()
            else{val bytes=cipher.unprotect(readBytes(file,1024*1024+65536),"assistant");plain=bytes;if(bytes.size>1024*1024)throw AiFault("storage_error");AiData.decode(AiData.utf8(bytes),"storage_error")}
        }catch(e:AiFault){throw e}catch(e:Exception){throw AiFault("storage_error")}finally{plain?.fill(0)}
    }
    fun loadHistory():JSONObject=synchronized(gate){
        var plain:ByteArray?=null
        try {
            if(!exists(historyFile))return@synchronized emptyHistory()
            plain=cipher.unprotect(readBytes(historyFile,HISTORY_LIMIT+64*1024),"history")
            if(plain.size>HISTORY_LIMIT)throw AiFault("storage_error")
            history(AiData.decode(AiData.utf8(plain),"storage_error"))
        }catch(e:Exception){throw AiFault("storage_error")}finally{plain?.fill(0)}
    }
    fun saveHistory(body:JSONObject):JSONObject=synchronized(gate){
        AiData.keys(body,"document");val previous=loadHistory() // Never overwrite a damaged prior file without explicit clear.
        val document=history(AiData.obj(body.opt("document")))
        if(previous.getInt("version")>=3&&document.getInt("version")<previous.getInt("version"))throw AiFault("invalid_configuration")
        val plain=document.toString().toByteArray(Charsets.UTF_8)
        if(plain.size>HISTORY_LIMIT)throw AiFault("invalid_configuration")
        try{files.write(historyFile,cipher.protect(plain,"history"));document}catch(e:Exception){throw AiFault("storage_error")}finally{plain.fill(0)}
    }
    fun clearHistory():JSONObject=synchronized(gate){
        try{if(exists(historyFile))files.delete(historyFile);emptyHistory()}catch(e:Exception){throw AiFault("storage_error")}
    }
    private fun readStoredConfig():JSONObject {
        try {
            if(!exists(configFile))return AiData.json("version" to 2,"active_profile_id" to null,"profiles" to JSONArray())
            val raw=AiData.decode(AiData.utf8(readBytes(configFile,AiData.LIMIT)),"storage_error")
            AiData.keys(raw,"version","active_profile_id","profiles");val version=AiData.configVersion(raw)
            val input=AiData.array(raw.opt("profiles"));if(input.length()>50)throw AiFault("storage_error")
            val profiles=JSONArray();val ids=mutableSetOf<String>()
            objects(input).forEach { item ->
                AiData.keys(item,*arrayOf("id","name","provider","protocol","base_url","model","compatibility_mode","secret_ref","reasoning","capability_provider","model_catalog","models_fetched_at",*if(version==3)arrayOf("auth_type","model_catalog_mode")else emptyArray()))
                if(version>=2&&listOf("reasoning","capability_provider","model_catalog","models_fetched_at").any{!item.has(it)})throw AiFault("storage_error")
                val profile=AiData.profile(item,version);val reference=AiData.value(item,"secret_ref")
                if(!ids.add(profile.getString("id"))||!item.has("secret_ref")||(reference!=null&&(reference !is String||!Regex("^[a-f0-9]{32}$").matches(reference))))throw AiFault("storage_error")
                profiles.put(profile.put("secret_ref",reference?:JSONObject.NULL))
            }
            return AiData.json("version" to maxOf(2,version),"active_profile_id" to active(raw,ids),"profiles" to profiles)
        }catch(e:Exception){throw AiFault("storage_error")}
    }
    private fun active(raw:JSONObject,ids:Set<String>):Any? {
        if(!raw.has("active_profile_id"))throw AiFault("invalid_configuration")
        val value=AiData.value(raw,"active_profile_id")
        if(ids.isEmpty()){if(value!=null)throw AiFault("invalid_configuration");return null}
        return AiData.id(value).also{if(it !in ids)throw AiFault("invalid_configuration")}
    }
    private fun publicConfig(raw:JSONObject)=AiData.json("version" to raw.getInt("version"),"active_profile_id" to AiData.value(raw,"active_profile_id"),
        "profiles" to JSONArray().apply{objects(raw.getJSONArray("profiles")).forEach{put(AiData.profile(it,raw.getInt("version")).put("has_key",AiData.value(it,"secret_ref")!=null))}})
    private fun writeSecret(secret:String,created:MutableList<String>):String {
        val reference=UUID.randomUUID().toString().replace("-","");val plain=secret.toByteArray(Charsets.UTF_8)
        try {
            val encrypted=cipher.protect(plain,"key:$reference")
            // Track only a successful exclusive creation; a random collision can
            // never cause rollback to remove somebody else's committed blob.
            files.create(keyPath(reference),encrypted);created.add(reference);return reference
        }finally{plain.fill(0)}
    }
    private fun keyPath(reference:String)=File(directory,"key-$reference.bin")
    private fun references(config:JSONObject)=objects(config.getJSONArray("profiles")).mapNotNull{AiData.value(it,"secret_ref") as? String}.toSet()
    private fun tryDelete(path:File){try{files.delete(path)}catch(_:Exception){}}
    private fun exists(path:File):Boolean {
        try{if(!Files.readAttributes(path.toPath(),BasicFileAttributes::class.java).isRegularFile)throw IOException();return true}
        catch(e:NoSuchFileException){return false}
    }
    private fun readBytes(path:File,max:Int):ByteArray=path.inputStream().use { input ->
        if(path.length()>max)throw IOException()
        val result=java.io.ByteArrayOutputStream();val buffer=ByteArray(16384)
        while(true){val read=input.read(buffer);if(read<0)break;if(result.size()+read>max)throw IOException();result.write(buffer,0,read)}
        result.toByteArray()
    }
    private fun objects(array:JSONArray)=List(array.length()){AiData.obj(array.opt(it))}
    private fun emptyHistory()=AiData.json("version" to 2,"conversations" to JSONArray())
    private fun history(raw:JSONObject):JSONObject {
        AiData.keys(raw,"version","conversations");val version=AiData.configVersion(raw,4)
        val input=AiData.array(raw.opt("conversations"));if(input.length()>100)throw AiFault("invalid_configuration")
        val output=JSONArray();val conversationIds=mutableSetOf<String>()
        objects(input).forEach { item ->
            AiData.keys(item,"id","mode","messages","title","updated_at","draft")
            val mode=hText(item.opt("mode"),true);if(mode !in (if(version>=3)setOf("daily","setup","organize")else setOf("daily","setup")))throw AiFault("invalid_configuration")
            val id=hText(item.opt("id"),true);if(!conversationIds.add(id))throw AiFault("invalid_configuration")
            val conversation=AiData.json("id" to id,"mode" to mode);copyText(item,conversation,"title","updated_at")
            val messages=JSONArray();val messageIds=mutableSetOf<String>()
            objects(AiData.array(item.opt("messages"))).forEach { message ->
                if(version==1)AiData.keys(message,"id","role","content","created_at","action_id","generation")
                else AiData.keys(message,"id","role","content","created_at","action_id","generation","execution")
                val role=hText(message.opt("role"),true);if(role !in setOf("user","assistant"))throw AiFault("invalid_configuration")
                val messageId=hText(message.opt("id"),true);if(!messageIds.add(messageId))throw AiFault("invalid_configuration")
                val entry=AiData.json("id" to messageId,"role" to role);copyText(message,entry,"content","created_at","action_id","generation")
                if(message.has("execution"))entry.put("execution",execution(AiData.obj(message.opt("execution"))))
                messages.put(entry)
            }
            conversation.put("messages",messages)
            if(item.has("draft"))conversation.put("draft",AiData.value(item,"draft")?.let{draft(AiData.obj(it),mode)}?:JSONObject.NULL)
            output.put(conversation)
        }
        return AiData.json("version" to maxOf(2,version),"conversations" to output).also{if(it.toString().toByteArray(Charsets.UTF_8).size>HISTORY_LIMIT)throw AiFault("invalid_configuration")}
    }
    private fun execution(raw:JSONObject):JSONObject {
        AiData.keys(raw,"profile_id","model","reasoning")
        val id=AiData.id(raw.opt("profile_id"));if(raw.opt("profile_id")!=id)throw AiFault("invalid_configuration")
        val model=AiData.text(raw.opt("model"),200,false,false);if(model!=model.trim())throw AiFault("invalid_configuration")
        val reason=AiData.obj(raw.opt("reasoning"));AiData.keys(reason,"mode","effort")
        val mode=reason.opt("mode") as? String?:throw AiFault("invalid_configuration")
        if(mode !in setOf("default","off","on","effort")||(mode!="effort"&&reason.has("effort")))throw AiFault("invalid_configuration")
        val normalized=AiData.json("mode" to mode)
        if(mode=="effort"){
            val effort=reason.opt("effort") as? String?:throw AiFault("invalid_configuration")
            if(effort !in setOf("low","medium","high","xhigh","max"))throw AiFault("invalid_configuration")
            normalized.put("effort",effort)
        }
        return AiData.json("profile_id" to id,"model" to model,"reasoning" to normalized)
    }
    private fun draft(raw:JSONObject,mode:String):JSONObject {
        if(mode=="organize"&&raw.opt("action")=="organize_draft")AiData.keys(raw,"version","action","reply","document","excluded")else AiData.keys(raw,"version","action","reply","document");AiData.version(raw)
        val action=hText(raw.opt("action"),true);val reply=hText(raw.opt("reply"),false)
        if(!raw.has("document"))throw AiFault("invalid_configuration")
        if(action=="ask"){
            if(reply.trim().isEmpty()||AiData.value(raw,"document")!=null)throw AiFault("invalid_configuration")
            return AiData.json("version" to 1,"action" to action,"reply" to reply,"document" to null)
        }
        if(action!=(when(mode){"daily"->"add_items";"organize"->"organize_draft";else->"setup_draft"})||reply.isNotEmpty())throw AiFault("invalid_configuration")
        val document=if(mode=="organize")try{HouseholdAiOrganizer.document(AiData.obj(raw.opt("document")))}catch(_:Exception){throw AiFault("invalid_configuration")}else importDocument(AiData.obj(raw.opt("document")))
        if(mode=="daily"&&document.getJSONArray("items").length()==0)throw AiFault("invalid_configuration")
        val result=AiData.json("version" to 1,"action" to action,"reply" to reply,"document" to document)
        if(raw.has("excluded")){
            val excluded=AiData.array(raw.opt("excluded"));if(excluded.length()>20000)throw AiFault("invalid_configuration")
            result.put("excluded",JSONArray(objects(excluded).map{row->AiData.keys(row,"name","reason");AiData.json("name" to hText(row.opt("name"),true),"reason" to hText(row.opt("reason"),true))}))
        }
        return result
    }
    private fun importDocument(raw:JSONObject):JSONObject {
        AiData.keys(raw,"format","version","metadata","items","reminders","lists");AiData.version(raw)
        if(hText(raw.opt("format"),true)!="household-import")throw AiFault("invalid_configuration")
        for(section in listOf("reminders","lists"))if(raw.has(section)&&AiData.array(raw.opt(section)).length()!=0)throw AiFault("invalid_configuration")
        val metadata=if(raw.has("metadata"))AiData.array(raw.opt("metadata"))else JSONArray();val items=if(raw.has("items"))AiData.array(raw.opt("items"))else JSONArray()
        if(metadata.length()+items.length() !in 1..20000)throw AiFault("invalid_configuration")
        val outputMetadata=JSONArray();val outputItems=JSONArray()
        objects(metadata).forEach { item ->
            AiData.keys(item,"kind","value","fields","custom_fields")
            val kind=hText(item.opt("kind"),true);if(kind !in setOf("location","category","state","tag","brand"))throw AiFault("invalid_configuration")
            val entry=AiData.json("kind" to kind,"value" to hText(item.opt("value"),true))
            if(item.has("fields"))entry.put("fields",textArray(item.opt("fields")))
            if(item.has("custom_fields"))entry.put("custom_fields",JSONArray().apply{objects(AiData.array(item.opt("custom_fields"))).forEach { field ->
                AiData.keys(field,"key","label","type");val type=hText(field.opt("type"),true);val key=hText(field.opt("key"),true)
                if(type !in setOf("text","number","date"))throw AiFault("invalid_configuration");safeCustomKey(key)
                put(AiData.json("key" to key,"label" to hText(field.opt("label"),true),"type" to type))
            }})
            outputMetadata.put(entry)
        }
        objects(items).forEach { item ->
            AiData.keys(item,"key","name","quantity","location","category","state","brand","unit","min_quantity","reminder_days","reminder_time","due_date","purchased_date","shelf_life_days","price","season","tags","custom_values","note")
            val quantity=item.opt("quantity");number(quantity);if((quantity as Number).toDouble()<0)throw AiFault("invalid_configuration")
            val entry=AiData.json("name" to hText(item.opt("name"),true),"quantity" to quantity)
            for(key in listOf("key","location","category","state","brand","unit","reminder_time","due_date","purchased_date","season","note"))
                if(item.has(key))entry.put(key,AiData.value(item,key)?.let{hText(it,false)}?:JSONObject.NULL)
            for(key in listOf("min_quantity","reminder_days","shelf_life_days","price"))
                if(item.has(key)){AiData.value(item,key)?.let{number(it)};entry.put(key,item.opt(key))}
            if(item.has("tags"))entry.put("tags",textArray(item.opt("tags")))
            if(item.has("custom_values"))entry.put("custom_values",JSONObject().apply{
                val custom=AiData.obj(item.opt("custom_values"));custom.keys().forEach { key ->
                    safeCustomKey(key);val value=AiData.value(custom,key)
                    if(value is String)put(key,hText(value,false))else{if(value!=null)number(value);put(key,value?:JSONObject.NULL)}
                }
            })
            outputItems.put(entry)
        }
        return AiData.json("format" to "household-import","version" to 1,"metadata" to outputMetadata,"items" to outputItems)
    }
    private fun safeCustomKey(key:String) {
        val denied=setOf("apikey","authorization","credentials","credential","password","secret","secretref","keyaction","auth","authentication","token","accesstoken","refreshtoken","clientsecret","headers","permissions","permission","roles","role","members","memberid","devices","deviceid","invitationtoken","photo","photos","photohash","photodata","photobase64","photoid","photourl","image","images","imageurl","imagedata","imagebase64","mime","mimetype")
        if(key.isEmpty()||key.lowercase().replace(Regex("[^a-z0-9]"),"") in denied)throw AiFault("invalid_configuration")
    }
    private fun number(value:Any?){if(value !is Number||!value.toDouble().isFinite())throw AiFault("invalid_configuration")}
    private fun hText(value:Any?,required:Boolean):String {
        if(value !is String||value.length>HISTORY_LIMIT||(required&&value.trim().isEmpty()))throw AiFault("invalid_configuration")
        return value
    }
    private fun textArray(value:Any?)=JSONArray().apply{val input=AiData.array(value);for(i in 0 until input.length())put(hText(input.opt(i),false))}
    private fun copyText(source:JSONObject,target:JSONObject,vararg keys:String){keys.forEach{if(source.has(it))target.put(it,hText(source.opt(it),false))}}
}
