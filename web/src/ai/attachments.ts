import {api} from '../store'
import {isAndroid,readNativePdf} from '../platform'
import type {AiImportDocument} from './types'

type Row=Record<string,unknown>
interface Issue {row:number;sheet?:string;message:string}
interface ImportPreview {
 records:Row[]|{items:Row[]}; errors:Issue[];warnings:Issue[];hash:string;revision:string;can_commit:boolean
 duplicate?:boolean;recognized?:boolean;extraction_text?:string|null
 summary?:{items?:number;metadata?:number;reminders?:number;lists?:number;already_imported?:number;duplicates?:number}
}
export interface AttachmentReceipt {request_id:string;generation:string;count:number;skipped?:number|boolean;summary?:ImportPreview['summary']}
export type PreparedAttachment =
 | {kind:'table'|'household';name:string;preview:ImportPreview;document?:AiImportDocument}
 | {kind:'extract';name:string;text:string;images:string[]}
const MAX_FILE=8*1024*1024
const MAX_TEXT=60_000
export const attachmentAccept='.xlsx,.csv,.json,.pdf,.txt,.md,.png,.jpg,.jpeg,.webp,.gif,.bmp,image/*'

export async function encodeImportFile(file:File) {
 const bytes=new Uint8Array(await file.arrayBuffer())
 const chunks:string[]=[]
 for(let offset=0;offset<bytes.length;offset+=8192)chunks.push(String.fromCharCode(...bytes.subarray(offset,offset+8192)))
 return {name:file.name,content_base64:btoa(chunks.join(''))}
}

function imageForModel(file:File):Promise<string> {
 return new Promise((resolve,reject)=>{
  const url=URL.createObjectURL(file),image=new Image()
  const readError=()=>reject(new Error('无法打开这张图片，可另存为 JPEG 或 PNG 后再试。'))
  image.onerror=()=>{URL.revokeObjectURL(url);readError()}
  image.onload=()=>{
   URL.revokeObjectURL(url)
   try{
    const scale=Math.min(1,1600/Math.max(image.naturalWidth,image.naturalHeight)),canvas=document.createElement('canvas')
    canvas.width=Math.max(1,Math.round(image.naturalWidth*scale));canvas.height=Math.max(1,Math.round(image.naturalHeight*scale))
    const context=canvas.getContext('2d')
    if(!context){readError();return}
    context.fillStyle='#fff';context.fillRect(0,0,canvas.width,canvas.height)
    context.drawImage(image,0,0,canvas.width,canvas.height)
    resolve(canvas.toDataURL('image/jpeg',.86))
   }catch{readError()}
  }
  image.src=url
 })
}

export function attachmentRows(file:PreparedAttachment):Row[] {
 if(file.kind==='extract')return []
 const records=file.preview.records
 return Array.isArray(records)?records.filter(row=>!row._already_imported&&!row._duplicate_in_batch):records.items
}
export function attachmentProblem(file:PreparedAttachment):string {
 if(file.kind==='extract')return ''
 if(file.preview.errors.length)return file.preview.errors.slice(0,5).map(issue=>[issue.sheet,issue.row>0?'第 '+issue.row+' 行':'',issue.message].filter(Boolean).join(' · ')).join('；')
 if(!file.preview.can_commit)return file.preview.duplicate||file.preview.summary?.already_imported?'这份文件里的记录已导入。':'没有可导入的记录。'
 return ''
}
export async function prepareAttachment(file:File):Promise<PreparedAttachment> {
 const name=file.name,extension=name.split('.').pop()?.toLowerCase()
 if(!file.size||file.size>MAX_FILE)throw new Error('请选择有内容且不超过 8 MB 的文件。')
 if(file.type.startsWith('image/')||['jpg','jpeg','png','webp','gif','bmp'].includes(extension||''))return {kind:'extract',name,text:'',images:[await imageForModel(file)]}
 if(extension==='pdf'){
  const payload=import.meta.env.MODE==='android'||isAndroid?await readNativePdf((await encodeImportFile(file)).content_base64):await (await import('./pdf-attachment')).readDesktopPdf(file)
  if(!payload.text&&!payload.images.length)throw new Error('PDF 里没有可识别的内容。')
  if(payload.text.length>MAX_TEXT)throw new Error('PDF 文本过长，请选取需要的页面。')
  return {kind:'extract',name,...payload}
 }
 if(!extension||!['xlsx','csv','json','txt','md'].includes(extension))throw new Error('请选择图片、Excel、CSV、JSON、PDF 或文本。')
 const content=extension==='xlsx'?'':(await file.text()).replace(/^\uFEFF/u,'')
 if(extension==='json'){
  let parsed:AiImportDocument|undefined
  try{parsed=JSON.parse(content)}catch{/* A non-standard JSON document can still be interpreted as text. */}
  if(parsed?.format==='household-import'&&parsed.version===1){
   const preview=await api<ImportPreview>('/household-import/preview','POST',{document:parsed,assistant_inspect:true})
   return {kind:'household',name,document:parsed,preview}
  }
  if(parsed===undefined)return extract(name,content,[])
 }
 if(extension==='xlsx'||extension==='csv'||extension==='json'){
  const preview=await api<ImportPreview>('/imports/preview','POST',{files:[await encodeImportFile(file)],assistant_inspect:true})
  if(preview.recognized!==false)return {kind:'table',name,preview}
  return extract(name,preview.extraction_text||content,[])
 }
 return extract(name,content,[])
}
function extract(name:string,text:string,images:string[]):PreparedAttachment {
 if(!text.trim()&&!images.length)throw new Error('文件里没有可识别的内容。')
 if(text.length>MAX_TEXT)throw new Error('可供 AI 提取的文本过长，请分成几份后添加。')
 return {kind:'extract',name,text,images}
}
export function attachmentOnlyRead(input:string):boolean {
 const query=input.trim()
 if(!query)return false
 if(/(?:不要|不必|不用|别|无需|先不|暂不|只读).{0,8}(?:导入|登记|入库|写入|保存|新增|修改)/u.test(query))return true
 if(/(?:能否|能不能|可不可以|是否|能|可以|怎么|如何).{0,6}(?:导入|登记|入库|写入).{0,5}[吗么?？]/u.test(query)||/(?:怎么|如何).{0,6}(?:导入|登记|入库|写入)/u.test(query))return true
 if(/覆盖|替换库存|永久删除|改(?:一下|成|为)|修改|删除|归档/u.test(query))return true
 if(/导入|登记|入库|写入|录入|添加|记下|记到|记一笔/u.test(query))return false
 return /看(?:一下|一下子|看|下)|总结|概括|说明|介绍|是什么|什么文件|识别一下|有(?:哪些|什么|几)|多少|读取|预览|分析|检查|[?？]/u.test(query)
}
export function commitAttachment(file:Exclude<PreparedAttachment,{kind:'extract'}>,id:string,generation:string){
 const {preview,document}=file
 const meta={hash:preview.hash,revision:preview.revision,request_id:id,generation}
 return file.kind==='table'?api<AttachmentReceipt>('/imports/commit','POST',{...meta,records:preview.records}):
  api<AttachmentReceipt>('/household-import/commit','POST',{...meta,document})
}
export function lookupAttachmentReceipt(id:string,generation:string){
 return api<AttachmentReceipt>('/imports/receipts/'+encodeURIComponent(id)+'?generation='+encodeURIComponent(generation))
}
export function cancelAttachmentCommit(id:string,generation:string){
 return api<AttachmentReceipt|{cancelled:true}>('/imports/receipts/'+encodeURIComponent(id)+'/cancel','POST',{generation})
}
