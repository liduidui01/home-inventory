package app.homeinventory

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.security.KeyStore

/** Real-device checks always use disposable names; never the installed family's database. */
@RunWith(AndroidJUnit4::class)
class HouseholdInstrumentedTest {
    @Test fun actualSQLitePreservesDataOnFailedAndRepeatedOverwrite(){
        val context=ApplicationProvider.getApplicationContext<Context>();val name="instrumented-${HouseholdStore.randomId()}.db"
        try{HouseholdStore(context,name).use{store->
            assertEquals(201,store.request("/items","POST",HouseholdStore.json("name" to "合成真机物品")).getInt("status"))
            val before=store.backup().getJSONObject("data").toString();val revision=store.revision();val incoming=store.backup();incoming.getJSONObject("data").getJSONArray("items").getJSONObject(0).put("name","合成电脑物品")
            val id=HouseholdStore.randomId();store.applySnapshot(id,revision,incoming,"合成电脑");val point=store.recoveryInfo()!!.toString();store.applySnapshot(id,revision,incoming,"合成电脑");assertEquals(point,store.recoveryInfo()!!.toString())
            val bad=store.backup();bad.getJSONObject("data").getJSONArray("items").getJSONObject(0).put("updated_by",9999)
            try{store.applySnapshot(HouseholdStore.randomId(),store.revision(),bad,"合成电脑");fail("must reject invalid relationships")}catch(expected:Exception){}
            assertEquals(point,store.recoveryInfo()!!.toString());store.undoSnapshot(store.revision());assertEquals(before,store.backup().getJSONObject("data").toString());assertNull(store.recoveryInfo())
        }}finally{listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()}}
    }
    @Test fun actualKeystoreEncryptsPersistentCredentials(){
        val context=ApplicationProvider.getApplicationContext<Context>();val name="test-${HouseholdStore.randomId()}";val alias="app.homeinventory.device-links.v1.$name"
        try{
            val vault=EncryptedPeerVault(context,name);val value=HouseholdStore.json("secret" to "synthetic-secret-never-user-data");vault.write(value)
            assertFalse(context.getSharedPreferences(name,Context.MODE_PRIVATE).getString("encrypted","")!!.contains("synthetic-secret"))
            assertEquals(value.toString(),EncryptedPeerVault(context,name).read().toString())
        }finally{context.deleteSharedPreferences(name);KeyStore.getInstance("AndroidKeyStore").apply{load(null);if(containsAlias(alias))deleteEntry(alias)}}
    }
    @Test fun nativeMemberCannotBecomeManager(){
        val context=ApplicationProvider.getApplicationContext<Context>();val name="permission-test-${HouseholdStore.randomId()}.db"
        try{HouseholdStore(context,name).use{store->assertFalse(store.state().getBoolean("can_manage_members"));assertEquals(403,store.request("/family/switch","POST",HouseholdStore.json("member_id" to 1,"owner" to true)).getInt("status"));assertEquals(403,store.request("/family/invite","POST",HouseholdStore.json("name" to "越权邀请")).getInt("status"))}}
        finally{listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()}}
    }
}
