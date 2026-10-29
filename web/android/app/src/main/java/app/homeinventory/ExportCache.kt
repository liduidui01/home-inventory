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
        val bytes=content.toByteArray(Charsets.UTF_8)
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
