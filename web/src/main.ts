import { createApp } from 'vue'
import { createRouter,createWebHistory,createWebHashHistory } from 'vue-router'
import App from './App.vue'
import {isAndroid,getNotificationRoute} from './platform'
import Items from './views/Items.vue'
import Home from './views/Home.vue'
import MobileHub from './views/MobileHub.vue'
import Reminders from './views/Reminders.vue'
import Lists from './views/Lists.vue'
import Settings from './views/Settings.vue'
import Join from './views/Join.vue'
import AiDaily from './views/AiDaily.vue'
import './style.css'
import './v160-shell.css'
import './v170-ai.css'
import './v180-assistant.css'
import './v180-mobile.css'
import './v181-ai.css'
const router=createRouter({history:isAndroid?createWebHashHistory():createWebHistory(),scrollBehavior(_to,_from,saved){return saved||{top:0}},routes:[{path:'/',redirect:isAndroid?'/home':'/items'},{path:'/home',component:Home,meta:{title:'收纳首页'}},{path:'/apps',component:MobileHub,meta:{title:'应用',description:'家里的收纳工具'}},{path:'/mine',component:MobileHub,meta:{title:'我的',description:'本机设置与家庭资料'}},{path:'/items',component:Items,meta:{title:isAndroid?'物品列表':'家中物品',description:'记下放在哪里、还剩多少，需要时就能找到'}},{path:'/reminders',component:Reminders,meta:{title:'提醒',description:'物品到期、库存补充和定期要做的事'}},{path:'/lists',component:Lists,meta:{title:'组合清单',description:'出门必带、旅行准备或穿衣搭配，逐一勾选'}},{path:'/assistant',component:AiDaily,props:route=>({mode:route.query.task==='setup'?'setup':route.query.task==='organize'?'organize':'daily'}),meta:{title:'AI 助手',description:'登记新物品，或一起整理家里的收纳位置'}},{path:'/ai',redirect:'/assistant'},{path:'/ai/setup',redirect:'/assistant?task=setup'},{path:'/settings',component:Settings,meta:{title:'设置',description:'收纳资料、分类字段、家庭共享和数据备份'}},{path:'/join/:token',component:Join,meta:{title:'加入家庭',description:'一起整理同一个家庭的物品'}},{path:'/:pathMatch(.*)*',redirect:'/items'}]})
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
