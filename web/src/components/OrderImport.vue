<script setup lang="ts">
import ImportProgress from './ImportProgress.vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { FileSpreadsheet, Upload } from 'lucide-vue-next'
import { api, download, load, messageOf } from '../store'
import {useSuccessMessage} from '../lib/feedback'

interface ImportIssue { row:number; message:string; file?:string; sheet?:string }
interface ImportSummary {
  source_rows:number; records:number; total_quantity:number; uncategorized:number
  duplicates:number; already_imported:number; shelf_life_missing:number
  category_counts:Array<{category:string; count:number; quantity:number}>
  files:Array<{name:string; rows:number; records:number}>
}
interface ImportPreview {
  records:Record<string,unknown>[]; errors:ImportIssue[]; warnings:ImportIssue[]
  hash:string; can_commit:boolean; summary?:ImportSummary
}
const source = ref<'orders'|'text'>('orders')
const files = ref<File[]>([]), format = ref('csv'), content = ref('')
const preview = ref<ImportPreview>(), error = ref(''), message = useSuccessMessage()
const imported=ref(false)
const stage = ref<'idle'|'reading'|'preview'|'commit'>('idle')
const busy = computed(() => stage.value !== 'idle')
const emit=defineEmits<{busy:[value:boolean]}>()
watch(busy,value=>emit('busy',value),{immediate:true,flush:'sync'})
const errorElement = ref<HTMLElement>(), resultElement = ref<HTMLElement>()
const page = ref(1), issuePage = ref(1), pageSize = 30, issuePageSize = 15
let operationId = 0, inputVersion = 0
const sample = '名称,位置,分类,数量,单位,购买时间,到期日期,保质期天数,备注\n棉质衬衫,,衣物,1,件,2026-10-01,,,\n备用洗衣液,,日用品,2,瓶,,,,请按包装补充保质期'

function invalidate() {
  imported.value=false
  inputVersion++
  preview.value = undefined
  error.value = ''
  message.value = ''
  page.value = issuePage.value = 1
}
watch([source, format, content], invalidate, { flush:'sync' })
onBeforeUnmount(() => { operationId++; inputVersion++ })
const totalPages = computed(() => Math.max(1, Math.ceil((preview.value?.records.length || 0) / pageSize)))
const pageRecords = computed(() => preview.value?.records.slice((page.value - 1) * pageSize, page.value * pageSize) || [])
const issues = computed(() => [
  ...(preview.value?.errors || []).map(issue => ({...issue, kind:'error'})),
  ...(preview.value?.warnings || []).map(issue => ({...issue, kind:'warning'})),
])
const issuePages = computed(() => Math.max(1, Math.ceil(issues.value.length / issuePageSize)))
const pageIssues = computed(() => issues.value.slice((issuePage.value - 1) * issuePageSize, issuePage.value * issuePageSize))
const pendingCount = computed(() => preview.value?.records.filter(record => !record._already_imported && !record._duplicate_in_batch).length || 0)
const totalQuantity = computed(() => preview.value?.summary?.total_quantity ?? preview.value?.records.reduce((sum, record) => sum + Number(record.quantity ?? 1), 0) ?? 0)
const unknownCount = computed(() => preview.value?.summary?.uncategorized ?? preview.value?.records.filter(record => !record.category || record.category === '未分类').length ?? 0)
const canPreview = computed(() => source.value === 'orders' ? files.value.length > 0 : !!content.value.trim())
const busyText = computed(() => stage.value === 'reading' ? '正在读取文件…' : stage.value === 'preview' ? '正在识别并校验…' : '正在导入，请稍候…')
const text = (value:unknown) => value === null || value === undefined || value === '' ? '' : String(value)
const sizeText = (size:number) => size < 1024 * 1024 ? `${Math.max(1, Math.ceil(size / 1024))} KB` : `${(size / 1024 / 1024).toFixed(1)} MB`

function expiryText(record:Record<string,unknown>) {
  if (record.due_date) return `到期 ${text(record.due_date)}`
  if (record.shelf_life_days) return `${text(record.shelf_life_days)} 天保质期`
  if (record._expiry_policy === 'purchase_only' || record.category === '衣物') return '仅记录购买时间'
  if (record._expiry_policy === 'needs_expiry' || /日用品|食品|食物|美妆|个护|药品/.test(text(record.category))) return '保质期待补充'
  return '未填写'
}
function issueSource(issue:ImportIssue) {
  return [issue.file, issue.sheet, issue.row > 0 ? `第 ${issue.row} 行` : ''].filter(Boolean).join(' · ')
}
async function focusError() { await nextTick(); errorElement.value?.focus() }
function selectOrders(event:Event) {
  if (busy.value) return
  const input = event.target as HTMLInputElement
  const selected = Array.from(input.files || [])
  input.value = ''
  if (!selected.length) return
  invalidate()
  files.value = []
  try {
    for (const file of selected) {
      if (!/\.xlsx$/i.test(file.name)) throw new Error(`“${file.name}”不是 XLSX 文件，请重新选择整批文件。`)
      if (file.size > 8 * 1024 * 1024) throw new Error(`“${file.name}”超过 8 MB，请缩小文件后重新选择整批文件。`)
      if (!file.size) throw new Error(`“${file.name}”是空文件，请检查后重新选择整批文件。`)
    }
    if (selected.reduce((sum, file) => sum + file.size, 0) > 25 * 1024 * 1024) throw new Error('这批文件合计超过 25 MB，请分批导入。')
    files.value = selected
  } catch (e) { error.value = messageOf(e); void focusError() }
}
function clearFiles() { if (busy.value) return; files.value = []; invalidate() }
async function selectText(event:Event) {
  if (busy.value) return
  const input = event.target as HTMLInputElement, file = input.files?.[0]
  input.value = ''
  if (!file) return
  invalidate()
  content.value = ''
  const id = ++operationId, version = inputVersion
  stage.value = 'reading'
  try {
    if (!/\.(csv|json)$/i.test(file.name)) throw new Error('请选择 CSV 或 JSON 文件。')
    if (file.size > 5 * 1024 * 1024) throw new Error('CSV / JSON 文件不能超过 5 MB。')
    const value = await file.text()
    if (id !== operationId || version !== inputVersion) return
    format.value = /\.json$/i.test(file.name) ? 'json' : 'csv'
    content.value = value
  } catch (e) { if (id === operationId) { error.value = messageOf(e); void focusError() } }
  finally { if (id === operationId) stage.value = 'idle' }
}
async function encodeFile(file:File) {
  const bytes = new Uint8Array(await file.arrayBuffer())
  const chunks:string[] = []
  for (let start = 0; start < bytes.length; start += 0x8000) chunks.push(String.fromCharCode(...bytes.subarray(start, start + 0x8000)))
  return { name:file.name, content_base64:btoa(chunks.join('')) }
}
async function makePreview() {
  if (busy.value || !canPreview.value) return
  const id = ++operationId, version = inputVersion
  preview.value = undefined; error.value = ''; message.value = ''
  page.value = issuePage.value = 1
  stage.value = source.value === 'orders' ? 'reading' : 'preview'
  try {
    let body:unknown
    if (source.value === 'orders') body = { files:await Promise.all(files.value.map(encodeFile)) }
    else {
      if (new Blob([content.value]).size > 5 * 1024 * 1024) throw new Error('导入内容不能超过 5 MB。')
      body = { format:format.value, content:content.value }
    }
    if (id !== operationId || version !== inputVersion) return
    stage.value = 'preview'
    const result = await api<ImportPreview>('/imports/preview', 'POST', body)
    if (id !== operationId || version !== inputVersion) return
    preview.value = result
    await nextTick()
    resultElement.value?.focus()
  } catch (e) { if (id === operationId) { error.value = messageOf(e); void focusError() } }
  finally { if (id === operationId) stage.value = 'idle' }
}
async function commit() {
  if (busy.value || !preview.value?.can_commit || preview.value.errors.length || !pendingCount.value) return
  const id = ++operationId
  const resultToImport = preview.value
  stage.value = 'commit'; error.value = ''; message.value = ''
  try {
    const result = await api<{count:number; skipped?:number; total?:number}>('/imports/commit', 'POST', { records:resultToImport.records, hash:resultToImport.hash })
    imported.value=true
    if (id !== operationId) return
    files.value = []; content.value = ''; preview.value = undefined
    await load()
    if (id !== operationId) return
    message.value = `已导入 ${result.count} 条物品${result.skipped ? `，${result.skipped} 条重复订单商品未重复添加` : ''}。`
  } catch (e) { if (id === operationId) { error.value = messageOf(e); void focusError() } }
  finally { if (id === operationId) stage.value = 'idle' }
}
</script>

<template>
  <details class="panel import-section order-import">
    <summary :aria-disabled="busy||undefined" @click="busy&&$event.preventDefault()"><FileSpreadsheet :size="20" aria-hidden="true"/> 从订单或表格批量录入物品</summary>
    <ImportProgress v-if="preview||imported" :step="imported?3:stage==='commit'?2:1"/>
    <p class="muted small">保留名称、数量和购买日期。预览时会自动分类。</p>
    <div class="order-import-sources" role="group" aria-label="选择导入方式">
      <button class="button" :class="source==='orders'?'primary':'secondary'" :aria-pressed="source==='orders'" :disabled="busy" @click="source='orders'">Excel 订单</button>
      <button class="button" :class="source==='text'?'primary':'secondary'" :aria-pressed="source==='text'" :disabled="busy" @click="source='text'">CSV / JSON 表格</button>
    </div>
    <div v-if="source==='orders'">
      <div class="toolbar order-import-toolbar">
        <label class="button secondary file-button" :class="{'order-import-disabled':busy}"><Upload :size="17" aria-hidden="true"/>{{files.length?'重新选择整批文件':'选择 Excel 订单文件'}}<input name="order-import-files" type="file" multiple accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" :disabled="busy" aria-describedby="order-import-file-help" @change="selectOrders"/></label>
        <button v-if="files.length" class="button secondary" :disabled="busy" @click="clearFiles">清空选择</button>
      </div>
      <p id="order-import-file-help" class="muted small">支持多选 .xlsx 文件，每个最多 8&nbsp;MB，合计最多 25&nbsp;MB。本机处理。</p>
      <ul v-if="files.length" class="order-import-files" aria-label="待导入文件"><li v-for="(file,index) in files" :key="index"><span>{{file.name}}</span><small>{{sizeText(file.size)}}</small></li></ul>
    </div>
    <div v-else>
      <div class="toolbar order-import-toolbar">
        <label class="select-field"><span>格式</span><select v-model="format" name="import-format" :disabled="busy"><option value="csv">CSV</option><option value="json">JSON</option></select></label>
        <label class="button secondary file-button" :class="{'order-import-disabled':busy}">选择表格文件<input name="import-file" type="file" accept=".csv,.json,text/csv,application/json" :disabled="busy" @change="selectText"/></label>
        <button class="button secondary" :disabled="busy" @click="download('\uFEFF'+sample,'物品导入模板.csv','text/csv;charset=utf-8')">下载模板</button>
      </div>
      <label class="textarea-field"><span>导入内容</span><textarea v-model="content" name="import-content" rows="7" :placeholder="sample" :disabled="busy"/></label>
      <p class="muted small">支持选择文件或粘贴内容，最多 5 MB。完整 JSON 备份请使用上方“从完整备份恢复”。</p>
    </div>
    <p class="order-import-policy small">衣物会保留购买日期。日用品或食品缺少保质期时，导入后可补填。</p>
    <p v-if="source==='orders'" class="muted small">订单保留购买件数，导入后请按实际余量核对。</p>
    <p v-if="error" ref="errorElement" class="field-error order-import-error" role="alert" tabindex="-1">{{error}}</p>
    <button class="button primary import-preview" :disabled="busy||!canPreview" @click="makePreview">{{busy?busyText:'预览并自动分类'}}</button>
    <p v-if="busy" class="muted small" role="status">{{busyText}}</p>
    <p v-if="message" class="success-message" role="status">{{message}}</p>
    <div v-if="preview" class="import-result" :aria-busy="stage==='commit'">
      <h3 ref="resultElement" class="order-import-result-title" tabindex="-1">导入预览</h3>
      <div class="order-import-counts" aria-label="识别结果">
        <div><span>物品记录</span><strong>{{preview.records.length}}</strong></div>
        <div><span>物品数量合计</span><strong>{{totalQuantity}}</strong></div>
        <div><span>未分类</span><strong>{{unknownCount}}</strong></div>
        <div><span>本次待导入</span><strong>{{pendingCount}}</strong></div>
      </div>
      <p v-if="preview.summary?.shelf_life_missing" class="small warn">{{preview.summary.shelf_life_missing}} 条物品的保质期待补充，不影响本次导入。</p>
      <p v-if="preview.summary?.already_imported" class="muted small">{{preview.summary.already_imported}} 条订单商品已经导入，本次不会重复添加。</p>
      <p v-if="preview.summary?.duplicates" class="muted small">本批有 {{preview.summary.duplicates}} 条重复订单商品，将跳过。不同订单中的同名商品仍会逐条保留。</p>
      <ul v-if="preview.summary?.files?.length" class="order-import-files order-import-file-results" aria-label="各文件识别结果"><li v-for="(file,index) in preview.summary.files" :key="index"><span>{{file.name}}</span><small>{{file.rows}} 行 → {{file.records}} 条物品</small></li></ul>
      <div v-if="preview.summary?.category_counts?.length" class="tag-row order-import-categories" aria-label="分类统计"><span v-for="category in preview.summary.category_counts" :key="category.category">{{category.category}} · {{category.count}} 条 / {{category.quantity}} 件</span></div>
      <div v-if="issues.length" class="order-import-issues">
        <p class="small"><strong>{{preview.errors.length}} 个错误</strong> · {{preview.warnings.length}} 个提醒</p>
        <p v-if="preview.errors.length" class="field-error" role="alert">整批尚未导入。请修正全部错误后重新预览，所有文件都通过校验后才能导入。</p>
        <ul><li v-for="(issue,index) in pageIssues" :key="(issuePage-1)*issuePageSize+index" :class="issue.kind==='error'?'field-error':'muted'"><strong>{{issue.kind==='error'?'错误':'提醒'}}</strong><span v-if="issueSource(issue)"> · {{issueSource(issue)}}</span>：{{issue.message}}</li></ul>
        <nav v-if="issuePages>1" class="order-import-pagination" aria-label="错误与提醒分页"><button class="button secondary" :disabled="busy||issuePage===1" @click="issuePage=1">首页提醒</button><button class="button secondary" :disabled="busy||issuePage===1" @click="issuePage--">上一页提醒</button><span>第 {{issuePage}} / {{issuePages}} 页</span><button class="button secondary" :disabled="busy||issuePage===issuePages" @click="issuePage++">下一页提醒</button><button class="button secondary" :disabled="busy||issuePage===issuePages" @click="issuePage=issuePages">尾页提醒</button></nav>
      </div>
      <div v-if="preview.records.length" class="responsive-table order-import-table" tabindex="0" role="region" aria-label="全部物品预览表，可横向滚动">
        <table><thead><tr><th scope="col">物品名称</th><th scope="col">数量</th><th scope="col">分类</th><th scope="col">购买时间</th><th scope="col">保质期 / 到期日</th><th scope="col">来源</th><th scope="col">导入状态</th></tr></thead>
          <tbody><tr v-for="(record,index) in pageRecords" :key="(page-1)*pageSize+index"><td class="order-import-name"><strong>{{record.name}}</strong><small v-if="record._classification_reason">{{record._classification_reason}}</small></td><td>{{record.quantity??1}} {{record.unit||'件'}}</td><td>{{record.category||'未分类'}}</td><td>{{record.purchased_date||'未填写'}}</td><td :class="expiryText(record).includes('待补充')?'warn':''">{{expiryText(record)}}</td><td class="order-import-source"><span>{{record._source_file||'表格内容'}}</span><small>{{[record._sheet,record._row?`第 ${record._row} 行`:''].filter(Boolean).join(' · ')}}</small></td><td>{{record._duplicate_in_batch?'本批重复，跳过':record._already_imported?'已导入，跳过':'待导入'}}</td></tr></tbody>
        </table>
      </div>
      <nav v-if="preview.records.length" class="order-import-pagination" aria-label="物品预览分页"><span>第 {{(page-1)*pageSize+1}}–{{Math.min(page*pageSize,preview.records.length)}} 条，共 {{preview.records.length}} 条</span><div><button class="button secondary" :disabled="busy||page===1" @click="page=1">首页</button><button class="button secondary" :disabled="busy||page===1" @click="page--">上一页</button><span>{{page}} / {{totalPages}}</span><button class="button secondary" :disabled="busy||page===totalPages" @click="page++">下一页</button><button class="button secondary" :disabled="busy||page===totalPages" @click="page=totalPages">尾页</button></div></nav>
      <div class="order-import-commit"><button class="button primary" :disabled="busy||!preview.can_commit||!!preview.errors.length||!pendingCount" @click="commit">{{stage==='commit'?'正在全量导入…':`全量导入 ${pendingCount} 条物品`}}</button><p class="muted small">将处理预览中的全部记录。任意一条写入失败会撤销整批；已经导入的订单商品会跳过。</p></div>
    </div>
  </details>
</template>
