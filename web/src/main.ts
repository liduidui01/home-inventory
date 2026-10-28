import { createApp } from 'vue'
import { createRouter,createWebHistory } from 'vue-router'
import App from './App.vue'
import Items from './views/Items.vue'
import Reminders from './views/Reminders.vue'
import Lists from './views/Lists.vue'
import Settings from './views/Settings.vue'
import Join from './views/Join.vue'
import './style.css'
const router=createRouter({history:createWebHistory(),scrollBehavior(){return {top:0}},routes:[{path:'/',redirect:'/items'},{path:'/items',component:Items,meta:{title:'家中物品',description:'记下放在哪里、还剩多少，需要时就能找到'}},{path:'/reminders',component:Reminders,meta:{title:'提醒',description:'物品到期、库存补充和定期要做的事'}},{path:'/lists',component:Lists,meta:{title:'组合清单',description:'出门必带、旅行准备或穿衣搭配，逐一勾选'}},{path:'/settings',component:Settings,meta:{title:'设置',description:'收纳资料、分类字段、家庭共享和数据备份'}},{path:'/join/:token',component:Join,meta:{title:'加入家庭',description:'一起整理同一个家庭的物品'}},{path:'/:pathMatch(.*)*',redirect:'/items'}]})
createApp(App).use(router).mount('#app')
