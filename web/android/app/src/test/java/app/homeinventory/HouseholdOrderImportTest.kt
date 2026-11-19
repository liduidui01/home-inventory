package app.homeinventory

import android.content.Context
import android.content.ContextWrapper
import android.util.Base64
import androidx.test.core.app.ApplicationProvider
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[26,36])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class HouseholdOrderImportTest {
    private fun obj(vararg pairs:Pair<String,Any?>)=HouseholdStore.json(*pairs)

    @Test fun settingsAndAssistantShareLocalXlsxImportAndSourceKeys(){
        withStore { store ->
            val input=file("合成.xlsx",workbook())
            val preview=call(store,"/imports/preview",input)
            assertTrue(preview.getBoolean("can_commit"))
            val rows=preview.getJSONArray("records")
            assertEquals(2,rows.length())
            assertEquals("日用品",rows.getJSONObject(0).getString("category"))
            assertEquals("2025-10-01",rows.getJSONObject(1).getString("purchased_date"))
            assertEquals(HouseholdStore.sha("""["order-line-v1","SYNTHETIC-A","洗衣液",""]"""),rows.getJSONObject(0).getString("_source_key"))
            assertEquals(0,call(store,"/state").getJSONArray("items").length())
            assertEquals(2,call(store,"/imports/commit",obj("records" to rows,"hash" to preview.getString("hash"))).getInt("count"))
            val repeated=call(store,"/imports/preview",input.put("assistant_inspect",true))
            assertTrue(repeated.getBoolean("recognized"))
            assertFalse(repeated.getBoolean("can_commit"))
            assertEquals(2,repeated.getJSONObject("summary").getInt("already_imported"))
        }
    }

    @Test fun assistantRejectsStaleApprovalAndJournalPreventsDuplicates(){
        withStore { store ->
            val gen=call(store,"/ai/context").getString("generation")
            fun preview(csv:String)=call(store,"/imports/preview",file("合成.csv",csv.toByteArray()).put("assistant_inspect",true))
            assertFalse(preview("货品名称,采购数量\n合成收纳篮,2").getBoolean("recognized"))
            val bad=preview("名称,数量\n合成收纳篮,-2")
            assertTrue(bad.getBoolean("recognized"))
            assertEquals(2,bad.getJSONArray("errors").getJSONObject(0).getInt("row"))
            fun request():JSONObject {
                val preview=preview("名称,数量\n合成收纳篮,2")
                return obj("records" to preview.getJSONArray("records"),"hash" to preview.getString("hash"),"revision" to preview.getString("revision"),"generation" to gen,"request_id" to "receipt1")
            }
            val stale=request()
            call(store,"/items",obj("name" to "另一个合成物品","quantity" to 1),201)
            assertEquals("AI_PREVIEW_CHANGED",call(store,"/imports/commit",stale,409).getString("code"))
            val body=request()
            val receipt=call(store,"/imports/commit",body)
            assertEquals(1,receipt.getInt("count"))
            assertEquals(receipt.toString(),call(store,"/imports/commit",body).toString())
            assertEquals(receipt.toString(),call(store,"/imports/receipts/receipt1?generation=$gen").toString())
            assertEquals(2,call(store,"/state").getJSONArray("items").length())
            body.put("request_id","closed")
            assertTrue(call(store,"/imports/receipts/closed/cancel",obj("generation" to gen)).getBoolean("cancelled"))
            assertEquals("AI_REQUEST_CANCELLED",call(store,"/imports/commit",body,409).getString("code"))
        }
    }

    private fun withStore(work:(HouseholdStore)->Unit){
        val base=ApplicationProvider.getApplicationContext<Context>()
        val folder=File(base.cacheDir,"order-fixture-"+HouseholdStore.randomId()).apply{mkdirs()}
        val context=object:ContextWrapper(base){override fun getFilesDir():File=folder}
        val store=HouseholdStore(context)
        try{work(store)}finally{store.close();folder.deleteRecursively()}
    }
    private fun file(name:String,content:ByteArray)=obj("files" to JSONArray().put(obj("name" to name,"content_base64" to Base64.encodeToString(content,Base64.NO_WRAP))))
    private fun call(store:HouseholdStore,route:String,input:JSONObject?=null,status:Int=200):JSONObject {
        val result=store.request(route,if(input==null)"GET" else "POST",input?:obj())
        assertEquals(result.toString(),status,result.getInt("status"))
        return JSONObject(result.getString("content"))
    }
    private fun workbook():ByteArray {
        val ns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        val rel="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        fun row(id:Int,vararg strings:String) = "<row r=\"$id\">"+strings.mapIndexed{index,value->
            "<c r=\"${'A'+index}$id\" t=\"inlineStr\"><is><t>$value</t></is></c>"
        }.joinToString("")+"</row>"
        val output=ByteArrayOutputStream()
        ZipOutputStream(output).use{zip->
            mapOf(
                "_rels/.rels" to """<Relationships><Relationship Id="rId1" Type="$rel/officeDocument" Target="xl/workbook.xml"/></Relationships>""",
                "xl/workbook.xml" to """<workbook xmlns="$ns" xmlns:r="$rel"><sheets><sheet name="合成订单" sheetId="1" r:id="rId1"/></sheets></workbook>""",
                "xl/_rels/workbook.xml.rels" to """<Relationships><Relationship Id="rId1" Type="$rel/worksheet" Target="worksheets/sheet1.xml"/></Relationships>""",
                "xl/worksheets/sheet1.xml" to ("""<worksheet xmlns="$ns"><sheetData>"""+row(1,"订单号","购买日期","商品名称","商品数量")+
                    row(2,"SYNTHETIC-A","2025-10-01","洗衣液","2")+row(3,"","","背心","1")+
                    """</sheetData><mergeCells><mergeCell ref="A2:A3"/><mergeCell ref="B2:B3"/></mergeCells></worksheet>""")
            ).forEach{(name,text)->zip.putNextEntry(ZipEntry(name));zip.write(text.toByteArray());zip.closeEntry()}
        }
        return output.toByteArray()
    }
}
