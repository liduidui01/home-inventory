package app.homeinventory

import org.w3c.dom.Element
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.net.URI
import java.time.LocalDate
import java.util.Locale
import java.util.zip.ZipInputStream
import javax.xml.parsers.DocumentBuilderFactory

/** Reads Excel's cached cell values, without running formulas or following external links. */
internal class HouseholdWorkbook private constructor(private val entries:Map<String,ByteArray>) {
    data class Row(val number:Int,val cells:Map<Int,String>)
    data class Sheet(val name:String,val rows:List<Row>)
    private data class Relationship(val target:String,val type:String,val external:Boolean)
    private val spreadsheetNamespaces=setOf("http://schemas.openxmlformats.org/spreadsheetml/2006/main","http://purl.oclc.org/ooxml/spreadsheetml/main")
    private var rowCount=0
    private var cellCount=0
    private var date1904=false
    private var shared=emptyList<String>()
    private var dateStyles=emptyMap<Int,Boolean>()

    private fun load():List<Sheet>{
        val root=relationships("_rels/.rels").values.filter{it.type.endsWith("/officeDocument")}.singleOrNull()
            ?:throw IllegalArgumentException("文件不是 XLSX 工作簿")
        val path=target("",root)
        val workbook=xml(path,"workbook")
        date1904=workbook.children("workbookPr").firstOrNull()?.getAttribute("date1904") in setOf("1","true")
        val slash=path.lastIndexOf('/')
        val workbookRels=relationships(path.substring(0,slash+1)+"_rels/"+path.substring(slash+1)+".rels")
        workbookRels.values.forEach{rel->
            when {
                rel.type.endsWith("/sharedStrings")->{
                    val strings=xml(target(path,rel),"sst").children("si")
                    require(strings.size<=MAX_CELLS){"XLSX 共享文本数量过多"}
                    shared=strings.map(::textRuns)
                }
                rel.type.endsWith("/styles")->dateStyles=styles(xml(target(path,rel),"styleSheet"))
            }
        }
        val sheets=workbook.children("sheets").flatMap{it.children("sheet")}
        require(sheets.size in 1..100){"XLSX 工作表数量不正确"}
        return sheets.map{sheet->
            val id=listOf("http://schemas.openxmlformats.org/officeDocument/2006/relationships","http://purl.oclc.org/ooxml/officeDocument/relationships")
                .firstNotNullOfOrNull{sheet.getAttributeNS(it,"id").takeIf(String::isNotEmpty)}
            val rel=workbookRels[id]
            require(rel!=null&&rel.type.endsWith("/worksheet")){"XLSX 包含无法读取的工作表"}
            Sheet(sheet.getAttribute("name"),readSheet(xml(target(path,rel),"worksheet")))
        }
    }

    private fun relationships(path:String):Map<String,Relationship>{
        val result=linkedMapOf<String,Relationship>()
        for(node in xml(path,"Relationships").children("Relationship")){
            val id=node.getAttribute("Id")
            require(id.isNotEmpty()&&id !in result){"XLSX 关联标识不正确"}
            result[id]=Relationship(node.getAttribute("Target"),node.getAttribute("Type"),node.getAttribute("TargetMode")=="External")
        }
        return result
    }

    private fun target(base:String,rel:Relationship):String{
        require(!rel.external&&rel.target.isNotEmpty()&&!Regex("""[?#:\\]|%2f|%5c""",RegexOption.IGNORE_CASE).containsMatchIn(rel.target)){"XLSX 包含外部或无效的工作表关联"}
        val parts=if(rel.target.startsWith('/'))mutableListOf() else base.substringBeforeLast('/',"").split('/').filter{it.isNotEmpty()}.toMutableList()
        for(piece in URI(rel.target).path.split('/')){
            when(piece){
                "", "."->Unit
                ".."->{require(parts.isNotEmpty()){"XLSX 路径超出工作簿"};parts.removeAt(parts.lastIndex)}
                else->parts+=piece
            }
        }
        return parts.joinToString("/")
    }

    private fun xml(path:String,root:String):Element{
        val data=entries[path]?:throw IllegalArgumentException("XLSX 缺少必要的内部文件")
        val text=data.toString(Charsets.UTF_8)
        require('\u0000' !in text&&!Regex("""<!\s*(?:DOCTYPE|ENTITY)\b""",RegexOption.IGNORE_CASE).containsMatchIn(text)){"XLSX 包含不支持的 XML 声明"}
        val builder=DocumentBuilderFactory.newInstance().apply{isNamespaceAware=true;isExpandEntityReferences=false}.newDocumentBuilder()
        builder.setEntityResolver{_,_->org.xml.sax.InputSource(java.io.StringReader(""))}
        val element=builder.parse(ByteArrayInputStream(data)).documentElement
        require(element.localName==root&&(root!="worksheet"||element.namespaceURI in spreadsheetNamespaces)){"XLSX 内部 XML 格式不正确"}
        return element
    }

    private fun Element.children(name:String):List<Element> {
        val result=mutableListOf<Element>()
        var child=firstChild
        while(child!=null){
            if(child is Element&&child.localName==name)result+=child
            child=child.nextSibling
        }
        return result
    }

    private fun textRuns(element:Element)=(element.children("t")+element.children("r").flatMap{it.children("t")}).joinToString(""){it.textContent}

    private fun styles(root:Element):Map<Int,Boolean>{
        val formats=root.children("numFmts").flatMap{it.children("numFmt")}.associate{it.getAttribute("numFmtId") to it.getAttribute("formatCode")}
        val xfs=root.children("cellXfs").flatMap{it.children("xf")}
        require(xfs.size<=10_000){"XLSX 单元格样式过多"}
        val results=mutableMapOf<Int,Boolean>()
        for((index,xf) in xfs.withIndex()){
            val id=xf.getAttribute("numFmtId")
            val custom=formats[id]
            if(custom!=null){
                val code=custom.replace(Regex(""""(?:[^"]|"")*"|\\.|_[^\r\n]|\*[^\r\n]"""),"")
                    .replace(Regex("""\[(?![hms]+\])[^\]]*\]""",RegexOption.IGNORE_CASE),"").lowercase(Locale.ROOT)
                if(Regex("[ymdhs]").containsMatchIn(code))results[index]=Regex("""[hs]|\[m+\]""").containsMatchIn(code)
            }else{
                val number=id.toIntOrNull()?:continue
                if(number in 14..22||number in 27..36||number in 45..47||number in 50..58)
                    results[index]=number in setOf(18,19,20,21,22,32,33,45,46,47,55,56,58)
            }
        }
        return results
    }

    private fun readSheet(root:Element):List<Row>{
        var previous=0
        val rows=linkedMapOf<Int,MutableMap<Int,String>>()
        for(row in root.children("sheetData").flatMap{it.children("row")}){
            require(++rowCount<=100_000){"XLSX 行数过多，请拆分文件"}
            val number=if(row.hasAttribute("r"))row.getAttribute("r").toIntOrNull()?:0 else previous+1
            require(number>previous&&number<=1_048_576){"XLSX 工作表行号重复或顺序不正确"}
            previous=number
            val values=linkedMapOf<Int,String>()
            var column=-1
            for(cell in row.children("c")){
                require(++cellCount<=MAX_CELLS){"XLSX 单元格过多，请拆分文件"}
                val next=if(cell.hasAttribute("r")){
                    val ref=Regex("^([A-Z]{1,3})([1-9][0-9]*)$").matchEntire(cell.getAttribute("r"))
                    require(ref!=null&&ref.groupValues[2].toIntOrNull()==number){"XLSX 单元格位置不正确"}
                    column(ref.groupValues[1])
                }else column+1
                require(next>column&&next<16_384){"XLSX 单元格列号重复或超出范围"}
                column=next
                values[next]=cellValue(cell)
            }
            rows[number]=values
        }
        expandMerges(rows,root.children("mergeCells").flatMap{it.children("mergeCell")})
        return rows.map{(number,cells)->Row(number,cells.toSortedMap())}
    }

    private fun expandMerges(rows:Map<Int,MutableMap<Int,String>>,merges:List<Element>){
        require(merges.size<=10_000){"XLSX 合并单元格过多"}
        val occupied=hashSetOf<Long>()
        var area=0L
        for(merge in merges){
            val range=Regex("^([A-Z]{1,3})([1-9][0-9]{0,6})(?::([A-Z]{1,3})([1-9][0-9]{0,6}))?$").matchEntire(merge.getAttribute("ref"))
                ?:throw IllegalArgumentException("XLSX 合并单元格范围不正确")
            val left=column(range.groupValues[1])
            val top=range.groupValues[2].toInt()
            val right=range.groupValues[3].takeIf{it.isNotEmpty()}?.let(::column)?:left
            val bottom=range.groupValues[4].toIntOrNull()?:top
            require(right>=left&&right<16_384&&bottom in top..1_048_576){"XLSX 合并单元格范围超出限制"}
            area+=(right-left+1L)*(bottom-top+1L)
            require(area<=MAX_CELLS){"XLSX 合并单元格范围过大"}
            val anchor=rows[top]?.get(left).orEmpty()
            for(number in top..bottom)for(col in left..right){
                require(occupied.add(number*16_384L+col)){"XLSX 合并单元格范围重叠"}
                val cells=rows[number]
                if(anchor.isEmpty()||cells==null)continue
                val old=cells[col].orEmpty()
                require(old.isEmpty()||old==anchor){"XLSX 合并单元格包含冲突数据"}
                if(col !in cells)require(++cellCount<=MAX_CELLS){"XLSX 单元格过多"}
                cells[col]=anchor
            }
        }
    }

    private fun column(letters:String)=letters.fold(0){result,letter->result*26+(letter-'A'+1)}-1
    private fun cellValue(cell:Element):String{
        val type=cell.getAttribute("t")
        if(type=="inlineStr")return cell.children("is").firstOrNull()?.let(::textRuns).orEmpty()
        val value=cell.children("v").firstOrNull()?.textContent.orEmpty()
        if(value.isEmpty())return ""
        if(type=="s")return shared.getOrNull(value.toIntOrNull()?:-1)?:throw IllegalArgumentException("XLSX 共享文本编号不正确")
        if(type=="e")throw IllegalArgumentException("XLSX 工作表包含错误单元格")
        val timed=dateStyles[cell.getAttribute("s").toIntOrNull()]
        if((type.isEmpty()||type=="n")&&timed!=null){
            val serial=value.toDoubleOrNull()
            if(serial!=null&&serial>=0&&serial<=2_958_465){
                val days=kotlin.math.floor(serial).toLong()
                val date=LocalDate.of(if(date1904)1904 else 1899,if(date1904)1 else 12,if(date1904)1 else if(days<60)31 else 30).plusDays(days)
                val second=kotlin.math.round((serial-days)*86_400).toInt()
                return if(timed)date.atStartOfDay().plusSeconds(second.toLong()).format(java.time.format.DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")) else date.toString()
            }
        }
        return value
    }

    companion object{
        private const val MAX_CELLS=300_000
        fun read(bytes:ByteArray):List<Sheet>{
            val entries=linkedMapOf<String,ByteArray>()
            var total=0L
            ZipInputStream(ByteArrayInputStream(bytes)).use{zip->
                val buffer=ByteArray(8192)
                while(true){
                    val entry=zip.nextEntry?:break
                    val name=entry.name
                    require(name.isNotEmpty()&&name !in entries&&'\u0000' !in name&&'\\' !in name&&!name.startsWith('/')&&name.split('/').none{it=="."||it==".."}){"XLSX 包含无效的内部路径"}
                    require(entries.size<10_000){"XLSX 内部文件数量过多"}
                    val out=ByteArrayOutputStream()
                    var size=0
                    while(true){
                        val count=zip.read(buffer)
                        if(count<0)break
                        total+=count;size+=count
                        require(size<=32*1024*1024&&total<=96L*1024*1024){"XLSX 解压后的内容过大，请拆分文件"}
                        if(name.endsWith(".xml")||name.endsWith(".rels"))out.write(buffer,0,count)
                    }
                    entries[name]=out.toByteArray()
                }
            }
            require(entries.isNotEmpty()){"XLSX 文件损坏，或不是有效的 Excel 工作簿"}
            return HouseholdWorkbook(entries).load()
        }
    }
}
