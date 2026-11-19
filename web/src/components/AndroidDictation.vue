<script setup lang="ts">
import {onBeforeUnmount} from 'vue'
import {Mic,Square} from 'lucide-vue-next'
import {cancelSpeech,stopSpeech,transcribeSpeech} from '../platform'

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
  emit('failure',code==='permission'?'请在应用权限里允许麦克风，也可以继续打字。'
   :code==='busy'?'上次听写正在结束，请稍后再试。'
   :code==='no_speech'?'没有听清，可以再说一次。'
   :'离线听写暂时无法启动，请重试或继续打字。')
 }finally{
  if(current===round)listening.value=false
 }
}

onBeforeUnmount(()=>{round++;if(listening.value)void cancelSpeech().catch(()=>{})})
</script>

<template>
 <button type="button" class="icon-button ai-composer-icon android-dictation"
  :class="{'is-listening':listening}" :disabled="disabled&&!listening"
  :aria-label="listening?'结束听写':'语音输入'" :aria-pressed="listening"
  @click="listen">
  <component :is="listening?Square:Mic" :size="19" aria-hidden="true"/>
 </button>
</template>
