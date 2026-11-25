package app.homeinventory

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import org.json.JSONArray
import org.json.JSONObject
import java.io.DataInputStream
import java.io.DataOutputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.net.SocketTimeoutException
import java.net.NetworkInterface
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.MessageDigest
import java.security.Principal
import java.security.PrivateKey
import java.security.SecureRandom
import java.security.cert.X509Certificate
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLEngine
import javax.net.ssl.SSLServerSocket
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509ExtendedKeyManager
import app.homeinventory.HouseholdStore.Companion.json

internal data class PhoneTls(val context: SSLContext, val fingerprint: String)

/** The private key stays on the phone and is used solely for this LAN listener. */
internal fun phoneTls(): PhoneTls {
    val alias = "app.homeinventory.phone-lan.v1"
    val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    if (!store.containsAlias(alias)) {
        KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_RSA, "AndroidKeyStore").apply {
            initialize(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(2048)
                .setDigests(KeyProperties.DIGEST_SHA256, KeyProperties.DIGEST_SHA384, KeyProperties.DIGEST_SHA512)
                .setSignaturePaddings(KeyProperties.SIGNATURE_PADDING_RSA_PKCS1, KeyProperties.SIGNATURE_PADDING_RSA_PSS)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_RSA_PKCS1)
                .build())
        }.generateKeyPair()
    }
    val key = store.getKey(alias, null) as PrivateKey
    val certificate = store.getCertificate(alias) as X509Certificate
    val manager = object : X509ExtendedKeyManager() {
        override fun getClientAliases(keyType: String?, issuers: Array<out Principal>?): Array<String>? = null
        override fun chooseClientAlias(keyType: Array<out String>?, issuers: Array<out Principal>?, socket: Socket?): String? = null
        override fun getServerAliases(keyType: String?, issuers: Array<out Principal>?) =
            if (keyType == "RSA") arrayOf(alias) else null
        override fun chooseServerAlias(keyType: String?, issuers: Array<out Principal>?, socket: Socket?) =
            getServerAliases(keyType, issuers)?.firstOrNull()
        override fun chooseEngineServerAlias(keyType: String?, issuers: Array<out Principal>?, engine: SSLEngine?) =
            getServerAliases(keyType, issuers)?.firstOrNull()
        override fun getCertificateChain(requested: String?) = if (requested == alias) arrayOf(certificate) else null
        override fun getPrivateKey(requested: String?) = if (requested == alias) key else null
    }
    val ssl = SSLContext.getInstance("TLS").apply { init(arrayOf(manager), null, SecureRandom()) }
    val fingerprint = MessageDigest.getInstance("SHA-256").digest(certificate.encoded).hex()
    return PhoneTls(ssl, fingerprint)
}

private fun ByteArray.hex() = joinToString("") { "%02x".format(it) }
private val deviceIdPattern = Regex("^[a-f0-9]{32}$")
private val secretPattern = Regex("^[a-f0-9]{64}$")
private val random = SecureRandom()
private fun secret() = ByteArray(32).also(random::nextBytes).hex()

internal fun phoneLanAddresses(): List<String> = NetworkInterface.getNetworkInterfaces().toList()
    .filter { it.isUp && !it.isLoopback && !it.isPointToPoint }
    .flatMap { it.inetAddresses.toList() }
    .mapNotNull { it.hostAddress }
    .filter { HouseholdSync.privateAddress(it) }.distinct().take(8)

/** One user-started, foreground session. No HTTP, database paths or management commands exposed on the LAN. */
internal class HouseholdPhoneHost(
    private val store: HouseholdStore,
    private val installationId: String,
    private val name: String,
    private val tls: PhoneTls,
    addresses: List<String>,
    private val allowLoopbackForTests: Boolean = false
) : AutoCloseable {
    private val gate = Any()
    private val workers = Executors.newCachedThreadPool()
    private val deadlines = Executors.newSingleThreadScheduledExecutor()
    private val slots = Semaphore(2)
    private val sockets = ConcurrentHashMap.newKeySet<SSLSocket>()
    private val listeners = mutableListOf<SSLServerSocket>()
    private val localAddresses = mutableListOf<String>()
    private var nonce = secret()
    private var expiresAt = System.currentTimeMillis() / 1000 + 120
    private var pending: Proposal? = null
    @Volatile private var closed = false

    private class Proposal(
        val kind: String,
        val device: String,
        val name: String,
        val credential: String,
        val transferId: String? = null,
        val snapshot: JSONObject? = null,
        val revision: String? = null,
        val items: Long? = null
    ) {
        val id = HouseholdStore.randomId()
        val done = CountDownLatch(1)
        var executing = false
        var result: JSONObject? = null
        var error: String? = null
        fun public() = json("id" to id, "kind" to kind, "name" to name, "items" to items)
    }

    init {
        try {
            for (address in addresses.distinct().take(8)) {
                require(HouseholdSync.privateAddress(address, allowLoopbackForTests)) { "连接地址必须在局域网内" }
                val listener = tls.context.serverSocketFactory.createServerSocket() as SSLServerSocket
                try {
                    listener.reuseAddress = true
                    listener.enabledProtocols = listener.supportedProtocols.filter { it == "TLSv1.2" || it == "TLSv1.3" }.toTypedArray()
                    val bindAddress = InetAddress.getByName(address)
                    val port = listeners.firstOrNull()?.localPort ?: if (allowLoopbackForTests) 0 else 48673
                    try { listener.bind(InetSocketAddress(bindAddress, port), 4) }
                    catch (first: java.net.BindException) {
                        if (listeners.isNotEmpty()) throw first
                        listener.bind(InetSocketAddress(bindAddress, 0), 4)
                    }
                    listeners.add(listener)
                    localAddresses.add(address)
                } catch (e: Exception) {
                    listener.close()
                }
            }
            require(listeners.isNotEmpty()) { "没有可用的局域网地址，请先连接同一 Wi-Fi" }
            listeners.forEach { listener -> workers.execute { accept(listener) } }
        } catch (e: Exception) {
            close()
            throw e
        }
    }

    fun qr(refresh: Boolean = false): String = synchronized(gate) {
        check(!closed) { "手机已关闭连接" }
        if (refresh) {
            nonce = secret()
            expiresAt = System.currentTimeMillis() / 1000 + 120
        }
        json("format" to "home-inventory-pair", "version" to 1, "host_kind" to "phone",
            "computer_id" to installationId, "host" to localAddresses.first(), "addresses" to JSONArray(localAddresses),
            "port" to listeners.first().localPort, "name" to name, "fingerprint" to tls.fingerprint,
            "nonce" to nonce, "expires_at" to expiresAt).toString()
    }

    fun offers(): JSONArray = synchronized(gate) {
        val offer = pending?.takeUnless { it.executing }
        if (offer == null) JSONArray() else JSONArray().put(offer.public())
    }

    private fun accept(listener: SSLServerSocket) {
        while (!closed) {
            val socket = try { listener.accept() as SSLSocket } catch (_: Exception) { break }
            if (!HouseholdSync.privateAddress(socket.inetAddress.hostAddress.orEmpty(), allowLoopbackForTests) ||
                closed || !slots.tryAcquire()) {
                socket.close()
                continue
            }
            sockets.add(socket)
            try { workers.execute { handle(socket) } }
            catch (_: java.util.concurrent.RejectedExecutionException) {
                sockets.remove(socket)
                slots.release()
                socket.close()
            }
        }
    }

    private fun handle(socket: SSLSocket) {
        try {
            val deadline = deadlines.schedule({ runCatching { socket.close() } }, 30, TimeUnit.SECONDS)
            val request = try {
                socket.soTimeout = 30_000
                socket.startHandshake()
                readFrame(DataInputStream(socket.inputStream))
            } finally {
                deadline.cancel(false)
            }
            val response = try { json("ok" to true, "data" to dispatch(request, socket)) }
            catch (error: IllegalArgumentException) { json("ok" to false, "error" to error.message) }
            catch (error: IllegalStateException) { json("ok" to false, "error" to error.message) }
            catch (_: Exception) { json("ok" to false, "error" to "手机未能完成本次联动，请检查数据或网络") }
            val bytes = response.toString().toByteArray(Charsets.UTF_8)
            val outgoing = if (bytes.size <= HouseholdSync.MAX_FRAME) bytes else
                json("ok" to false, "error" to "完整数据超过40 MiB，请减少图片后重试").toString().toByteArray(Charsets.UTF_8)
            val writeDeadline = deadlines.schedule({ runCatching { socket.close() } }, 30, TimeUnit.SECONDS)
            try { DataOutputStream(socket.outputStream).apply { writeInt(outgoing.size); write(outgoing); flush() } }
            finally { writeDeadline.cancel(false) }
        } catch (_: Exception) {
            // A lost socket never retries a write. The sender can check its transfer receipt.
        } finally {
            sockets.remove(socket)
            slots.release()
            runCatching { socket.close() }
        }
    }

    private fun readFrame(input: DataInputStream): JSONObject {
        val length = input.readInt()
        require(length in 1..HouseholdSync.MAX_FRAME) { "传输数据长度不正确" }
        val runtime = Runtime.getRuntime()
        val free = runtime.maxMemory() - (runtime.totalMemory() - runtime.freeMemory())
        require(length.toLong() * 8 < free) { "手机可用内存不足" }
        val data = ByteArray(length)
        input.readFully(data)
        return JSONObject(Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
            .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(data)).toString())
    }

    private fun dispatch(request: JSONObject, socket: SSLSocket): JSONObject {
        check(!closed) { "手机已关闭连接" }
        val device = request.optString("device")
        require(request.optInt("v") == 1 && deviceIdPattern.matches(device) &&
            deviceIdPattern.matches(request.optString("id")) && device != installationId) { "连接请求不正确" }
        val body = request.getJSONObject("body")
        val credential = request.optString("secret")
        val action = request.optString("op")
        if (action == "pair") {
            require(!body.has("invitation_token")) { "家庭邀请已停用，请扫描普通连接二维码" }
            val deviceName = body.optString("name").trim()
            require(deviceName.isNotEmpty() && deviceName.toByteArray(Charsets.UTF_8).size <= 500) { "请填写设备名称" }
            val offer = Proposal("pair", device, deviceName, secret())
            synchronized(gate) {
                check(!closed && pending == null) { "手机已有一项待处理申请，请稍后重试" }
                require(expiresAt >= System.currentTimeMillis() / 1000 && nonce.isNotEmpty() &&
                    MessageDigest.isEqual(nonce.toByteArray(), body.optString("nonce").toByteArray())) { "二维码已使用或过期，请刷新重扫" }
                nonce = ""
                pending = offer
            }
            return await(offer, socket)
        }
        val remote = store.phonePeer(device, credential)
        return when (action) {
            "capabilities" -> json("snapshot_versions" to JSONArray(listOf(4,5)), "schema" to 5, "max_frame" to HouseholdSync.MAX_FRAME)
            "pull" -> {
                val version=body.optInt("snapshot_version")
                val snapshot=store.phoneSnapshot(device, credential)
                require(version in 4..5 && snapshot.getInt("version")<=version) { "请升级接收设备后同步新版待办数据" }
                json("snapshot" to snapshot, "source" to name)
            }
            "push" -> {
                val id = transferId(body)
                val snapshot = body.getJSONObject("snapshot")
                require(snapshot.optInt("version") in 4..5) { "请升级应用后同步新版家庭数据" }
                store.phoneReceipt(device, credential, id)?.let {
                    require(it.getString("hash") == HouseholdStore.sha(snapshot.toString())) { "传输编号已用于其他数据" }
                    return it
                }
                val revision = store.revision()
                val info = store.validateSnapshot(snapshot)
                val offer = Proposal("upload", device, remote.getString("name"), credential, id, snapshot, revision, info.getLong("items"))
                synchronized(gate) {
                    check(!closed && pending == null) { "手机已有一项待处理申请，请稍后重试" }
                    pending = offer
                }
                await(offer, socket)
            }
            "status" -> {
                val id = transferId(body)
                val receipt = store.phoneReceipt(device, credential, id)
                if (receipt != null) json("state" to "applied", "result" to receipt)
                else json("state" to synchronized(gate) {
                    if (pending?.device == device && pending?.transferId == id) "pending" else "unknown"
                })
            }
            "unbind" -> store.unbindPhonePeer(device, credential)
            else -> throw IllegalArgumentException("不支持的联动操作")
        }
    }

    private fun transferId(body: JSONObject): String = body.optString("transfer_id").also {
        require(deviceIdPattern.matches(it)) { "传输编号不正确" }
    }

    private fun await(offer: Proposal, socket: SSLSocket): JSONObject {
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(120)
        try {
            socket.soTimeout = 300
            val input = socket.inputStream
            while (offer.done.count != 0L && System.nanoTime() < deadline) {
                // The protocol sends one request per connection. A closed socket
                // or unexpected extra data invalidates an unconfirmed offer.
                val disconnected = try {
                    input.read()
                    true
                } catch (_: SocketTimeoutException) {
                    false
                } catch (_: java.io.IOException) {
                    true
                }
                if (disconnected) {
                    val cancel = synchronized(gate) {
                        if (offer.executing) false
                        else {
                            if (pending === offer) pending = null
                            true
                        }
                    }
                    if (cancel) throw IllegalStateException("对方已断开连接，本次申请未执行")
                    break
                }
            }
            if (offer.done.count != 0L && synchronized(gate) {
                if (offer.executing) true else {
                    if (pending === offer) pending = null
                    false
                }
            }) offer.done.await()
            check(offer.done.count == 0L) { "等待手机确认超时，请重新发起" }
            return offer.result ?: throw IllegalStateException(offer.error ?: "手机未接受本次申请")
        } finally {
            synchronized(gate) { if (pending === offer && !offer.executing) pending = null }
        }
    }

    fun decide(id: String, approve: Boolean): JSONObject {
        val offer = synchronized(gate) {
            val current = pending
            check(!closed && current != null && current.id == id && !current.executing) { "申请已失效，请刷新状态" }
            current.executing = true
            current
        }
        try {
            if (!approve) return json("rejected" to true)
            val result = if (offer.kind == "pair") {
                store.bindPhonePeer(offer.device, offer.credential, offer.name)
                json("computer_id" to installationId, "name" to name, "device_id" to offer.device,
                    "secret" to offer.credential, "host_kind" to "phone", "snapshot_versions" to JSONArray(listOf(4)))
            } else {
                store.applyPhoneSnapshot(offer.device, offer.credential, offer.transferId!!,
                    offer.revision!!, offer.snapshot!!, offer.name)
            }
            offer.result = result
            return json("approved" to true, "applied" to (offer.kind == "upload"))
        } catch (error: Exception) {
            offer.error = error.message ?: "手机未能完成本次联动"
            throw error
        } finally {
            synchronized(gate) {
                if (pending === offer) pending = null
                offer.done.countDown()
            }
        }
    }

    override fun close() {
        synchronized(gate) {
            closed = true
            pending?.takeUnless { it.executing }?.let {
                it.error = "手机已关闭连接，本次申请未执行"
                it.done.countDown()
                pending = null
            }
        }
        listeners.forEach { runCatching { it.close() } }
        sockets.forEach { runCatching { it.close() } }
        workers.shutdown()
        deadlines.shutdownNow()
    }
}
