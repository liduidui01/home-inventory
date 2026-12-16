<script setup lang="ts">
import {computed} from 'vue'
import {ChevronRight,Ellipsis,MessageCircle,Settings2} from 'lucide-vue-next'
import type {DailyConversation} from '../ai/history'
import {addDays} from './timeline'
import {localDateText,validDate} from '../lib/calendar'
import conversationArt from '../assets/conversation-labels.webp'
const props=defineProps<{
 conversations:DailyConversation[]
 loading:boolean
 locked:boolean
 available:boolean
 error:string
 notice:string
 canManageHistory:boolean
 canDelete:(conversation:DailyConversation)=>boolean
}>()
defineEmits<{open:[id:string];manage:[conversation:DailyConversation];manageHistory:[];create:[]}>()
function dayOf(value:string|undefined){
 if(!value)return ''
 const stamp=new Date(value.replace(' ','T'))
 return Number.isFinite(stamp.getTime())?localDateText(stamp):''
}
const groups=computed(()=>{
 const day=localDateText(),week=addDays(day,-7)
 const buckets=[
  {title:'今天',rows:[] as DailyConversation[]},
  {title:'近七天',rows:[] as DailyConversation[]},
  {title:'更早',rows:[] as DailyConversation[]},
 ]
 const sorted=[...props.conversations].reverse().sort((a,b)=>(b.updated_at||'').localeCompare(a.updated_at||''))
 for(const row of sorted){
  const date=dayOf(row.updated_at)
  buckets[date>=day?0:date>=week?1:2]!.rows.push(row)
 }
 return buckets.filter(bucket=>bucket.rows.length)
})
function summary(row:DailyConversation){
 const message=[...row.messages].reverse().find(entry=>entry.role==='user'&&entry.content?.trim())
 return message?.content||'继续对话'
}
function time(value?:string){
 const day=dayOf(value)
 if(!validDate(day))return ''
 const stamp=new Date(value!.replace(' ','T'))
 if(day===localDateText())return stamp.toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false})
 return Number(day.slice(5,7))+'/'+Number(day.slice(8))
}
</script>
<template>
 <section class="android-conversation-list" aria-label="本机对话">
  <header class="android-topbar">
   <h1>助手</h1>
   <div class="android-tools">
    <button v-if="canManageHistory" class="android-icon" type="button" aria-label="管理聊天记录" @click="$emit('manageHistory')"><Ellipsis :size="21" aria-hidden="true"/></button>
    <RouterLink to="/settings?section=ai" class="android-icon" aria-label="助手设置"><Settings2 :size="21" aria-hidden="true"/></RouterLink>
   </div>
  </header>
  <p v-if="error" class="android-note field-error" role="alert">{{error}}</p>
  <p v-if="notice" class="android-note" role="status">{{notice}}</p>
  <div v-if="loading" class="android-empty" role="status">正在读取本机对话…</div>
  <section v-for="group in groups" :key="group.title" class="android-conversation-group">
   <h2>{{group.title}}</h2>
   <div v-for="conversation in group.rows" :key="conversation.id" class="android-conversation-row">
    <button type="button" class="android-conversation-open" :disabled="locked" @click="$emit('open',conversation.id)">
     <MessageCircle :size="18" aria-hidden="true"/>
     <span class="android-row-copy"><strong>{{conversation.title||'新对话'}}</strong><small>{{summary(conversation)}}</small></span>
     <time v-if="conversation.updated_at" :datetime="conversation.updated_at">{{time(conversation.updated_at)}}</time>
     <ChevronRight :size="16" aria-hidden="true"/>
    </button>
    <button v-if="canDelete(conversation)" class="android-icon android-conversation-delete" type="button" :disabled="locked" :aria-label="'更多操作：'+(conversation.title||'新对话')" @click="$emit('manage',conversation)"><Ellipsis :size="18" aria-hidden="true"/></button>
   </div>
  </section>
  <div v-if="!loading&&!groups.length&&!error" class="android-empty">
   <img v-if="available" class="android-empty-art" :src="conversationArt" alt="" width="96" height="72"/>
   <template v-if="available">
    <h2>想找什么，还是记一笔？</h2>
    <button type="button" class="android-pill primary-action" :disabled="locked" @click="$emit('create')">开始新对话</button>
   </template>
   <RouterLink v-else class="android-pill" to="/settings?section=ai">检查 AI 连接</RouterLink>
  </div>
 </section>
</template>
