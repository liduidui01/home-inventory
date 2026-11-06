import { createApp } from 'vue'
import { createRouter,createWebHistory,createWebHashHistory } from 'vue-router'
import App from './App.vue'
import {isAndroid,getNotificationRoute} from './platform'
import Items from './views/Items.vue'
import Reminders from './views/Reminders.vue'
import Lists from './views/Lists.vue'
import Settings from './views/Settings.vue'
import Join from './views/Join.vue'
import AiDaily from './views/AiDaily.vue'
import AiSetup from './views/AiSetup.vue'
import './style.css'
import './v160-shell.css'
import './v170-ai.css'
const router=createRouter({history:isAndroid?createWebHashHistory():createWebHistory(),scrollBehavior(){return {top:0}},routes:[{path:'/',redirect:'/items'},{path:'/items',component:Items,meta:{title:'家中物品',description:'记下放在哪里、还剩多少，需要时就能找到'}},{path:'/reminders',component:Reminders,meta:{title:'提醒',description:'物品到期、库存补充和定期要做的事'}},{path:'/lists',component:Lists,meta:{title:'组合清单',description:'出门必带、旅行准备或穿衣搭配，逐一勾选'}},{path:'/ai',component:AiDaily,meta:{title:'AI 登记',description:'说说新添了什么，信息齐全后直接登记，可撤销最近一批'}},{path:'/ai/setup',component:AiSetup,meta:{title:'家庭初始化',description:'按房间整理收纳位置，先核对草稿再确认新增'}},{path:'/settings',component:Settings,meta:{title:'设置',description:'收纳资料、分类字段、家庭共享和数据备份'}},{path:'/join/:token',component:Join,meta:{title:'加入家庭',description:'一起整理同一个家庭的物品'}},{path:'/:pathMatch(.*)*',redirect:'/items'}]})
async function boot(){
 const token=isAndroid?null:new URLSearchParams(location.hash.slice(1)).get('owner')
 if(token){history.replaceState(null,'',location.pathname+location.search);const r=await fetch('/api/v1/auth/owner',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token})});if(!r.ok)throw new Error('管理端初始化失败，请关闭后重新打开应用')}
 createApp(App).use(router).mount('#app')
 if(isAndroid){
  const openReminder=async()=>{try{const result=await getNotificationRoute();if(result.route==='/reminders')await router.push('/reminders')}catch{/* Notification routing must not prevent offline use. */}}
  window.addEventListener('household-notification',()=>{void openReminder()})
  await router.isReady();await openReminder()
 }
}
boot().catch(e=>{document.querySelector('#app')!.textContent=e.message})
