import { createApp } from 'vue'
import { createRouter,createWebHistory,createWebHashHistory } from 'vue-router'
import App from './App.vue'
import {isAndroid,hasAssistantHost,getNotificationRoute} from './platform'
import Items from './views/Items.vue'
import Home from './views/Home.vue'
import Reminders from './views/Reminders.vue'
import Lists from './views/Lists.vue'
import AiDaily from './views/AiDaily.vue'
import LocalSearch from './views/LocalSearch.vue'
import './style.css'
import './shell.css'
import './v170-ai.css'
import './assistant.css'
import './mobile.css'
import './theme.css'
import './motion.css'
import './brand-theme.css'
import './web-theme.css'
import {installSystemTheme} from './lib/system-theme'

installSystemTheme()
// Keep frequent navigation synchronous. Load the settings tools after the first paint.
const Settings=()=>import('./views/Settings.vue')
const localPreview=import.meta.env.MODE==='local-preview'
const router=createRouter({
 history:isAndroid||localPreview?createWebHashHistory():createWebHistory(),
 scrollBehavior(to,from,saved){
  if(to.path.startsWith('/items')&&from.path.startsWith('/items'))return false
  return saved||(to.hash==='#backup-settings'?{el:to.hash,top:16}:{top:0})
 },
 routes:[
  {path:'/',redirect:localPreview?'/home':'/assistant'},
  {path:'/home',component:Home,meta:{title:'概览'}},
  {path:'/apps',redirect:'/home'},
  {path:'/mine',redirect:'/settings'},
  {path:'/items',component:Items,meta:{title:'物品',description:'记下放在哪里、还剩多少，需要时就能找到'}},
  {path:'/items/:id(\\d+)',component:Items,meta:{title:'物品详情'}},
  {path:'/reminders',component:Reminders,meta:{title:'待办',description:'物品到期、库存补充和定期要做的事'}},
  {path:'/lists',component:Lists,meta:{title:'清单',description:'出门必带、旅行准备或穿衣搭配，逐一勾选'}},
  {path:'/assistant',component:hasAssistantHost?AiDaily:LocalSearch,props:hasAssistantHost?route=>({mode:route.query.task==='setup'?'setup':route.query.task==='organize'?'organize':'daily'}):false,meta:{title:hasAssistantHost?'AI 助手':'查找',description:hasAssistantHost?'登记新物品，或一起整理家里的收纳位置':'搜索本机的物品、位置和标签'}},
  {path:'/ai',redirect:'/assistant'},
  {path:'/ai/setup',redirect:'/assistant?task=setup'},
  {path:'/settings',component:Settings,meta:{title:'设置',description:'收纳资料、署名、设备传输和备份'}},
  {path:'/join/:token',redirect:'/settings?section=devices'},
  {path:'/:pathMatch(.*)*',redirect:'/items'},
 ]
})
async function boot(){
 const token=isAndroid?null:new URLSearchParams(location.hash.slice(1)).get('owner')
 if(token){history.replaceState(null,'',location.pathname+location.search);const r=await fetch('/api/v1/auth/owner',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token})});if(!r.ok)throw new Error('管理端初始化失败，请关闭后重新打开应用')}
 createApp(App).use(router).mount('#app')
 if('requestIdleCallback' in window)void router.isReady().then(()=>{
  if(router.currentRoute.value.path!=='/settings')window.requestIdleCallback(()=>{void Settings().catch(()=>{})})
 })
 if(isAndroid){
  const openReminder=async()=>{try{const result=await getNotificationRoute();if(result.route==='/reminders')await router.push('/reminders')}catch{/* Notification routing must not prevent offline use. */}}
  window.addEventListener('household-notification',()=>{void openReminder()})
  await router.isReady();await openReminder()
 }
}
boot().catch(e=>{document.querySelector('#app')!.textContent=e.message})
