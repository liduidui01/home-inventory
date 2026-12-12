<script setup lang="ts">
import { MapPin } from 'lucide-vue-next'
import type {Item} from '../types'
import ItemPhoto from './ItemPhoto.vue'
import ItemGlyph from './ItemGlyph.vue'
defineProps<{items: Item[]}>()
</script>

<template>
 <div class="recent-grid">
  <RouterLink v-for="item in items" :key="item.id" class="recent-item" :to="'/items/'+item.id">
   <ItemPhoto v-if="item.photo_hash" :id="item.id" :hash="item.photo_hash" :name="item.name" thumbnail/>
   <ItemGlyph v-else :category="item.category"/>
   <strong>{{item.name}}</strong>
   <small><MapPin :size="14" aria-hidden="true"/>{{item.location||'未填写位置'}}</small>
   <span class="recent-quantity"><b>{{item.quantity}}</b> {{item.unit}}</span>
  </RouterLink>
 </div>
</template>

<style scoped>
.recent-grid { container-type: inline-size; }
.recent-item {
 display: grid;
 grid-template-columns: 40px minmax(0,1fr) auto;
 gap: 1px 12px;
 align-items: center;
 min-width: 0;
 min-height: 62px;
 padding: 8px 3px;
 border-top: 1px solid var(--line);
 font-size: 15px;
 text-decoration: none;
 overflow-wrap: anywhere;
 transition: background-color var(--motion-fast);
 --glyph-size: 40px;
}
.recent-item > :first-child { grid-row: 1/3; }
.recent-item :deep(.item-photo) { width: 40px; height: 40px; margin: 0; border-radius: 12px; }
.recent-item small { grid-column: 2; display: flex; align-items: center; gap: 4px; color: var(--muted); line-height: 1.5; }
.recent-item small svg { flex: none; }
.recent-quantity { grid-column: 3; grid-row: 1/3; max-width: 7em; text-align: right; font-variant-numeric: tabular-nums; font-size: 13px; }
.recent-quantity b { font-size: 18px; }
.recent-item:active { background: var(--accent-soft); }
@media(hover:hover) { .recent-item:hover { background: var(--surface-muted); } }
@container (min-width:440px) {
 .recent-item { grid-template-columns: 40px minmax(0,1fr) minmax(0,1fr) auto; }
 .recent-item > :first-child,.recent-item small,.recent-quantity { grid-area: auto; }
 .recent-item small { font-size: 13px; }
 .recent-quantity { min-width: 4.5em; }
}
</style>
