package app.homeinventory

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.pdf.PdfRenderer
import android.os.Build
import android.os.ParcelFileDescriptor
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File

internal object HouseholdPdf {
    fun read(context:Context,encoded:String):JSONObject {
        require(encoded.length<=11_184_812){"PDF 超过 8 MB，请拆分后添加"}
        val bytes=Base64.decode(encoded,Base64.DEFAULT)
        require(bytes.size in 1..8*1024*1024){"PDF 为空或超过 8 MB"}
        val file=File.createTempFile("assistant-pdf-",".pdf",context.cacheDir)
        try{
            file.writeBytes(bytes)
            return ParcelFileDescriptor.open(file,ParcelFileDescriptor.MODE_READ_ONLY).use { descriptor ->
                PdfRenderer(descriptor).use { renderer ->
                    require(renderer.pageCount in 1..6){"一次最多读取 6 页 PDF，请把所需页面单独保存"}
                    val text=StringBuilder()
                    val images=JSONArray()
                    for(index in 0 until renderer.pageCount){
                        renderer.openPage(index).use { page ->
                            val content=if(Build.VERSION.SDK_INT>=35)runCatching{page.textContents.joinToString("\n"){it.text}}.getOrDefault("") else ""
                            if(content.isNotBlank()){
                                text.appendLine("第 ${index+1} 页").appendLine(content)
                                require(text.length<=60_000){"PDF 文本过长，请选取需要的页面"}
                            }else images.put(render(page))
                        }
                    }
                    JSONObject().put("text",text.toString()).put("images",images)
                }
            }
        }finally{file.delete()}
    }

    private fun render(page:PdfRenderer.Page):String{
        require(page.width>0&&page.height>0){"PDF 页面尺寸不正确"}
        val scale=1400f/maxOf(page.width,page.height)
        val bitmap=Bitmap.createBitmap((page.width*scale).toInt().coerceAtLeast(1),(page.height*scale).toInt().coerceAtLeast(1),Bitmap.Config.ARGB_8888)
        try{
            bitmap.eraseColor(Color.WHITE)
            page.render(bitmap,null,Matrix().apply{setScale(scale,scale)},PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
            val output=ByteArrayOutputStream()
            bitmap.compress(Bitmap.CompressFormat.JPEG,82,output)
            return "data:image/jpeg;base64,"+Base64.encodeToString(output.toByteArray(),Base64.NO_WRAP)
        }finally{bitmap.recycle()}
    }
}
