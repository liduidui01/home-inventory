<script setup lang="ts">
import type {AiReceipt} from '../ai/business'
import AiListEntries from './AiListEntries.vue'
defineProps<{receipt:AiReceipt;busy:boolean}>()
</script>
<template><div class="organize-saved-sections"><details v-if="receipt.reminders?.length"><summary>已保存 {{receipt.reminders.length}} 条待办</summary><p v-for="row in receipt.reminders.slice(0,12)" :key="row.id"><strong>{{row.name}}</strong><span>{{[row.due_date||'未安排日期',row.reminder_time].filter(Boolean).join(' · ')}}</span></p><RouterLink to="/reminders">查看待办</RouterLink></details><details v-if="receipt.lists?.length"><summary>已保存 {{receipt.lists.length}} 张组合清单</summary><section v-for="row in receipt.lists.slice(0,12)" :key="row.id"><strong>{{row.name}}</strong><AiListEntries :entries="row.entries" :busy="busy"/></section><RouterLink to="/lists">前往组合清单查看与管理</RouterLink></details></div></template>
<style scoped>.organize-saved-sections>details{border-top:1px solid var(--line);margin-top:12px;font-size:13px}.organize-saved-sections summary{min-height:44px;padding:12px 0;cursor:pointer}.organize-saved-sections p{display:flex;gap:10px;flex-wrap:wrap;line-height:1.8}.organize-saved-sections p>span{color:var(--muted)}.organize-saved-sections section{padding:10px 0}.organize-saved-sections a{display:inline-block;min-height:44px;padding:12px 0;color:var(--green-dark)}</style>
