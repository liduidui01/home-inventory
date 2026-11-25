package app.homeinventory

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.io.IOException
import java.net.InetSocketAddress
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.security.KeyStore
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.ConcurrentHashMap
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager

internal interface PeerVault { fun read():JSONObject;fun write(data:JSONObject) }

/** AES-GCM values; the encryption key is non-exportable and owned by Android Keystore. */
internal class EncryptedPeerVault(context:Context,storageName:String="household-device-links"):PeerVault {
    private val preferences=context.getSharedPreferences(storageName,Context.MODE_PRIVATE)
    private val alias="app.homeinventory.device-links.v1.$storageName"
    private fun key():SecretKey {
        val store=KeyStore.getInstance("AndroidKeyStore").apply{load(null)}
        (store.getKey(alias,null) as? SecretKey)?.let{return it}
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore").run{
            init(KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true).build());generateKey()
        }
    }
    @Synchronized override fun read():JSONObject {
        val encoded=preferences.getString("encrypted",null)?:return JSONObject()
        try {
            val data=Base64.decode(encoded,Base64.NO_WRAP);require(data.size>28)
            val cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.DECRYPT_MODE,key(),GCMParameterSpec(128,data.copyOfRange(0,12)))
            return JSONObject(String(cipher.doFinal(data.copyOfRange(12,data.size)),Charsets.UTF_8))
        }catch(e:Exception){throw IllegalStateException("本机设备凭据无法读取，请在另一台设备解绑后重新绑定")}
    }
    @Synchronized override fun write(data:JSONObject) {
        val cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.ENCRYPT_MODE,key())
        val encrypted=cipher.iv+cipher.doFinal(data.toString().toByteArray(Charsets.UTF_8))
        check(preferences.edit().putString("encrypted",Base64.encodeToString(encrypted,Base64.NO_WRAP)).commit()){"无法保存绑定凭据，请检查手机剩余空间"}
    }
}

/** Foreground-only LAN client. Network waits never hold HouseholdStore's monitor. */
internal class HouseholdSync(
    private val context:Context,
    private val store:HouseholdStore,
    private val vault:PeerVault=EncryptedPeerVault(context),
    private val allowLoopbackForTests:Boolean=false,
    private val hostTls: () -> PhoneTls = ::phoneTls,
    private val hostAddresses: () -> List<String> = ::phoneLanAddresses
) {
    private val sockets=ConcurrentHashMap.newKeySet<SSLSocket>()
    @Volatile private var closed=false
    private val pendingDirectory=File(context.cacheDir,"household-sync-pending").apply{mkdirs()}
    private val vaultLock=Any()
    private val hostLock = Any()
    @Volatile private var phoneHost: HouseholdPhoneHost? = null
    private var mayHost = true
    private var hostEpoch = 0

    private fun startHost(body: JSONObject): JSONObject {
        val name = body.optString("name").trim()
        require(name.isNotEmpty() && name.toByteArray(Charsets.UTF_8).size <= 500) { "请填写手机名称" }
        val epoch = synchronized(hostLock) {
            check(!closed && mayHost) { "请在应用前台开启局域网连接" }
            if (phoneHost != null) return HouseholdStore.json("enabled" to true)
            hostEpoch
        }
        val addresses = hostAddresses()
        require(addresses.isNotEmpty()) { "请先连接家庭 Wi-Fi" }
        val candidate = HouseholdPhoneHost(store, installationId(), name, hostTls(), addresses, allowLoopbackForTests)
        synchronized(hostLock) {
            if (closed || !mayHost || epoch != hostEpoch) {
                candidate.close()
                error("连接已关闭，请返回应用重新开启")
            }
            phoneHost = candidate
        }
        return HouseholdStore.json("enabled" to true)
    }

    private fun stopHost(): JSONObject = synchronized(hostLock) {
        hostEpoch++
        phoneHost?.close()
        phoneHost = null
        HouseholdStore.json("enabled" to false)
    }

    internal fun foreground(active: Boolean) = synchronized(hostLock) {
        mayHost = active
        if (!active) stopHost()
    }

    private fun requireHost(): HouseholdPhoneHost = phoneHost ?: error("请先开启手机局域网连接")
    private fun readVault():JSONObject=synchronized(vaultLock){vault.read()}
    private fun updateVault(change:(JSONObject)->Unit){synchronized(vaultLock){val data=vault.read();change(data);vault.write(data)}}
    private fun installationId():String {
        synchronized(vaultLock){val data=vault.read();val old=data.optString("installation_id");if(Regex("^[a-f0-9]{32}$").matches(old))return old
            val id=HouseholdStore.randomId();data.put("installation_id",id);vault.write(data);return id}
    }
    private fun peer(id:String):JSONObject {
        require(Regex("^[a-f0-9]{32}$").matches(id)){"设备标识不正确"}
        return readVault().optJSONObject("peers")?.optJSONObject(id)?.let{JSONObject(it.toString())}?:throw IllegalArgumentException("设备尚未绑定，请先扫码")
    }
    fun execute(action:String,body:JSONObject):JSONObject=when(action){
        "status"->status()
        "start"->startHost(body)
        "stop"->stopHost()
        "refreshQr"->HouseholdStore.json("qr" to requireHost().qr(true))
        "approve"->requireHost().decide(body.getString("id"),true)
        "reject"->requireHost().decide(body.getString("id"),false)
        "unbindIncoming"->store.unbindPhonePeer(body.getString("id"))
        "pair"->pair(body)
        "previewDownload"->previewDownload(body.getString("id"))
        "applyDownload"->applyDownload(body.getString("id"))
        "upload"->upload(body.getString("id"))
        "checkTransfer"->checkTransfer(body.getString("id"))
        "clearTransfer"->clearTransfer(body.getString("id"))
        "undo"->store.undoSnapshot(body.optString("expected_revision"))
        "unbind"->unbind(body.getString("id"))
        else->throw IllegalArgumentException("不支持的联动操作")
    }
    private fun status():JSONObject {
        val peers=readVault().optJSONObject("peers")?:JSONObject()
        val array=JSONArray()
        peers.keys().forEach { id -> val p=peers.getJSONObject(id);array.put(HouseholdStore.json("id" to id,"name" to p.optString("name","家庭电脑"),"pending_transfer" to p.value("pending_transfer"),"kind" to p.optString("host_kind","computer"))) }
        val host = synchronized(hostLock) {
            val active = phoneHost
            HouseholdStore.json("enabled" to (active != null), "qr" to active?.qr(), "pending" to (active?.offers() ?: JSONArray()))
        }
        return host.put("peers",array).put("incoming",store.phonePeers())
            .put("revision",store.revision()).put("recovery",store.recoveryInfo() ?: JSONObject.NULL)
    }
    private fun pair(body:JSONObject):JSONObject {
        val text=body.optString("qr");require(text.toByteArray(Charsets.UTF_8).size<=16384){"二维码内容不正确"}
        val qr=try{JSONObject(text)}catch(e:Exception){throw IllegalArgumentException("请扫描家中物品的设备联动二维码")}
        require(qr.optString("format")=="home-inventory-pair"&&qr.optInt("version")==1){"二维码类型或版本不兼容"}
        val now=System.currentTimeMillis()/1000
        require(qr.optLong("expires_at") in (now+1)..(now+600)){"二维码已过期，请在另一台设备刷新后重扫"}
        require(Regex("^[a-f0-9]{32}$").matches(qr.optString("computer_id"))&&Regex("^[a-f0-9]{64}$").matches(qr.optString("fingerprint"))&&Regex("^[a-f0-9]{64}$").matches(qr.optString("nonce"))){"二维码校验信息不正确"}
        validateAddresses(qr)
        val name=body.optString("name").trim();require(name.isNotEmpty()&&name.toByteArray(Charsets.UTF_8).size<=500){"请填写手机名称"}
        val install=installationId()
        require(qr.optString("computer_id") != install) { "请扫描另一台设备上的二维码" }
        val phone = qr.optString("host_kind") == "phone"

        val pairBody=HouseholdStore.json("nonce" to qr.getString("nonce"),"name" to name)
        require(qr.value("invitation_token")==null){"家庭邀请已停用，请扫描普通连接二维码"}
        val result=exchange(qr,"pair",pairBody,install,"",135000)
        require(result.optString("computer_id") == qr.getString("computer_id") &&
            result.optString("device_id") == install &&
            Regex("^[a-f0-9]{64}$").matches(result.optString("secret")) &&
            (if (phone) result.optString("host_kind") == "phone" else result.optLong("member_id") > 1)) {
            "另一台设备返回的绑定信息不完整"
        }
        val id = qr.getString("computer_id")
        val record = HouseholdStore.json("host" to qr.getString("host"),"addresses" to qr.optJSONArray("addresses"),
            "port" to qr.getInt("port"),"fingerprint" to qr.getString("fingerprint"),"computer_id" to id,
            "name" to result.optString("name",qr.optString("name","家庭设备")),"device_id" to install,
            "secret" to result.getString("secret"),"host_kind" to (if(phone) "phone" else "computer"))
        if (!phone) {
            record.put("member_id",result.getLong("member_id")).put("member_name",result.optString("member_name",name))
        }
        updateVault { data ->
            val peers = data.optJSONObject("peers") ?: JSONObject()
            // A changed network address must not discard an unresolved transfer.
            peers.optJSONObject(id)?.value("pending_transfer")?.let { record.put("pending_transfer", it) }
            peers.put(id,record)
            data.put("peers",peers)
        }
        if (!phone) store.setMemberIdentity(record.getLong("member_id"),record.getString("member_name"))
        return HouseholdStore.json("paired" to true,"id" to record.getString("computer_id"))
    }
    private fun previewDownload(id:String):JSONObject {
        val remote=peer(id);val version=supportedSnapshotVersion(remote);val expected=store.revision()
        val received=authenticated(remote,"pull",HouseholdStore.json("snapshot_version" to version))
        val snapshot=received.optJSONObject("snapshot")?:throw IOException("另一台设备返回的快照不完整")
        val information=store.validateSnapshot(snapshot)
        val proposal=HouseholdStore.randomId();val source=received.optString("source",remote.getString("name"))
        val record=HouseholdStore.json("id" to proposal,"expected_revision" to expected,"source" to source,"snapshot" to snapshot)
        pendingDirectory.listFiles()?.filter{System.currentTimeMillis()-it.lastModified()>30*60*1000}?.forEach{it.delete()}
        pendingDirectory.listFiles()?.sortedByDescending{it.lastModified()}?.drop(3)?.forEach{it.delete()}
        writeAtomic(File(pendingDirectory,"$proposal.json"),record.toString())
        return HouseholdStore.json("id" to proposal,"items" to information.getLong("items"),"source" to source)
    }
    private fun applyDownload(id:String):JSONObject {
        require(Regex("^[a-f0-9]{32}$").matches(id)){"下载预览标识不正确"}
        store.receipt(id)?.let{return it}
        val file=File(pendingDirectory,"$id.json")
        require(file.isFile&&System.currentTimeMillis()-file.lastModified()<=30*60*1000){"下载预览已失效，请重新下载确认"}
        val point=JSONObject(file.readText(Charsets.UTF_8))
        val result=store.applySnapshot(id,point.getString("expected_revision"),point.getJSONObject("snapshot"),point.getString("source"))
        file.delete();return result
    }
    private fun upload(id:String):JSONObject {
        val remote=peer(id)
        if(remote.has("pending_transfer")) {
            val previous=checkTransfer(id)
            if(previous.optString("state")=="applied")return (previous.optJSONObject("result")?:HouseholdStore.json("applied" to true)).put("message","接收设备已完成上次覆盖，未重新上传当前修改；如需发送新修改，请再次手动上传")
            throw IllegalStateException(if(previous.optString("state")=="pending")"接收设备还未确认上次上传，请在对方设备处理后查询结果" else "上次上传结果尚未确认，未重复发送。请先在接收设备核对数据，必要时在两端解绑后重新绑定")
        }
        val version=supportedSnapshotVersion(remote)
        val transfer=HouseholdStore.randomId();val snapshot=store.syncBackup()
        require(snapshot.getInt("version")<=version){"待办数据包含未安排日期、无提醒时刻或自定义顺序，请先升级接收设备"}
        require(HouseholdStore.json("v" to 1,"op" to "push","id" to "0".repeat(32),"device" to remote.getString("device_id"),"secret" to remote.getString("secret"),"body" to HouseholdStore.json("transfer_id" to transfer,"snapshot" to snapshot)).toString().toByteArray(Charsets.UTF_8).size<=MAX_FRAME){"完整数据（含图片）超过40MiB，未发送或覆盖，请减少图片后重试"}
        // Persist before sending: process death or loss of the response can never trigger a blind resend.
        updateVault{it.getJSONObject("peers").getJSONObject(id).put("pending_transfer",transfer)}
        return try {
            val result=authenticated(remote,"push",HouseholdStore.json("transfer_id" to transfer,"snapshot" to snapshot),135000)
            require(result.optBoolean("applied")){"接收设备尚未确认覆盖，请查询上次上传结果"}
            clearPending(id,transfer);result
        }catch(error:Exception){
            if(closed)throw error
            try{val state=checkTransfer(id);if(state.optString("state")=="applied")return state.optJSONObject("result")?:HouseholdStore.json("applied" to true)}catch(ignored:Exception){}
            throw error
        }
    }
    private fun clearPending(id:String,transfer:String){updateVault{val p=it.optJSONObject("peers")?.optJSONObject(id);if(p?.optString("pending_transfer")==transfer)p.remove("pending_transfer")}}
    private fun checkTransfer(id:String):JSONObject {
        val remote=peer(id);val transfer=remote.optString("pending_transfer")
        if(transfer.isEmpty())return HouseholdStore.json("state" to "none","message" to "没有未确认的上传","can_clear" to false)
        val response=authenticated(remote,"status",HouseholdStore.json("transfer_id" to transfer))
        if(response.optString("state")=="applied")clearPending(id,transfer)
        val state=response.optString("state")
        require(state in setOf("applied","pending","unknown")){"接收设备返回的传输状态不正确"}
        response.put("can_clear",state=="unknown")
        response.put("message",when(state){"applied"->"接收设备已完成上次覆盖，未重复上传";"pending"->"接收设备仍在等待确认，请在对方设备处理后再核对";else->"接收设备没有可确认的传输记录。请先在对方设备核对当前数据，再决定是否清除本机未确认标记"})
        return response
    }
    private fun clearTransfer(id:String):JSONObject {
        val old=peer(id).optString("pending_transfer")
        if(old.isEmpty())return HouseholdStore.json("message" to "没有未确认的上传")
        val result=checkTransfer(id)
        require(result.optString("state")!="pending"){"对方设备仍有待确认的覆盖，请先接收或拒绝"}
        if(result.optString("state")=="applied")return result
        clearPending(id,old)
        return HouseholdStore.json("state" to "cleared","message" to "已清除未确认标记，未发送新数据。下一次上传仍需对方确认")
    }
    private fun unbind(id:String):JSONObject {
        val remote=peer(id)
        try { authenticated(remote,"unbind",JSONObject()) }
        catch(e:Exception){if(e.message?.contains("已解绑")!=true&&e.message?.contains("已被移除")!=true)throw e}
        updateVault{it.optJSONObject("peers")?.remove(id)}
        return HouseholdStore.json("unbound" to true)
    }
    private fun supportedSnapshotVersion(remote:JSONObject):Int {
        val capabilities=try{authenticated(remote,"capabilities",JSONObject())}catch(e:RemoteFailure){
            if(e.message in setOf("不支持的同步操作","未知操作","不支持的操作"))throw IllegalStateException("电脑版本不支持新版清单数据，请将电脑和手机都升级到 v1.6.0 或更新版本",e)
            throw e
        }
        val versions=capabilities.optJSONArray("snapshot_versions")?.values().orEmpty().filterIsInstance<Number>().map{it.toInt()}
        return listOf(5,4).firstOrNull{it in versions}?:throw IllegalStateException("请升级对方设备后再同步")
    }
    private fun authenticated(remote:JSONObject,operation:String,body:JSONObject,timeout:Int=15000):JSONObject {
        val previous=remote.getString("host")
        val result=exchange(remote,operation,body,remote.getString("device_id"),remote.getString("secret"),timeout)
        if(remote.getString("host")!=previous)updateVault { data ->
            val saved=data.optJSONObject("peers")?.optJSONObject(remote.getString("computer_id"))
            if(saved?.optString("secret")==remote.getString("secret"))saved.put("host",remote.getString("host"))
        }
        return result
    }
    private fun validateAddresses(endpoint:JSONObject):List<String> {
        val port=endpoint.optInt("port");require(port in 1..65535){"电脑端口不正确"}
        val primary=endpoint.optString("host");require(privateAddress(primary,allowLoopbackForTests)){"只支持家庭局域网的 IPv4 地址"}
        val addresses=linkedSetOf(primary)
        endpoint.optJSONArray("addresses")?.values()?.forEach{address->require(address is String&&privateAddress(address,allowLoopbackForTests)){"二维码包含非局域网地址"};addresses.add(address)}
        require(addresses.size<=8){"二维码地址过多"};return addresses.toList()
    }
    private fun exchange(endpoint:JSONObject,operation:String,body:JSONObject,device:String,secret:String,timeout:Int):JSONObject {
        check(!closed){"应用已关闭，未继续连接电脑"}
        val addresses=validateAddresses(endpoint);val fingerprint=endpoint.optString("fingerprint")
        require(Regex("^[a-f0-9]{64}$").matches(fingerprint)){"电脑证书指纹不正确，请重新扫码"}
        val trust=object:X509TrustManager {
            override fun getAcceptedIssuers():Array<X509Certificate> = emptyArray()
            override fun checkClientTrusted(chain:Array<out X509Certificate>?,authType:String?) { throw CertificateException("不接受客户端证书") }
            override fun checkServerTrusted(chain:Array<out X509Certificate>?,authType:String?) {
                if(chain.isNullOrEmpty())throw CertificateException("电脑证书不存在")
                chain[0].checkValidity()
                val expected=hexBytes(fingerprint)
                val actual=MessageDigest.getInstance("SHA-256").digest(chain[0].encoded)
                if(!MessageDigest.isEqual(expected,actual))throw CertificateException("电脑证书已变化，请重新扫码核对")
            }
        }
        val ssl=SSLContext.getInstance("TLS").apply{init(null,arrayOf<TrustManager>(trust),SecureRandom())}
        var failure:Exception?=null
        for(address in addresses){
            check(!closed){"应用已关闭，未继续连接电脑"}
            val socket=ssl.socketFactory.createSocket() as SSLSocket
            var startedSending=false
            sockets.add(socket)
            if(closed){sockets.remove(socket);socket.close();throw IllegalStateException("应用已关闭，未继续连接电脑")}
            try {
                socket.enabledProtocols=socket.supportedProtocols.filter{it=="TLSv1.2"||it=="TLSv1.3"}.toTypedArray()
                socket.soTimeout=timeout;socket.connect(InetSocketAddress(address,endpoint.getInt("port")),4000);socket.startHandshake()
                val request=HouseholdStore.json("v" to 1,"op" to operation,"id" to HouseholdStore.randomId(),"device" to device,"secret" to secret,"body" to body)
                val bytes=request.toString().toByteArray(Charsets.UTF_8);require(bytes.size<=MAX_FRAME){"同步数据超过40MB，请先减少本次数据"}
                startedSending=true
                DataOutputStream(socket.outputStream).apply{writeInt(bytes.size);write(bytes);flush()}
                val input=DataInputStream(socket.inputStream);val length=input.readInt()
                require(length in 1..MAX_FRAME){"电脑返回的数据长度不正确"}
                val runtime=Runtime.getRuntime();val available=runtime.maxMemory()-(runtime.totalMemory()-runtime.freeMemory())
                require(length.toLong()*8<available){"手机当前可用内存不足以安全接收这份数据，请关闭其他应用后重试；原数据保留"}
                val received=ByteArray(length);input.readFully(received)
                val decoded=Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(received)).toString()
                val response=JSONObject(decoded)
                if(!response.optBoolean("ok"))throw RemoteFailure(response.optString("error","电脑拒绝了此次连接"))
                val data=response.value("data")
                val parsed=when(data){is JSONObject->data;null->JSONObject();else->throw IOException("电脑返回的内容不完整")}
                endpoint.put("host",address)
                return parsed
            }catch(e:RemoteFailure){throw e}
            catch(e:Exception){failure=e}
            finally{sockets.remove(socket);try{socket.close()}catch(ignored:Exception){}}
            // Never repeat a mutating request at another address after a connected socket failed.
            if(startedSending&&operation in setOf("pair","push","unbind"))break
        }
        throw IOException(if(failure is javax.net.ssl.SSLException)"无法验证设备证书，请在另一台设备刷新二维码后重新扫描" else "暂时无法连接另一台设备，请确认对方已开启连接、两台设备在同一局域网。电脑可检查防火墙",failure)
    }
    fun close(){closed=true;foreground(false);sockets.forEach{try{it.close()}catch(ignored:Exception){}};sockets.clear()}
    private class RemoteFailure(message:String):IOException(message)
    companion object {
        const val MAX_FRAME=40*1024*1024
        internal fun privateAddress(value:String,allowLoopback:Boolean=false):Boolean {
            if(!Regex("^[0-9]{1,3}(\\.[0-9]{1,3}){3}$").matches(value))return false
            val parts=value.split('.').map{if(it.length>1&&it.startsWith('0'))return false else it.toInt()}
            if(parts.any{it !in 0..255})return false
            return parts[0]==10||(parts[0]==172&&parts[1] in 16..31)||(parts[0]==192&&parts[1]==168)||(allowLoopback&&parts[0]==127)
        }
        private fun hexBytes(value:String):ByteArray=ByteArray(value.length/2){value.substring(it*2,it*2+2).toInt(16).toByte()}
        private fun writeAtomic(file:File,content:String){val atomic=AtomicFile(file);val out=atomic.startWrite();try{out.write(content.toByteArray(Charsets.UTF_8));atomic.finishWrite(out)}catch(e:Exception){atomic.failWrite(out);throw e}}
    }
}
