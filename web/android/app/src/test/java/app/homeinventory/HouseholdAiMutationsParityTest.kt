package app.homeinventory

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode

/** Six actual PHP preview/commit/replay/undo outcomes; dynamic audit fields only are normalized. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdAiMutationsParityTest:HouseholdMutationTestBase() {
    private fun normalized(value:Any?,key:String=""):Any? = when {
        key=="generation"->"0".repeat(32)
        key=="revision"->"1".repeat(64)
        key=="hash"->"2".repeat(64)
        key in setOf("created_at","updated_at","undone_at","archived_at")&&value!=null&&value!==JSONObject.NULL->if(value.toString().contains('T'))"2026-11-07T09:00:00+08:00" else "2026-11-07 09:00:00"
        value is JSONObject->JSONObject().apply{value.keys().forEach{k->put(k,normalized(value.get(k),k))}}
        value is JSONArray->JSONArray(value.values().map{normalized(it)})
        else->value?:JSONObject.NULL
    }
    private fun public(row:JSONObject):JSONObject=clone(row).apply{put("tags",JSONArray(getString("tags_json")));put("custom_values",JSONObject(getString("custom_json")));remove("tags_json");remove("custom_json")}
    @Test fun actualPhpPreviewReceiptAndUndoMatchAndroidSqliteForEveryFixture(){
        val fixture=JSONObject(javaClass.getResourceAsStream("/operations-golden.json")!!.bufferedReader().use{it.readText()})
        assertTrue(fixture.getBoolean("synthetic"))
        fixture.getJSONArray("cases").objects().forEach{case->
            fresh();val ids=seed();val gen=generation();val p=clone(case.getJSONObject("plan")).put("generation",gen);val before=dump()
            val preview=call("/ai/actions/preview","POST",p)
            assertEquals(case.getString("id")+" preview",canonical(case.getJSONObject("preview")),canonical(normalized(preview)))
            assertEquals(before,dump())
            if(preview.getBoolean("can_commit")){
                val id="golden_"+case.getString("id");val body=clone(p).put("request_id",id).put("preview_hash",preview.getString("hash"))
                val receipt=call("/ai/actions/commit","POST",body)
                assertEquals(case.getString("id")+" receipt",canonical(case.getJSONObject("receipt")),canonical(normalized(receipt)))
                val written=dump();assertEquals(canonical(receipt),canonical(call("/ai/actions/commit","POST",body)));assertEquals(written,dump())
                val undone=undo(id,gen)
                assertEquals(case.getString("id")+" undo receipt",canonical(case.getJSONObject("undo")),canonical(normalized(undone)))
                assertEquals(case.getString("id")+" restored rows",canonical(case.getJSONArray("after_undo_items")),canonical(normalized(JSONArray(ids.map{public(item(it))}))))
            }
        }
    }
}
