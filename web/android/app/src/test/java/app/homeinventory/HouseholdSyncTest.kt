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
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.net.InetAddress
import java.security.KeyStore
import java.security.MessageDigest
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLServerSocket
import javax.net.ssl.SSLSocket

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdSyncTest {
    private lateinit var context:Context
    private lateinit var store:HouseholdStore
    private lateinit var vault:MemoryVault
    private lateinit var client:HouseholdSync
    private lateinit var name:String
    private val computer="b".repeat(32)
    private val secret="a".repeat(64)
    private fun obj(vararg fields:Pair<String,Any?>)=HouseholdStore.json(*fields)
    private class MemoryVault:PeerVault {
        private var value=JSONObject()
        @Synchronized override fun read()=JSONObject(value.toString())
        @Synchronized override fun write(data:JSONObject){value=JSONObject(data.toString())}
    }
    @Before fun create(){context=ApplicationProvider.getApplicationContext();name="tls-test-${HouseholdStore.randomId()}.db";store=HouseholdStore(context,name);vault=MemoryVault();client=HouseholdSync(context,store,vault,true)}
    @After fun close(){if(::client.isInitialized)client.close();if(::store.isInitialized)store.close();listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()}}
    private inner class Server(count:Int,val supportV4:Boolean=true,val respond:(JSONObject,SSLSocket)->Unit):AutoCloseable {
        private val executor=Executors.newSingleThreadExecutor()
        private val key=KeyStore.getInstance("PKCS12").apply{File(System.getProperty("household.test.tls")?:error("Synthetic TLS test key was not generated")).inputStream().use{load(it,"synthetic-only".toCharArray())}}
        private val managers=KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply{init(key,"synthetic-only".toCharArray())}
        private val ssl=SSLContext.getInstance("TLS").apply{init(managers.keyManagers,null,null)}
        val socket=(ssl.serverSocketFactory.createServerSocket(0,10,InetAddress.getByName("127.0.0.1")) as SSLServerSocket).apply{enabledProtocols=arrayOf("TLSv1.2");soTimeout=15000}
        val fingerprint=MessageDigest.getInstance("SHA-256").digest(key.getCertificate("synthetic-only").encoded).joinToString(""){"%02x".format(it)}
        val requests=ArrayList<JSONObject>()
        private val task=executor.submit{
            try{var remaining=count;while(remaining>0){(socket.accept() as SSLSocket).use{connection->
                connection.soTimeout=15000;connection.startHandshake()
                val input=DataInputStream(connection.inputStream);val length=input.readInt();require(length in 1..HouseholdSync.MAX_FRAME)
                val bytes=ByteArray(length);input.readFully(bytes);val request=JSONObject(String(bytes,Charsets.UTF_8));synchronized(requests){requests.add(request)}
                if(request.getString("op")=="capabilities"&&supportV4)reply(connection,obj("snapshot_versions" to org.json.JSONArray(listOf(1,2,3,4)),"schema" to 4,"max_frame" to HouseholdSync.MAX_FRAME))
                else{remaining--;respond(request,connection)}
            }}}catch(e:Throwable){e.printStackTrace();throw e}
        }
        fun qr(pin:String=fingerprint)=obj("format" to "home-inventory-pair","version" to 1,"host" to "127.0.0.1","port" to socket.localPort,"computer_id" to computer,"name" to "合成电脑","fingerprint" to pin,"nonce" to "c".repeat(64),"expires_at" to (System.currentTimeMillis()/1000+120)).toString()
        fun finish(){task.get(20,TimeUnit.SECONDS)}
        override fun close(){socket.close();executor.shutdownNow();executor.awaitTermination(5,TimeUnit.SECONDS)}
    }
    private fun reply(socket:SSLSocket,data:JSONObject){val bytes=obj("ok" to true,"data" to data).toString().toByteArray(Charsets.UTF_8);DataOutputStream(socket.outputStream).apply{writeInt(bytes.size);write(bytes);flush()}}
    private fun pairResponse(request:JSONObject)=obj("computer_id" to computer,"name" to "合成电脑","device_id" to request.getString("device"),"secret" to secret,"member_id" to 2,"member_name" to "合成家人")
    private fun pair(server:Server,qr:String=server.qr())=client.execute("pair",obj("qr" to qr,"name" to "合成手机"))

    @Test fun privateAddressesRejectInternetNamesAndAmbiguousLiterals(){
        listOf("192.168.1.2","10.0.0.1","172.16.0.2","172.31.255.254").forEach{assertTrue(HouseholdSync.privateAddress(it))}
        listOf("127.0.0.1","8.8.8.8","172.32.0.1","localhost","192.168.001.1","192.168.0.256","192.168.0.1.attacker.example").forEach{assertFalse(it,HouseholdSync.privateAddress(it))}
    }
    @Test fun correctPinnedTlsPairsDownloadsAndAppliesOnlyAfterConfirmation(){
        store.request("/items","POST",obj("name" to "手机原有物品"))
        val source=store.backup();source.getJSONObject("data").getJSONArray("items").getJSONObject(0).put("name","电脑物品")
        source.getJSONObject("data").getJSONArray("members").put(obj("id" to 2,"name" to "合成家人","invite_token" to JSONObject.NULL,"joined_at" to "2026-01-01 00:00:00"))
        Server(2){request,socket->when(request.getString("op")){"pair"->reply(socket,pairResponse(request));"pull"->{assertEquals(4,request.getJSONObject("body").getInt("snapshot_version"));assertEquals(secret,request.getString("secret"));reply(socket,obj("snapshot" to source,"source" to "合成电脑"))};else->error("unexpected RPC")}}.use{server->
            pair(server);val preview=client.execute("previewDownload",obj("id" to computer))
            assertEquals("手机原有物品",store.state().getJSONArray("items").getJSONObject(0).getString("name"));assertNull(store.recoveryInfo())
            client.execute("applyDownload",obj("id" to preview.getString("id")))
            assertEquals("电脑物品",store.state().getJSONArray("items").getJSONObject(0).getString("name"));assertEquals(2,store.state().getLong("current_member_id"));assertEquals(1,store.recoveryInfo()!!.getInt("items"))
            assertEquals(1,client.execute("status",JSONObject()).getJSONArray("peers").length());assertFalse(store.backup().toString().contains(secret));server.finish()
        }
    }
    @Test fun newerSnapshotsNegotiateAndProtectLegacyReceivers(){
        store.request("/reminders","POST",obj("name" to "未安排的合成待办"))
        assertEquals(5,store.backup().getInt("version"))
        Server(2,false){request,socket->
            if(request.getString("op")=="pair")reply(socket,pairResponse(request))
            else reply(socket,obj("snapshot_versions" to org.json.JSONArray(listOf(4)),"schema" to 4))
        }.use{server->
            pair(server)
            try{client.execute("upload",obj("id" to computer));fail("must protect the old receiver")}
            catch(expected:IllegalArgumentException){assertTrue(expected.message!!.contains("升级"))}
            assertEquals(listOf("pair","capabilities"),server.requests.map{it.getString("op")})
            server.finish()
        }
        Server(3,false){request,socket->when(request.getString("op")){
            "pair"->reply(socket,pairResponse(request))
            "capabilities"->reply(socket,obj("snapshot_versions" to org.json.JSONArray(listOf(4,5)),"schema" to 5))
            "push"->{
                val snapshot=request.getJSONObject("body").getJSONObject("snapshot")
                assertEquals(5,snapshot.getInt("version"))
                assertEquals("",snapshot.getJSONObject("data").getJSONArray("reminders").getJSONObject(0).getString("due_date"))
                reply(socket,obj("applied" to true))
            }
            else->error("unexpected RPC")
        }}.use{server->
            pair(server)
            assertTrue(client.execute("upload",obj("id" to computer)).getBoolean("applied"))
            server.finish()
        }
    }
    @Test fun changedCertificateIsNeverTrustedAndInventoryRemains(){
        val before=store.backup().getJSONObject("data").toString()
        Server(1){_,_->error("mismatched certificate must not receive a request")}.use{server->
            try{pair(server,server.qr("0".repeat(64)));fail("must reject invalid pin")}catch(expected:Exception){assertTrue(expected.message,expected.message?.contains("证书")==true)}
            assertEquals(0,client.execute("status",JSONObject()).getJSONArray("peers").length());assertEquals(before,store.backup().getJSONObject("data").toString());assertNull(store.recoveryInfo())
        }
    }
    @Test fun oversizedFrameNeverReplacesDataOrCreatesRecovery(){
        Server(2){request,socket->if(request.getString("op")=="pair")reply(socket,pairResponse(request)) else DataOutputStream(socket.outputStream).apply{writeInt(HouseholdSync.MAX_FRAME+1);flush()}}.use{server->
            pair(server);val before=store.backup().getJSONObject("data").toString()
            try{client.execute("previewDownload",obj("id" to computer));fail("must reject oversized frame")}catch(expected:Exception){}
            assertEquals(before,store.backup().getJSONObject("data").toString());assertNull(store.recoveryInfo());server.finish()
        }
    }
    @Test fun lostUploadAcknowledgementQueriesReceiptInsteadOfSendingAgain(){
        var transfer=""
        Server(3){request,socket->when(request.getString("op")){
            "pair"->reply(socket,pairResponse(request))
            "push"->{transfer=request.getJSONObject("body").getString("transfer_id");socket.close()}
            "status"->{assertEquals(transfer,request.getJSONObject("body").getString("transfer_id"));reply(socket,obj("state" to "applied","result" to obj("applied" to true,"transfer_id" to transfer)))}
            else->error("unexpected RPC")
        }}.use{server->
            pair(server);assertTrue(client.execute("upload",obj("id" to computer)).getBoolean("applied"));assertEquals("none",client.execute("checkTransfer",obj("id" to computer)).getString("state"));server.finish();assertEquals(1,server.requests.count{it.getString("op")=="push"})
        }
    }
    @Test fun oldComputerIsRejectedBeforeSendingSnapshot(){
        Server(2,false){request,socket->if(request.getString("op")=="pair")reply(socket,pairResponse(request)) else {val bytes=obj("ok" to false,"error" to "未知操作").toString().toByteArray();DataOutputStream(socket.outputStream).apply{writeInt(bytes.size);write(bytes);flush()}}}.use{server->
            pair(server);val before=store.revision()
            try{client.execute("upload",obj("id" to computer));fail("must require upgrade")}catch(expected:Exception){assertTrue(expected.message!!.contains("升级"))}
            assertEquals(before,store.revision());assertEquals(0,server.requests.count{it.getString("op")=="push"});assertNull(store.recoveryInfo());server.finish()
        }
    }
    @Test fun schemaThreeComputerCannotDiscardTypedLists(){
        Server(2,false){request,socket->if(request.getString("op")=="pair")reply(socket,pairResponse(request)) else reply(socket,obj("snapshot_versions" to org.json.JSONArray(listOf(1,2,3)),"schema" to 3))}.use{server->
            pair(server);val before=store.revision()
            try{client.execute("upload",obj("id" to computer));fail("must require schema4")}catch(expected:Exception){assertTrue(expected.message!!.contains("升级"))}
            assertEquals(before,store.revision());assertEquals(0,server.requests.count{it.getString("op")=="push"});assertEquals("none",client.execute("checkTransfer",obj("id" to computer)).getString("state"));server.finish()
        }
    }
    @Test fun revokedIdentityDuringCapabilityCheckKeepsItsSpecificError(){
        val revoked="家庭成员已被移除，设备不能继续同步"
        Server(2,false){request,socket->if(request.getString("op")=="pair")reply(socket,pairResponse(request)) else{val bytes=obj("ok" to false,"error" to revoked).toString().toByteArray();DataOutputStream(socket.outputStream).apply{writeInt(bytes.size);write(bytes);flush()}}}.use{server->
            pair(server);val before=store.revision()
            try{client.execute("upload",obj("id" to computer));fail("must reject revoked identity")}catch(expected:Exception){assertEquals(revoked,expected.message)}
            assertEquals(before,store.revision());assertEquals(0,server.requests.count{it.getString("op")=="push"});assertEquals("none",client.execute("checkTransfer",obj("id" to computer)).getString("state"));server.finish()
        }
    }
    @Test fun unknownUploadIsNotRepeatedAndRequiresExplicitMarkerClear(){
        Server(6){request,socket->when(request.getString("op")){
            "pair"->reply(socket,pairResponse(request))
            "push"->{val bytes=obj("ok" to false,"error" to "电脑已拒绝覆盖").toString().toByteArray();DataOutputStream(socket.outputStream).apply{writeInt(bytes.size);write(bytes);flush()}}
            "status"->reply(socket,obj("state" to "unknown"))
            else->error("unexpected RPC")
        }}.use{server->
            pair(server);try{client.execute("upload",obj("id" to computer));fail("must report rejected upload")}catch(expected:Exception){}
            try{client.execute("upload",obj("id" to computer));fail("must not blindly resend")}catch(expected:Exception){}
            val result=client.execute("checkTransfer",obj("id" to computer));assertEquals("unknown",result.getString("state"));assertTrue(result.getBoolean("can_clear"))
            assertEquals("cleared",client.execute("clearTransfer",obj("id" to computer)).getString("state"));assertEquals("none",client.execute("checkTransfer",obj("id" to computer)).getString("state"));server.finish();assertEquals(1,server.requests.count{it.getString("op")=="push"})
        }
    }
}
