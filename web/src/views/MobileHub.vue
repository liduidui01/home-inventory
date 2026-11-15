<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { BellRing, ListChecks, Archive, MessageSquareText, Boxes, Settings, Database, MonitorSmartphone, Users, ChevronRight,Bot } from 'lucide-vue-next'
import { state, currentMember } from '../store'
import {APP_VERSION} from '../version'
const route=useRoute(),mine=computed(()=>route.path==='/mine')
const apps=[{to:'/assistant',label:'AI 助手',detail:'登记、找物与整理',icon:MessageSquareText},{to:'/reminders',label:'提醒与日历',detail:'到期、补货和定期事项',icon:BellRing},{to:'/lists',label:'组合清单',detail:'出门准备与穿衣搭配',icon:ListChecks},{to:'/items?scope=archive',label:'物品归档',detail:'查看、恢复与整理旧记录',icon:Archive},{to:'/settings?section=storage',label:'收纳管理',detail:'位置、分类、状态与单位',icon:Boxes}]
const personal=[{to:'/settings?section=ai',label:'AI 连接',detail:'密钥、模型与离线配置指南',icon:Bot},{to:'/settings?section=data',label:'数据与备份',detail:'文件导入、导出与家庭备份',icon:Database},{to:'/settings?section=devices',label:'设备与通知',detail:'电脑联动与本机提醒',icon:MonitorSmartphone},{to:'/settings?section=family',label:'家庭设置',detail:'家庭名称与当前使用者',icon:Users},{to:'/settings',label:'全部设置',detail:'收纳资料与应用设置',icon:Settings}]
</script>
<template><section class="mobile-hub"><div v-if="mine" class="hub-profile"><span>{{currentMember.slice(0,1)}}</span><div><h2>{{currentMember}}</h2><p>{{state.family_name}}</p></div></div><nav :aria-label="mine?'我的设置':'应用功能'" class="hub-links"><RouterLink v-for="entry in mine?personal:apps" :key="entry.to" :to="entry.to"><component :is="entry.icon" :size="24" aria-hidden="true"/><span><strong>{{entry.label}}</strong><small>{{entry.detail}}</small></span><ChevronRight :size="20" aria-hidden="true"/></RouterLink></nav><p class="hub-local-note">家中物品 · v{{APP_VERSION}}<br/>数据保存在本机，请定期导出备份。</p></section></template>
