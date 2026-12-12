<script setup lang="ts">
import { computed, ref } from 'vue'
import { Info, ChevronRight, FileUp, Plus } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import { state } from '../store'
import { useItemMatcher } from '../lib/item-matcher'
import CottageBanner from './CottageBanner.vue'
import RecentItems from './RecentItems.vue'
import SearchBox from './SearchBox.vue'
import HouseholdIcon from './HouseholdIcon.vue'

defineProps<{message: string}>()
const router = useRouter()
const query = ref('')
const match = useItemMatcher(() => state.value.items, query)
const active = computed(() => state.value.items.filter(item => !item.archived_at))
const matches = computed(() => active.value.filter(match.value))
const inventoryLink = computed(() => ({path: '/items', query: {q: query.value.trim() || undefined}}))
function search(event: KeyboardEvent){
 if(event.isComposing || event.key !== 'Enter' || !(event.target instanceof HTMLInputElement)) return
 event.preventDefault()
 void router.push(inventoryLink.value)
}
</script>

<template>
 <div class="local-finder">
  <CottageBanner>
   <p><HouseholdIcon name="items" :size="19"/>本机库存 · {{active.length}} 条物品</p>
   <h2>今天想找什么？</h2>
   <SearchBox v-model="query" name="local-search" label="搜索本机库存" placeholder="输入物品名称、位置或标签" @keydown="search"/>
  </CottageBanner>
  <div class="local-tools">
   <RouterLink class="button primary" to="/items?add=1"><Plus :size="19"/>新增物品</RouterLink>
   <RouterLink class="button secondary" to="/reminders"><HouseholdIcon name="reminders" :size="19"/>查看待办</RouterLink>
   <RouterLink class="button secondary" to="/settings?section=data"><FileUp :size="18"/>文件导入</RouterLink>
  </div>
  <section class="local-results">
   <header>
    <h3 role="status">{{query.trim()?'找到 '+matches.length+' 条物品':'最近的物品'}}</h3>
    <RouterLink :to="inventoryLink">{{query.trim()?'查看全部结果':'打开物品'}}<ChevronRight :size="16"/></RouterLink>
   </header>
   <RecentItems v-if="matches.length" :items="matches.slice(0,5)"/>
   <p v-else>{{active.length?'换个关键词，或清除搜索再试。':'还没有在库物品。点「新增物品」记下第一件吧。'}}</p>
  </section>
  <p class="local-info"><Info :size="16"/>{{message}}</p>
 </div>
</template>

<style scoped>
.local-finder { min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 4px 5px 14px; }
.home-welcome p { display: flex; gap: 6px; align-items: center; font-size: 14px; margin: 0 0 8px; font-weight: 700; }
.home-welcome h2 { font-size: clamp(28px,3.2vw,42px); margin: 0 0 18px; line-height: 1.35; }
.local-finder .search-field { max-width: 420px; min-width: 0; box-shadow: var(--shadow-soft); border-radius: 28px; height: 52px; }
.local-finder .search-field:focus-within { box-shadow: 0 0 0 2px var(--focus); }
.local-tools { display: flex; flex-wrap: wrap; align-items: center; margin: 18px 0; gap: 10px; }
.local-results { padding: 4px 22px 8px; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); box-shadow: var(--shadow-soft); }
.local-results header { display: flex; justify-content: space-between; align-items: center; min-height: 54px; }
.local-results h3 { margin: 0; font-size: 18px; }
.local-results a { display: inline-flex; align-items: center; min-height: 44px; color: var(--accent-strong); text-decoration: none; font-size: 14px; font-weight: 700; }
.local-results a:hover { text-decoration: underline; }
.local-info, .local-results p { font-size: 14px; color: var(--muted); }
.local-info { display: flex; gap: 5px; margin: 18px 6px 0; align-items: baseline; }
.local-info svg { flex: none; align-self: start; margin-top: 3px; }
@media(max-width:767px) {
 .local-finder .home-welcome { padding-bottom: 62px; min-height: 222px; }
 .local-finder .home-welcome :deep(img) { bottom: 51px; }
 .local-finder .home-welcome::before { content:""; position:absolute; inset:auto 0 0; height:51px; background:#bfe878; z-index:-1; }
 [data-system-theme=dark] .home-welcome::before { filter: brightness(.77) saturate(.83); }
 .home-welcome h2 { font-size: clamp(18px,5vw,27px); margin: 0; }
 .home-welcome p { font-size: 12px; }
 .local-finder .search-field { position: absolute; left: 12px; right: 12px; bottom: 12px; max-width: none; height: 48px; }
 .local-tools { gap: 6px; margin: 14px 0; }
 .local-tools .button { flex: 1; font-size: 13px; padding-inline: 4px; gap: 4px; white-space: nowrap; }
 .local-results { padding-inline: 12px; }
 .local-results h3 { font-size: 16px; }
}
@media(max-width:359px) { .local-tools .button > svg { display:none; } }
</style>
