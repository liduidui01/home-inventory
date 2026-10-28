<script setup lang="ts">
import { onMounted,ref } from 'vue'
import { useRoute,useRouter } from 'vue-router'
import { api,load,messageOf } from '../store'
const route=useRoute(),router=useRouter(),invitation=ref<{name:string;family_name:string}>(),error=ref(''),busy=ref(false)
onMounted(async()=>{try{invitation.value=await api('/invitations/'+route.params.token)}catch(e){error.value=messageOf(e)}})
async function join(){busy.value=true;try{await api('/invitations/'+route.params.token,'POST');await load();router.push('/items')}catch(e){error.value=messageOf(e)}finally{busy.value=false}}
</script>
<template><section class="panel"><p v-if="error" class="field-error" role="alert">{{error}}</p><template v-if="invitation"><h2>以“{{invitation.name}}”加入 {{invitation.family_name}}</h2><p>加入后，与家人共用物品、提醒和组合清单。修改记录会显示你的昵称。</p><button class="button primary" :disabled="busy" @click="join">{{busy?'正在加入…':'加入这个家庭'}}</button></template><p v-else-if="!error" role="status">正在读取邀请…</p></section></template>
