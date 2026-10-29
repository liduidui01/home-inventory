package app.homeinventory

import android.graphics.BitmapFactory
import android.util.Base64
import org.json.JSONObject
import java.security.MessageDigest

/** Only the bounded, metadata-free JPEG produced by the photo editor enters snapshots. */
internal object HouseholdPhoto {
    fun hash(bytes:ByteArray):String=MessageDigest.getInstance("SHA-256").digest(bytes).joinToString(""){"%02x".format(it)}
    fun validate(data:JSONObject):ByteArray {
        require(data.value("mime")=="image/jpeg"&&data.value("data") is String){"请使用 JPEG 图片"}
        val encoded=data.getString("data")
        require(encoded.length<=131072&&Regex("^[A-Za-z0-9+/]*={0,2}$").matches(encoded)&&encoded.length%4==0){"图片内容不正确或超过96KiB"}
        val bytes=try{Base64.decode(encoded,Base64.NO_WRAP)}catch(e:Exception){throw IllegalArgumentException("图片编码不正确")}
        require(bytes.size in 4..98304&&bytes[0].toInt()and 255==255&&bytes[1].toInt()and 255==216&&bytes[bytes.size-2].toInt()and 255==255&&bytes.last().toInt()and 255==217){"图片不是完整 JPEG 或超过96KiB"}
        var position=2
        while(position<bytes.size-2){
            require(bytes[position++].toInt()and 255==255){"JPEG 图片结构不正确"}
            while(position<bytes.size&&bytes[position].toInt()and 255==255)position++
            require(position<bytes.size){"JPEG 图片结构不正确"}
            val marker=bytes[position++].toInt()and 255
            if(marker==0xDA)break
            require(marker !in 0xE1..0xEF&&marker!=0xFE){"图片含额外元数据，请重新选择压缩"}
            if(marker==0xD8||marker==0xD9||marker in 0xD0..0xD7)continue
            require(position+2<=bytes.size){"JPEG 图片结构不正确"}
            val length=((bytes[position].toInt()and 255)shl 8)+(bytes[position+1].toInt()and 255)
            require(length>=2&&position+length<=bytes.size){"JPEG 图片结构不正确"};position+=length
        }
        val options=BitmapFactory.Options().apply{inJustDecodeBounds=true}
        BitmapFactory.decodeByteArray(bytes,0,bytes.size,options)
        require(options.outWidth in 1..960&&options.outHeight in 1..960&&options.outMimeType=="image/jpeg"){"图片最长边不能超过960像素"}
        return bytes
    }
}
