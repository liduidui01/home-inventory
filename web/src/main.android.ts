// Legacy WebView shims must run before Vue is loaded.
import './android-polyfills'
import {createApp} from 'vue'
import {createRouter,createWebHashHistory} from 'vue-router'
import {getNotificationRoute} from './platform'
import AndroidApp from './android/AndroidApp.vue'
import './style.css'
import './shell.css'
import './v170-ai.css'
import './assistant.css'
import './mobile.css'
import './android/android.css'
import './theme.css'
import './motion.css'
import './brand-theme.css'
import {installSystemTheme} from './lib/system-theme'

installSystemTheme()

const scrollByPage = new Map<string,number>()
const tabPath = (path:string) => path.startsWith('/items/') ? '/items' : path
const router = createRouter({
 history:createWebHashHistory(),
 scrollBehavior(to,from,saved){
  if(tabPath(to.path)===tabPath(from.path))return false
  return saved || (to.hash==='#backup-settings' ? {el:to.hash,top:16} : {top:scrollByPage.get(tabPath(to.path))||0})
 },
 routes:[
  {path:'/',redirect:'/reminders'},
  {path:'/home',redirect:'/reminders'},
  {path:'/apps',redirect:'/reminders'},
  {path:'/lists/:rest(.*)*',redirect:'/reminders'},
  {path:'/reminders',component:()=>import('./android/AndroidToday.vue'),meta:{title:'待办'}},
  {path:'/reminders/edit',component:()=>import('./views/Reminders.vue'),props:{androidEditor:true},meta:{title:'编辑待办'}},
  {path:'/items',component:()=>import('./android/AndroidItems.vue'),meta:{title:'物品'},children:[
   {path:':id(\\d+)',name:'android-item-detail',children:[
    {path:'edit',name:'android-item-edit',component:()=>import('./views/Items.vue'),props:{androidEditor:true},meta:{title:'编辑物品'}},
   ]},
  ]},
  {path:'/assistant/:pane(chat)?',component:()=>import('./views/AiDaily.vue'),props:route=>({androidWorkspace:true,mode:route.query.task==='setup'?'setup':route.query.task==='organize'?'organize':'daily'}),meta:{title:'助手'}},
  {path:'/settings',component:()=>import('./views/Settings.vue'),props:{androidWorkspace:true},meta:{title:'设置'}},
  {path:'/mine',redirect:'/settings'},
  {path:'/ai',redirect:'/assistant'},
  {path:'/ai/setup',redirect:'/assistant?task=setup'},
  {path:'/join/:token',redirect:'/settings?section=devices'},
  {path:'/:pathMatch(.*)*',redirect:'/reminders'},
 ],
})
router.beforeEach((to,from)=>{
 if(to.path==='/settings'&&to.query.section==='storage'){
  const {kind:_kind,...query}=to.query
  return {path:'/settings',query:{...query,section:'family'},replace:true}
 }
 if(to.path==='/assistant'&&(to.query.prompt||to.query.task||to.query.start||to.query.session))return {path:'/assistant/chat',query:to.query}
 const base=tabPath(from.path)
 if(tabPath(to.path)!==base)scrollByPage.set(base,window.scrollY)
 if(to.path==='/items'&&(to.query.item||to.query.add||to.query.edit)){
  const {item,add:_add,edit,from:_from,quantity:_quantity,...query}=to.query
  const id=typeof item==='string'&&/^[1-9]\d*$/.test(item)?item:''
  return {path:id?'/items/'+id+(edit==='1'?'/edit':''):'/items',query,replace:true}
 }
 if(to.path==='/reminders'&&(to.query.add||to.query.edit)){
  const {add:_add,edit,...query}=to.query
  if(typeof edit==='string'&&/^[1-9]\d*$/.test(edit))return {path:'/reminders/edit',query:{...query,edit},replace:true}
  return {path:'/reminders',query,replace:true}
 }
 if(to.path==='/reminders/edit'&&!/^[1-9]\d*$/.test(String(to.query.edit||'')))return '/reminders'
})
async function openNotification(){
 try{
  const result=await getNotificationRoute()
  if(result.route==='/reminders')await router.push({path:'/reminders',query:{notification:'today'}})
 }catch{/* Offline use remains available if the host cannot supply a route. */}
}
createApp(AndroidApp).use(router).mount('#app')
window.addEventListener('household-notification',()=>{void openNotification()})
void router.isReady().then(openNotification)
