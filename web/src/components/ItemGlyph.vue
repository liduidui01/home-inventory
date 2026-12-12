<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{ category: string }>()
const tones: Record<string, string> = {
 食品: 'yellow', 日用品: 'blue', 衣物: 'red', 药品: 'green', 工具: 'green', 家电: 'blue',
}
const tone = computed(() => Object.prototype.hasOwnProperty.call(tones,props.category) ? tones[props.category] : 'yellow')
</script>

<template>
 <span class="item-glyph" :data-tone="tone" aria-hidden="true">
  <svg viewBox="0 0 32 32" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
   <g v-if="category==='食品'" stroke="#914827">
    <path d="M6 16C0 11 6 4 16 4s16 7 10 12v9q0 3-3 3H9q-3 0-3-3Z" fill="#f39a43"/>
    <path d="M9 15C4 11 10 7 16 7s12 4 7 8v9H9Z" fill="#fff0b2" stroke="none"/>
    <path d="M12 16v2m8-2v2m-5 2h2"/>
   </g>
   <g v-else-if="category==='衣物'" stroke="#993d58">
    <path d="m11 5-4 1-5 8 5 3 2-3v13h14V14l2 3 5-3-5-8-4-1Z" fill="#ff8791"/>
    <path d="M11 5a5 5 0 0 0 10 0Z" fill="#fff"/>
    <path d="M17 14h4v3l-2 1-2-1Z" fill="#ffe1ae" stroke-width="1.1"/>
   </g>
   <g v-else-if="category==='日用品'" stroke="#286298">
    <path d="M16 9V4h9m-4 5H11m2 0v4m6-4v4"/>
    <rect x="7" y="12" width="18" height="16" rx="5" fill="#70ccf1"/>
    <path d="M16 15q-8 9 0 10 8-1 0-10" fill="#fffeec" stroke="none"/>
   </g>
   <g v-else-if="category==='工具'" stroke="#276451" transform="rotate(38 16 16)">
    <path d="M13 5a6 6 0 1 0 6 0v6h-6Z" fill="#fffbe9"/>
    <path d="M14 16h4v10h-4Z" fill="#92dbcb"/>
    <rect x="12" y="19" width="8" height="11" rx="3" fill="#55b590"/>
   </g>
   <g v-else-if="category==='药品'" stroke="#306852">
    <rect x="4" y="8" width="24" height="19" rx="5" fill="#69c5a6"/>
    <path d="M11 8V5h10v3"/><path d="M16 13v9m-4.5-4.5h9" stroke="#fff" stroke-width="3.5"/>
   </g>
   <g v-else-if="category==='家电'" stroke="#286298">
    <rect x="6" y="4" width="20" height="24" rx="3" fill="#91cef6"/>
    <circle cx="16" cy="18" r="6" fill="#fff"/><path d="M10 8h3m8 0h1"/>
   </g>
   <g v-else stroke="#945536">
    <rect x="5" y="10" width="22" height="16" rx="3" fill="#ffb94b"/>
    <rect x="3.5" y="6" width="25" height="8" rx="2.5" fill="#ffdf97"/>
    <path d="M13 19h6"/>
   </g>
  </svg>
 </span>
</template>
<style scoped>
.item-glyph {
 display: inline-grid;
 place-items: center;
 flex: none;
 width: var(--glyph-size, 44px);
 height: var(--glyph-size, 44px);
 border-radius: 31%;
 background: var(--tone-surface);
}
.item-glyph svg { width: 72%; height: 72%; }
</style>
