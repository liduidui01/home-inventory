package app.homeinventory

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** Real SQLite checks never open the default database or any AI signing/key alias. */
@RunWith(AndroidJUnit4::class)
class HouseholdAiActionsInstrumentedTest {
    private fun obj(vararg pairs:Pair<String,Any?>)=HouseholdStore.json(*pairs)
    private fun call(store:HouseholdStore,path:String,method:String="GET",body:JSONObject=obj(),status:Int=200):JSONObject {
        val result=store.request(path,method,body);assertEquals(result.toString(),status,result.getInt("status"));return JSONObject(result.getString("content"))
    }
    private fun document(vararg names:String)=obj("format" to "household-import","version" to 1,"metadata" to JSONArray(),
        "items" to JSONArray(names.map{obj("name" to it,"quantity" to 5,"unit" to "个","category" to "食品")}))
    private fun prepared(store:HouseholdStore,id:String,doc:JSONObject=document("合成仪器橘子")):JSONObject {
        val body=obj("generation" to call(store,"/ai/context").getString("generation"),"mode" to "daily","document" to doc)
        val hash=call(store,"/ai/actions/preview","POST",body).getString("hash")
        return body.put("request_id",id).put("preview_hash",hash)
    }
    private fun data(store:HouseholdStore)=HouseholdImport.canonical(store.backup().getJSONObject("data"))
    private fun owned(block:(Context,String)->Unit){
        val context=ApplicationProvider.getApplicationContext<Context>();val name="ai-action-instrumented-${HouseholdStore.randomId()}.db"
        try{block(context,name)}finally{listOf(name,"$name-journal","$name-wal","$name-shm").forEach{File(context.filesDir,it).delete()}}
    }
    @Test fun actualSqlitePersistsDeduplicationAndAUniqueUndoAcrossReopening()=owned{context,name->
        lateinit var body:JSONObject;lateinit var first:JSONObject
        HouseholdStore(context,name).use{store->
            val numeric=document("合成仪器橘子")
            numeric.getJSONArray("items").getJSONObject(0).put("price",100000000000000000L)
            body=prepared(store,"instrument_first",numeric);first=call(store,"/ai/actions/commit","POST",body)
            assertEquals(5.0,first.getJSONObject("summary").getDouble("total_quantity"),0.0)
            assertTrue("a large SQL REAL must retain its undo eligibility",first.getBoolean("can_undo"))
            assertFalse(store.state().getBoolean("can_manage_members"))
            assertFalse(store.backup().toString().contains("instrument_first"))
        }
        HouseholdStore(context,name).use{store->
            val replay=call(store,"/ai/actions/commit","POST",JSONObject(body.toString()))
            assertEquals(HouseholdImport.canonical(first),HouseholdImport.canonical(replay));assertEquals(1,store.state().getJSONArray("items").length())
            assertTrue(replay.getBoolean("can_undo"));assertEquals(1e17,replay.getJSONArray("items").getJSONObject(0).getDouble("price"),0.0)
            val next=prepared(store,"instrument_second");call(store,"/ai/actions/commit","POST",next)
            assertEquals(2,store.state().getJSONArray("items").length())
            val generation=next.getString("generation")
            assertEquals("AI_NOT_LATEST",call(store,"/ai/actions/instrument_first/undo","POST",obj("generation" to generation),409).getString("code"))
            val undone=call(store,"/ai/actions/instrument_second/undo","POST",obj("generation" to generation))
            assertEquals("undone",undone.getString("status"));assertEquals(1,store.state().getJSONArray("items").length())
            assertEquals("undone",call(store,"/ai/actions/instrument_second/undo","POST",obj("generation" to generation)).getString("status"))
        }
    }
    @Test fun actualSqliteRollsBackLateWritesAndInvalidatesActionsOnlyOnSuccessfulRestore()=owned{context,name->
        HouseholdStore(context,name).use{store->
            val original=store.backup();call(store,"/ai/actions/commit","POST",prepared(store,"prior"))
            val late=prepared(store,"late",document("合成第一条","合成后续失败"));val before=data(store)
            store.exec("CREATE TRIGGER synthetic_ai_failure BEFORE INSERT ON item_history WHEN NEW.item_id IN (SELECT id FROM items WHERE name='合成后续失败') BEGIN SELECT RAISE(ABORT,'synthetic AI write failure'); END")
            call(store,"/ai/actions/commit","POST",late,422);assertEquals(before,data(store))
            assertTrue(call(store,"/ai/actions/prior").getBoolean("can_undo"));assertEquals("AI_ACTION_NOT_FOUND",call(store,"/ai/actions/late",status=404).getString("code"))
            store.exec("DROP TRIGGER synthetic_ai_failure")
            val old=late.getString("generation");store.restore(original)
            assertNotEquals(old,call(store,"/ai/context").getString("generation"))
            val restored=data(store)
            assertEquals("AI_STALE_GENERATION",call(store,"/ai/actions/prior/undo","POST",obj("generation" to old),409).getString("code"))
            assertEquals(restored,data(store));assertEquals(0,store.state().getJSONArray("items").length())
        }
    }
}
