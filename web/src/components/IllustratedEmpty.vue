<script setup lang="ts">
defineProps<{art:string;title:string;description:string}>()
</script>

<template>
 <div class="empty-state illustrated-empty">
  <div class="illustrated-empty-layout">
   <div class="illustrated-empty-copy">
    <h2>{{title}}</h2>
    <p>{{description}}</p>
    <slot/>
   </div>
   <img :src="art" width="480" height="320" alt="" decoding="async"/>
  </div>
 </div>
</template>

<style scoped>
.illustrated-empty{border:1px solid var(--line);min-height:0;padding:clamp(20px,4vw,44px);text-align:start}
.illustrated-empty-layout{width:min(100%,708px);display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);align-items:center;gap:clamp(16px,3vw,32px)}
.illustrated-empty-copy{min-width:0}
.illustrated-empty h2{margin:0 0 6px;font-size:clamp(1.125rem,1.8vw,1.375rem);line-height:1.4}
.illustrated-empty p{margin:0 0 16px;line-height:1.7}
.illustrated-empty img{display:block;width:100%;height:auto;aspect-ratio:1.6;object-fit:contain;border-radius:var(--illustration-radius);background:var(--illustration-surface)}
@media(max-width:600px){
 .illustrated-empty{padding:16px}
 .illustrated-empty-layout{grid-template-columns:minmax(0,1fr);gap:16px}
 .illustrated-empty img{grid-row:1;aspect-ratio:2.7;max-height:126px}
 .illustrated-empty p{margin-bottom:12px}
}
@media(max-width:600px) and (max-height:520px){.illustrated-empty img{max-height:94px}}
</style>
