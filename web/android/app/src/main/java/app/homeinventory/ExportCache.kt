package app.homeinventory

import android.content.Context
import android.util.AtomicFile
import org.json.JSONObject
import java.io.File

/** Keep large exports out of Android's size-limited Activity saved-state Binder parcel. */
internal class ExportCache(context:Context) {
    private val directory=File(context.cacheDir,"household-exports").apply{mkdirs()}
    fun prepare(options:JSONObject):File {
        val content=options.optString("content")
        val token=HouseholdStore.randomId()
        options.remove("content")
        options.put("exportToken",token)
        val encoding=options.optString("encoding","utf8")
        require(encoding in setOf("utf8","base64")){"文件编码不受支持"}
        val bytes=if(encoding=="base64"){
            require(content.length<=55924056&&content.length%4==0&&Regex("^[A-Za-z0-9+/]*={0,2}$").matches(content)){"导出文件编码不正确或超过40MB"}
            android.util.Base64.decode(content,android.util.Base64.NO_WRAP)
        }else content.toByteArray(Charsets.UTF_8)
        require(bytes.size<=40*1024*1024){"导出文件超过40MB"}
        val file=File(directory,"$token.export");val atomic=AtomicFile(file);val out=atomic.startWrite()
        try{out.write(bytes);atomic.finishWrite(out)}catch(e:Exception){atomic.failWrite(out);throw e}
        return file
    }
    fun locate(options:JSONObject):File {
        val token=options.optString("exportToken")
        require(Regex("^[a-f0-9]{32}$").matches(token)){"临时备份已失效，请重新导出"}
        return File(directory,"$token.export")
    }
    fun cleanExpired(){directory.listFiles()?.filter{Regex("^[a-f0-9]{32}\\.export(?:\\.bak|\\.new)?$").matches(it.name)&&System.currentTimeMillis()-it.lastModified()>2*60*60*1000}?.forEach{it.delete()}}
}
