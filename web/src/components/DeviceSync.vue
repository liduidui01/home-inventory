<script setup lang="ts">
import AppSelect from "./AppSelect.vue"
import {computed, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {Download, Link, QrCode, RotateCcw, Unlink, Upload} from 'lucide-vue-next'
import QRCode from 'qrcode'
import {isAndroid, syncCommand} from '../platform'
import {load, messageOf, pendingWrites, reloadAfterExternalChange, state} from '../store'
import {useSuccessMessage} from '../lib/feedback'
import Modal from './Modal.vue'

interface Peer {id:string; name:string; member_id?:number; pending_transfer?:string; kind?:'phone'|'computer'}
interface Offer {id:string; kind:'pair'|'upload'; name:string; items?:number; member_id?:number}
interface Status {
  enabled?:boolean
  qr?:string
  peers?:Peer[]
  devices?:Peer[]
  incoming?:Peer[]
  pending?:Offer[]
  revision:string
  recovery?:{at:string; source:string; items:number}|null
}
const props = withDefaults(defineProps<{active?:boolean}>(), {active:true})
const emit = defineEmits<{busy:[value:boolean]}>()
const unsupported = !isAndroid && !(window as unknown as {CefSharp?:unknown}).CefSharp
const canHost = computed(() => isAndroid || (state.value.can_manage_members && !unsupported))
const status = ref<Status>({revision:''})
const error = ref(''), message = useSuccessMessage(), busy = ref(false), qrImage = ref('')
const nickname = ref('我的手机'), clock = ref(Date.now())
const selectedMembers = ref<Record<string,number>>({})
const confirmation = ref<{action:string; body:Record<string,unknown>; title:string; text:string; button:string}>()
const qrExpired = computed(() => {
  try { return JSON.parse(status.value.qr || '{}').expires_at * 1000 <= clock.value }
  catch { return true }
})
const canWrite = computed(() => !busy.value && pendingWrites.value === 0)
watch(() => busy.value || !!confirmation.value, value => emit('busy', value), {immediate:true, flush:'sync'})

let timer: ReturnType<typeof setInterval>|undefined
let closed = false, reading = false
async function refresh() {
  if (!props.active || unsupported || reading || closed || document.hidden || busy.value) return
  reading = true
  try {
    const next = await syncCommand<Status>('status')
    if (closed || !props.active) return
    if (next.qr !== status.value.qr) {
      qrImage.value = next.qr ? await QRCode.toDataURL(next.qr,{width:320,margin:2,errorCorrectionLevel:'M'}) : ''
    }
    status.value = next
    for (const offer of next.pending || []) {
      if (selectedMembers.value[offer.id] === undefined) selectedMembers.value[offer.id] = offer.member_id ?? 0
    }
  } catch (e) {
    if (!closed) error.value = messageOf(e)
  } finally {
    reading = false
  }
}

async function run(action:string, body?:unknown) {
  if (!canWrite.value) return
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    const result = await syncCommand<{message?:string; can_clear?:boolean; applied?:boolean}>(action,body)
    const messages:Record<string,string> = {
      start:'局域网连接已开启', stop:'局域网连接已关闭', refreshQr:'二维码已刷新',
      pair:'已绑定，可以发送或接收数据', approve:result.applied?'已接收数据，可回退到覆盖前':'已同意申请',
      reject:'已拒绝申请', upload:'对方已接收数据', applyDownload:'已接收数据，可回退到覆盖前',
      undo:'已回退到上次覆盖前', unbind:'已解绑', unbindIncoming:'已解绑',
    }
    message.value = result.message || messages[action] || '操作完成'
    confirmation.value = undefined
    if (action === 'checkTransfer' && result.can_clear) {
      confirmation.value = {
        action:'clearTransfer', body:body as Record<string,unknown>, title:'清除待核对标记',
        text:'对方未找到这次传输的回执。请先在对方设备检查当前数据。清除标记后，可重新发起传输。',
        button:'清除标记',
      }
    }
    if (['approve','applyDownload','undo','pair'].includes(action)) await reloadAfterExternalChange()
    else if (['upload','unbind','unbindIncoming'].includes(action)) await load()
  } catch (e) {
    error.value = messageOf(e)
  } finally {
    busy.value = false
    void refresh()
  }
}

async function scan() {
  if (!canWrite.value || status.value.enabled) return
  error.value = ''
  busy.value = true
  let content = ''
  try {
    const {CapacitorBarcodeScanner, CapacitorBarcodeScannerTypeHint, CapacitorBarcodeScannerAndroidScanningLibrary} =
      await import('@capacitor/barcode-scanner')
    const result = await CapacitorBarcodeScanner.scanBarcode({
      hint:CapacitorBarcodeScannerTypeHint.QR_CODE,
      scanInstructions:'扫描另一台手机或电脑上的连接二维码',
      cancelButtonAccessibilityLabel:'取消扫码',
      android:{scanningLibrary:CapacitorBarcodeScannerAndroidScanningLibrary.ZXING},
    })
    content = result.ScanResult
  } catch (e) {
    error.value = messageOf(e)
  } finally {
    busy.value = false
  }
  if (content) await run('pair',{qr:content,name:nickname.value})
}

async function download(peer:Peer) {
  if (!canWrite.value) return
  busy.value = true
  error.value = ''
  try {
    const preview = await syncCommand<{id:string;items:number;source:string}>('previewDownload',{id:peer.id})
    confirmation.value = {
      action:'applyDownload', body:{id:preview.id}, title:'接收并覆盖这台手机',
      text:`将用「${preview.source}」的家庭数据覆盖本机，共 ${preview.items} 条物品。本机会保留覆盖前的数据。`,
      button:'接收并覆盖',
    }
  } catch (e) {
    error.value = messageOf(e)
  } finally {
    busy.value = false
  }
}

function upload(peer:Peer) {
  confirmation.value = {
    action:'upload', body:{id:peer.id}, title:'发送到另一台设备',
    text:`将本机的完整家庭数据发送给「${peer.name}」。对方确认后覆盖，并保留覆盖前的数据。`,
    button:'发送',
  }
}

function undo() {
  confirmation.value = {
    action:'undo', body:{expected_revision:status.value.revision}, title:'回退到上次覆盖前',
    text:'恢复上一次成功覆盖前的整份家庭数据。覆盖后在本机做的修改会被替换，本次恢复点用完后清空。',
    button:'回退',
  }
}

function unbind(peer:Peer, incoming = false) {
  confirmation.value = {
    action:incoming ? 'unbindIncoming' : 'unbind', body:{id:peer.id}, title:'解除设备绑定',
    text:`解除与「${peer.name}」的绑定。再次传输时需要重新扫码。`, button:'解绑',
  }
}

function visibilityChanged() {
  if (!document.hidden) void refresh()
}
watch(() => props.active, active => {
  if (active) void refresh()
  else if (isAndroid) {
    void syncCommand('stop').catch(() => {})
    status.value = {...status.value, enabled:false, qr:undefined, pending:[]}
  }
})
onMounted(() => {
  void refresh()
  timer = setInterval(() => { clock.value = Date.now(); void refresh() }, 2000)
  document.addEventListener('visibilitychange', visibilityChanged)
})
onBeforeUnmount(() => {
  closed = true
  clearInterval(timer)
  document.removeEventListener('visibilitychange', visibilityChanged)
  if (isAndroid && props.active) void syncCommand('stop').catch(() => {})
})
</script>

<template>
  <section id="device-sync" class="panel device-sync">
    <div class="section-heading">
      <div>
        <h2><Link :size="20" aria-hidden="true"/> 局域网传输</h2>
        <p class="muted small">两台设备连接同一 Wi-Fi，一台显示二维码，另一台扫码。接收时整份覆盖。</p>
      </div>
    </div>
    <p v-if="unsupported" class="muted small">请在 Windows 安装版或安卓应用中连接另一台设备。</p>
    <p v-if="error" class="action-message action-error" role="alert">{{error}}</p>
    <p v-if="message" class="action-message action-success" role="status">{{message}}</p>

    <template v-if="canHost">
      <label v-if="isAndroid && !status.enabled" class="standalone-field device-name">
        <span>本机设备名</span><input v-model.trim="nickname" maxlength="100" :disabled="busy"/>
      </label>
      <div class="sync-controls">
        <button class="button" :class="status.enabled?'secondary':'primary'" :disabled="!canWrite||(isAndroid&&!nickname)"
          @click="run(status.enabled?'stop':'start',isAndroid?{name:nickname}:undefined)">
          <QrCode :size="18" aria-hidden="true"/>{{status.enabled?'关闭局域网连接':'显示连接二维码'}}
        </button>
        <button v-if="isAndroid && !status.enabled" class="button secondary" :disabled="!canWrite||!nickname" @click="scan">扫描二维码</button>
        <button v-if="status.enabled" class="button secondary" :disabled="!canWrite" @click="run('refreshQr')">刷新二维码</button>
      </div>
      <div v-if="status.enabled" class="sync-qr">
        <img v-if="qrImage && !qrExpired" :src="qrImage" width="216" height="216" alt="用另一台手机扫描此码"/>
        <div>
          <strong>{{qrExpired?'二维码已过期，请刷新':'请用另一台手机扫码'}}</strong>
          <p>{{isAndroid?'保持此页打开，在这里确认连接或接收申请。':'扫码后在电脑上确认连接或接收申请。'}}</p>
        </div>
      </div>
    </template>

    <ul v-if="status.pending?.length" class="sync-offers" aria-label="待处理的连接和传输">
      <li v-for="offer in status.pending" :key="offer.id">
        <strong>{{offer.name}} · {{offer.kind==='pair'?'请求连接':'请求发送数据'}}</strong>
        <p>{{offer.kind==='pair'?'同意后，对方可以查看本机的家庭快照并发起覆盖申请。':`接收 ${offer.items} 条物品及其家庭数据。原有数据会保留一份用于回退。`}}</p>
        <label v-if="offer.kind==='pair' && !isAndroid" class="select-field">
          <span>记录署名</span>
          <AppSelect v-model="selectedMembers[offer.id]" label="记录署名" :disabled="!!offer.member_id" :options="[...(offer.member_id&&!state.members.some(member=>member.id===offer.member_id)?[{value:offer.member_id,label:'设备原有署名'}]:[]),{value:0,label:'使用设备名称'},...state.members.filter(member=>member.id!==1&&member.joined_at).map(member=>({value:member.id,label:member.name}))]"/>
        </label>
        <div class="sync-controls">
          <button class="button secondary" :disabled="!canWrite" @click="run('reject',{id:offer.id})">拒绝</button>
          <button class="button primary" :disabled="!canWrite"
            @click="run('approve',{id:offer.id,...(!isAndroid?{member_id:selectedMembers[offer.id]??offer.member_id??0}:{})})">
            {{offer.kind==='pair'?'同意连接':'接收并覆盖'}}
          </button>
        </div>
      </li>
    </ul>

    <ul v-if="status.peers?.length || status.devices?.length || status.incoming?.length" class="sync-peers" aria-label="已连接设备">
      <li v-for="peer in status.peers || status.devices || []" :key="peer.id">
        <div><strong>{{peer.name}}</strong><small>{{peer.pending_transfer?'传输待核对':'已绑定'}}</small></div>
        <div class="sync-controls">
          <template v-if="isAndroid">
            <button v-if="peer.pending_transfer" class="button secondary" :disabled="!canWrite" @click="run('checkTransfer',{id:peer.id})">核对结果</button>
            <button class="button secondary" :disabled="!canWrite||!!peer.pending_transfer" @click="upload(peer)"><Upload :size="16" aria-hidden="true"/>发送数据</button>
            <button class="button secondary" :disabled="!canWrite" @click="download(peer)"><Download :size="16" aria-hidden="true"/>接收数据</button>
          </template>
          <button class="button danger-quiet" :disabled="!canWrite" @click="unbind(peer)"><Unlink :size="16" aria-hidden="true"/>解绑</button>
        </div>
      </li>
      <li v-for="peer in status.incoming || []" :key="'incoming-'+peer.id">
        <div><strong>{{peer.name}}</strong><small>已扫码连接，可从对方设备发送或接收</small></div>
        <button class="button danger-quiet" :disabled="!canWrite" @click="unbind(peer,true)">解绑</button>
      </li>
    </ul>

    <div v-if="status.recovery" class="sync-recovery">
      <div><strong>上次覆盖前的数据</strong><p>{{status.recovery.at}} · 来源 {{status.recovery.source}} · 原有 {{status.recovery.items}} 条物品</p></div>
      <button class="button secondary" :disabled="!canWrite" @click="undo"><RotateCcw :size="16" aria-hidden="true"/>回退到上次覆盖前</button>
    </div>
    <p v-else class="muted small sync-recovery-note">接收成功后，可在这里回退到上次覆盖前。</p>
    <Transition name="panel"><Modal v-if="confirmation" :title="confirmation.title" :busy="busy" @close="confirmation=undefined">
      <p>{{confirmation.text}}</p><p v-if="error" class="field-error" role="alert">{{error}}</p>
      <footer>
        <button class="button secondary" :disabled="busy" @click="confirmation=undefined">取消</button>
        <button class="button primary" :disabled="!canWrite" @click="run(confirmation.action,confirmation.body)">{{busy?'正在处理…':confirmation.button}}</button>
      </footer>
    </Modal></Transition>
  </section>
</template>

<style scoped>
.sync-controls{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.device-name{max-width:320px;margin-bottom:12px}
.sync-qr{display:flex;gap:18px;align-items:center;margin:20px 0}
.sync-qr img{max-width:100%;height:auto;border:1px solid var(--line);border-radius:12px}
.sync-qr p,.sync-offers p,.sync-recovery p,.sync-peers small{font-size:13px;color:var(--muted);line-height:1.7;margin:5px 0}
.sync-peers,.sync-offers{list-style:none;padding:0;margin:18px 0}
.sync-peers li,.sync-recovery{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:14px 0;border-bottom:1px solid var(--line)}
.sync-peers small{display:block}
.sync-offers li{padding:16px;border:1px solid var(--line);border-radius:12px;margin:12px 0}
.sync-offers .select-field{margin:10px 0}
.sync-offers p,.sync-recovery p{overflow-wrap:anywhere}
.sync-recovery-note{margin:14px 0 0}
@media(max-width:700px){.sync-qr,.sync-peers li,.sync-recovery{flex-direction:column;align-items:flex-start}.sync-controls .button{min-height:44px}}
</style>
