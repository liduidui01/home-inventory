package app.homeinventory

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode
import java.io.File

/** Same inputs and hashes as actual PHP; no real model or household data. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdAiParityTest {
    private val context:Context get()=ApplicationProvider.getApplicationContext()
    private val names=mutableListOf<String>()
    @After fun clean(){names.forEach{name->listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()}}}
    private fun call(store:HouseholdStore,path:String,method:String="GET",body:JSONObject=JSONObject(),status:Int=200):JSONObject {
        val response=store.request(path,method,body)
        assertEquals(response.toString(),status,response.getInt("status"))
        return JSONObject(response.getString("content"))
    }
    private fun fixture()=JSONObject(javaClass.getResourceAsStream("/fixtures/v170-ai-parity.json")!!.bufferedReader().use{it.readText()})
    private fun equal(label:String,expected:Any?,actual:Any?){assertEquals(label,HouseholdImport.canonical(expected),HouseholdImport.canonical(actual))}
    @Test fun phpAndAndroidProduceTheSameAiPreviewAndReceipt(){
        val fixture=fixture();val generation=fixture.getString("generation")
        fixture.getJSONArray("cases").objects().forEach{case->
            val label=case.getString("id");val name="ai-parity-${HouseholdStore.randomId()}.db";names.add(name)
            HouseholdStore(context,name).use{store->
                store.exec("INSERT INTO local_state(key,value) VALUES('ai:generation',?)",generation)
                case.optJSONArray("setup")?.objects()?.forEach{call(store,"/metadata","POST",it,201)}
                val document=case.getJSONObject("document")
                if(case.optBoolean("file_duplicate",false)){
                    val preview=call(store,"/household-import/preview","POST",HouseholdStore.json("document" to document))
                    call(store,"/household-import/commit","POST",HouseholdStore.json("document" to document,"hash" to preview.getString("hash")))
                }
                val body=HouseholdStore.json("generation" to generation,"mode" to case.getString("mode"),"document" to document)
                val before=HouseholdImport.canonical(store.backup().getJSONObject("data"))
                val preview=call(store,"/ai/actions/preview","POST",body)
                assertEquals(label,before,HouseholdImport.canonical(store.backup().getJSONObject("data")))
                val expected=case.getJSONObject("expected")
                for(key in listOf("records","summary"))equal("$label $key",expected.get(key),preview.get(key))
                assertEquals("$label source_hash",expected.getString("source_hash"),preview.getString("source_hash"))
                assertEquals("$label preview hash",expected.getString("hash"),preview.getString("hash"))
                assertFalse(label,preview.getBoolean("duplicate"));assertTrue(label,preview.getBoolean("can_commit"))
                val warnings=JSONArray(preview.getJSONArray("warnings").objects().map{w->HouseholdStore.json("section" to w.getString("section"),"row" to w.getInt("row"),"field" to w.getString("field"))})
                equal("$label warning positions",expected.getJSONArray("warnings"),warnings)
                val wireBody=JSONObject(body.toString())
                assertEquals("$label AI input changes through the JSON wire",HouseholdImport.aiCanonical(body),HouseholdImport.aiCanonical(wireBody))
                val committed=store.request("/ai/actions/commit","POST",wireBody.put("request_id","parity_$label").put("preview_hash",preview.getString("hash")))
                assertEquals("$label commit: $committed",200,committed.getInt("status"))
                val receipt=JSONObject(committed.getString("content"))
                receipt.getJSONArray("items").objects().forEach{it.remove("created_at");it.remove("updated_at")}
                val expectedReceipt=expected.getJSONObject("receipt");val subset=JSONObject()
                expectedReceipt.keys().forEach{key->subset.put(key,receipt.get(key))}
                equal("$label receipt",expectedReceipt,subset)
                val id=receipt.getString("request_id")
                val queried=call(store,"/ai/actions/$id?generation=$generation")
                assertTrue(label,queried.getBoolean("can_undo"))
                val undone=call(store,"/ai/actions/$id/undo","POST",HouseholdStore.json("generation" to generation))
                assertEquals(label,"undone",undone.getString("status"));assertFalse(label,undone.getBoolean("can_undo"))
            }
        }
    }
    @Test fun appendRecordsIncludesImplicitMetadataWithoutFileDedupState(){
        val name="ai-append-${HouseholdStore.randomId()}.db";names.add(name)
        HouseholdStore(context,name).use{store->
            val document=HouseholdStore.json("format" to "household-import","version" to 1,"metadata" to JSONArray().put(HouseholdStore.json("kind" to "location","value" to "显式位置")),"items" to JSONArray().put(HouseholdStore.json("name" to "合成物品","quantity" to 1,"category" to "食品","location" to "隐式位置","brand" to "隐式品牌","tags" to JSONArray(listOf("隐式标签")))))
            val preview=HouseholdImport(store).preview(HouseholdStore.json("document" to document))
            val result=HouseholdImport(store).appendRecords(preview.getJSONObject("records"))
            assertEquals(1,result.getJSONArray("item_ids").length());assertEquals(4,result.getJSONArray("metadata_ids").length())
            assertEquals(0,store.query("SELECT hash FROM import_batches").length())
        }
    }
}
