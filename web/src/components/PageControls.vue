<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ChevronLeft, ChevronRight,ChevronsLeft,ChevronsRight } from 'lucide-vue-next'
const props = withDefaults(defineProps<{page:number;total:number;pageSize:number;label:string;disabled?:boolean}>(), {disabled:false})
const emit = defineEmits<{'update:page':[page:number]}>()
const navigation = ref<HTMLElement>()
const pages = computed(() => Math.max(1,Math.ceil(props.total/props.pageSize)))
watch(pages, value => { if (props.page > value) emit('update:page',value) })
async function change(page:number) {
  if (props.disabled || page < 1 || page > pages.value) return
  emit('update:page',page)
  await nextTick()
  const container=navigation.value?.closest('dialog,section')
  const heading=container?.querySelector<HTMLElement>('h2')
  if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true})}
  if(container instanceof HTMLDialogElement)container.scrollTo({top:0,behavior:'auto'})
  else heading?.scrollIntoView({block:'start',behavior:'auto'})
}
</script>
<template><nav v-if="pages>1" ref="navigation" class="list-pagination" :aria-label="`${label}分页`"><span>第 {{(page-1)*pageSize+1}}–{{Math.min(page*pageSize,total)}} 条，共 {{total}} 条</span><div><button class="button secondary compact" :disabled="disabled||page===1" :aria-label="`首页${label}`" @click="change(1)"><ChevronsLeft :size="16" aria-hidden="true"/>首页</button><button class="button secondary compact" :disabled="disabled||page===1" :aria-label="`上一页${label}`" @click="change(page-1)"><ChevronLeft :size="16" aria-hidden="true"/>上一页</button><span aria-live="polite">{{page}} / {{pages}}</span><button class="button secondary compact" :disabled="disabled||page===pages" :aria-label="`下一页${label}`" @click="change(page+1)">下一页<ChevronRight :size="16" aria-hidden="true"/></button><button class="button secondary compact" :disabled="disabled||page===pages" :aria-label="`尾页${label}`" @click="change(pages)">尾页<ChevronsRight :size="16" aria-hidden="true"/></button></div></nav></template>
