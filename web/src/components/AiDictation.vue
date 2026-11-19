<script setup lang="ts">
import {onBeforeUnmount,onMounted} from 'vue'
import {Mic,Square} from 'lucide-vue-next'
import {cancelSpeech,isAndroid,stopSpeech,transcribeSpeech} from '../platform'

defineProps<{disabled:boolean}>()
const listening=defineModel<boolean>({required:true})
const emit=defineEmits<{transcript:[text:string];failure:[message:string]}>()
let round=0

async function listen(){
 if(listening.value){await stopSpeech();return}
 const current=++round
 listening.value=true
 emit('failure','')
 try{
  const {text}=await transcribeSpeech()
  if(current===round&&text.trim())emit('transcript',text.trim())
 }catch(failure){
  if(current!==round)return
  const code=(failure as {code?:string})?.code
  emit('failure',code==='permission'?(isAndroid?'请在应用权限里允许麦克风，也可以继续打字。':'请在 Windows 麦克风隐私设置中允许桌面应用访问。')
   :code==='no_device'?'未找到可用的麦克风，请检查 Windows 声音设置。'
   :code==='device_lost'?'麦克风已断开，请重新连接后试一次。'
   :code==='busy'?'上次听写正在结束，请稍后再试。'
   :code==='no_speech'?'没有听清，可以再说一次。'
   :'离线听写暂时无法启动，请重试或继续打字。')
 }finally{
  if(current===round)listening.value=false
 }
}

function cancel(){
 round++
 if(listening.value){listening.value=false;void cancelSpeech().catch(()=>{})}
}
function onVisibility(){if(document.hidden)cancel()}
onMounted(()=>{if(!isAndroid)document.addEventListener('visibilitychange',onVisibility)})
onBeforeUnmount(()=>{document.removeEventListener('visibilitychange',onVisibility);cancel()})
</script>

<template>
 <button type="button" class="icon-button ai-composer-icon android-dictation"
  :class="{'is-listening':listening}" :disabled="disabled&&!listening"
  :aria-label="listening?'结束听写':'语音输入'" :aria-pressed="listening"
  @click="listen">
  <component :is="listening?Square:Mic" :size="19" aria-hidden="true"/>
 </button>
</template>
