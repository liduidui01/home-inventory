package app.homeinventory

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode
import java.io.File
import java.io.DataOutputStream
import java.security.KeyStore
import java.security.MessageDigest
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import app.homeinventory.HouseholdStore.Companion.json

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdPhoneHostTest {
    private lateinit var context: Context
    private lateinit var hostStore: HouseholdStore
    private lateinit var clientStore: HouseholdStore
    private lateinit var host: HouseholdSync
    private lateinit var client: HouseholdSync
    private lateinit var clientTls: SSLContext
    private val clientVault = MemoryVault()
    private val worker = Executors.newSingleThreadExecutor()
    private val names = List(2) { "phone-test-${HouseholdStore.randomId()}.db" }

    private class MemoryVault : PeerVault {
        private var data = "{}"
        @Synchronized override fun read() = JSONObject(data)
        @Synchronized override fun write(data: JSONObject) { this.data = data.toString() }
    }
    @Before fun setup() {
        context = ApplicationProvider.getApplicationContext()
        hostStore = HouseholdStore(context,names[0])
        clientStore = HouseholdStore(context,names[1])
        val password = "synthetic-only".toCharArray()
        val keys = KeyStore.getInstance("PKCS12").apply {
            File(requireNotNull(System.getProperty("household.test.tls"))).inputStream().use { load(it,password) }
        }
        val managers = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply { init(keys,password) }
        val ssl = SSLContext.getInstance("TLS").apply { init(managers.keyManagers,null,null) }
        val trust = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply { init(keys) }
        clientTls = SSLContext.getInstance("TLS").apply { init(null,trust.trustManagers,null) }
        val pin = MessageDigest.getInstance("SHA-256").digest(keys.getCertificate("synthetic-only").encoded)
            .joinToString("") { "%02x".format(it) }
        host = HouseholdSync(context,hostStore,MemoryVault(),true,{PhoneTls(ssl,pin)},{listOf("127.0.0.1")})
        client = HouseholdSync(context,clientStore,clientVault,true)
        host.execute("start",json("name" to "合成手机甲"))
    }
    @After fun teardown() {
        host.close()
        client.close()
        worker.shutdownNow()
        worker.awaitTermination(5,TimeUnit.SECONDS)
        hostStore.close()
        clientStore.close()
        names.forEach { name -> listOf(name,"$name-journal","$name-wal","$name-shm").forEach { File(context.filesDir,it).delete() } }
    }

    private fun status() = host.execute("status",JSONObject())
    private fun awaitOffer(kind:String):JSONObject {
        val end = System.nanoTime() + TimeUnit.SECONDS.toNanos(10)
        while (System.nanoTime() < end) {
            status().getJSONArray("pending").optJSONObject(0)?.let {
                assertEquals(kind,it.getString("kind"))
                return it
            }
            Thread.sleep(20)
        }
        error("No phone offer arrived")
    }
    private fun seed(store:HouseholdStore,name:String) {
        assertEquals(201,store.request("/items","POST",json("name" to name)).getInt("status"))
    }
    private fun item(store:HouseholdStore) = store.state().getJSONArray("items").getJSONObject(0).getString("name")
    private fun pair():String {
        val qr = status().getString("qr")
        val request = worker.submit<JSONObject> { client.execute("pair",json("qr" to qr,"name" to "合成手机乙")) }
        val offer = awaitOffer("pair")
        assertEquals(0,status().getJSONArray("incoming").length())
        host.execute("approve",json("id" to offer.getString("id")))
        return request.get(10,TimeUnit.SECONDS).getString("id")
    }

    @Test fun phonesTransferBothDirectionsAndEachReceiverCanUndo() {
        seed(hostStore,"甲的物品")
        seed(clientStore,"乙的物品")
        val id = pair()
        assertEquals(1,clientStore.state().getInt("current_member_id"))
        assertEquals(1,hostStore.state().getJSONArray("members").length())
        val preview = client.execute("previewDownload",json("id" to id))
        assertEquals("乙的物品",item(clientStore))
        assertNull(clientStore.recoveryInfo())
        client.execute("applyDownload",json("id" to preview.getString("id")))
        assertEquals("甲的物品",item(clientStore))
        client.execute("undo",json("expected_revision" to clientStore.revision()))
        assertEquals("乙的物品",item(clientStore))
        assertNull(clientStore.recoveryInfo())
        val send = worker.submit<JSONObject> { client.execute("upload",json("id" to id)) }
        val offer = awaitOffer("upload")
        assertEquals(1,offer.getInt("items"))
        assertEquals("甲的物品",item(hostStore))
        assertNull(hostStore.recoveryInfo())
        assertTrue(host.execute("approve",json("id" to offer.getString("id"))).getBoolean("applied"))
        assertTrue(send.get(10,TimeUnit.SECONDS).getBoolean("applied"))
        assertEquals("乙的物品",item(hostStore))
        assertEquals("合成手机乙",hostStore.recoveryInfo()!!.getString("source"))
        host.execute("undo",json("expected_revision" to hostStore.revision()))
        assertEquals("甲的物品",item(hostStore))
        assertNull(hostStore.recoveryInfo())
        assertEquals(1,status().getJSONArray("incoming").length())
        assertFalse(hostStore.backup().getJSONObject("data").has("local_state"))
    }

    @Test fun staleOrRevokedUploadCannotReplaceDataOrRecoveryPoint() {
        seed(hostStore,"甲的库存")
        seed(clientStore,"乙的库存")
        val id = pair()
        val send = worker.submit<JSONObject> { client.execute("upload",json("id" to id)) }
        val offer = awaitOffer("upload")
        seed(hostStore,"确认前新增")
        val before = hostStore.revision()
        assertThrows(IllegalArgumentException::class.java) { host.execute("approve",json("id" to offer.getString("id"))) }
        assertThrows(ExecutionException::class.java) { send.get(10,TimeUnit.SECONDS) }
        assertEquals(before,hostStore.revision())
        assertNull(hostStore.recoveryInfo())
        client.execute("clearTransfer", json("id" to id))
        val retry = worker.submit<JSONObject> { client.execute("upload",json("id" to id)) }
        val next = awaitOffer("upload")
        host.execute("unbindIncoming",json("id" to status().getJSONArray("incoming").getJSONObject(0).getString("id")))
        assertThrows(IllegalArgumentException::class.java) { host.execute("approve",json("id" to next.getString("id"))) }
        assertThrows(ExecutionException::class.java) { retry.get(10,TimeUnit.SECONDS) }
        assertEquals(before,hostStore.revision())
        assertNull(hostStore.recoveryInfo())
    }

    @Test fun pausingDropsUnapprovedPairAndOldQrCannotBeReused() {
        val qr = status().getString("qr")
        val first = worker.submit<JSONObject> { client.execute("pair",json("qr" to qr,"name" to "合成手机乙")) }
        awaitOffer("pair")
        host.foreground(false)
        assertThrows(ExecutionException::class.java) { first.get(10,TimeUnit.SECONDS) }
        assertFalse(status().getBoolean("enabled"))
        assertEquals(0,status().getJSONArray("incoming").length())
        assertThrows(IllegalStateException::class.java) { host.execute("start", json("name" to "甲")) }
        host.foreground(true)
        host.execute("start",json("name" to "甲"))
        val current = JSONObject(status().getString("qr"))
        current.put("nonce",JSONObject(qr).getString("nonce"))
        assertThrows(java.io.IOException::class.java) { client.execute("pair",json("qr" to current.toString(),"name" to "乙")) }
        assertEquals(0,status().getJSONArray("pending").length())
    }

    @Test fun senderDisconnectCancelsAnUnapprovedUpload() {
        seed(hostStore,"原来的库存")
        seed(clientStore,"对方的库存")
        pair()
        val credential = status().getJSONArray("incoming").getJSONObject(0).getString("id")
        val peer = clientVault.read().getJSONObject("peers").let { it.getJSONObject(it.keys().next()) }
        val frame = json("v" to 1, "op" to "push", "id" to HouseholdStore.randomId(),
            "device" to credential, "secret" to peer.getString("secret"),
            "body" to json("transfer_id" to HouseholdStore.randomId(), "snapshot" to clientStore.syncBackup()))
            .toString().toByteArray(Charsets.UTF_8)
        val offer = clientTls.socketFactory.createSocket("127.0.0.1", peer.getInt("port")).use { socket ->
            DataOutputStream(socket.getOutputStream()).apply { writeInt(frame.size); write(frame); flush() }
            awaitOffer("upload")
        }
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5)
        while(status().getJSONArray("pending").length()>0 && System.nanoTime()<deadline)Thread.sleep(20)
        assertEquals(0,status().getJSONArray("pending").length())
        assertThrows(IllegalStateException::class.java) { host.execute("approve",json("id" to offer.getString("id"))) }
        assertEquals("原来的库存",item(hostStore))
        assertNull(hostStore.recoveryInfo())
    }
}
