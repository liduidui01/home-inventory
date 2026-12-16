<script setup lang="ts">
import {ChevronDown,MapPin} from 'lucide-vue-next'
import type {RouteLocationRaw} from 'vue-router'
import ItemGlyph from '../components/ItemGlyph.vue'
import ItemPhoto from '../components/ItemPhoto.vue'
import type {Item} from '../types'
import {due} from './timeline'

defineProps<{row:Item;to:RouteLocationRaw;subtitle:string;disabled:boolean}>()
defineEmits<{adjust:[]}>()
</script>

<template>
 <div class="android-row android-stock-row">
  <RouterLink :to="to" class="stock-main">
   <ItemPhoto v-if="row.photo_hash" class="android-thumb" :id="row.id" :hash="row.photo_hash" :name="row.name" thumbnail/>
   <ItemGlyph v-else :category="row.category"/>
   <span class="android-row-copy">
    <strong>{{row.name}}</strong>
    <small v-if="row.location"><MapPin :size="13" aria-hidden="true"/>{{row.location}}</small>
    <small v-else-if="subtitle">{{subtitle}}</small>
    <small v-if="due(row)" class="expiry">{{due(row)}}</small>
   </span>
   <span v-if="row.archived_at" class="android-stock-amount">{{row.quantity}} {{row.unit}}</span>
  </RouterLink>
  <button v-if="!row.archived_at" class="android-stock-amount" type="button" :disabled="disabled"
   :aria-label="row.name+'，剩余 '+row.quantity+' '+row.unit+'，用掉或补货'" aria-haspopup="dialog" @click="$emit('adjust')">
   <span>{{row.quantity}} {{row.unit}}<small v-if="row.low_stock">需要补货</small></span>
   <ChevronDown :size="15" aria-hidden="true"/>
  </button>
 </div>
</template>

<style scoped>
.stock-main {display:flex;align-items:center;gap:10px;min-height:48px;min-width:0;flex:1;color:var(--ink);text-decoration:none}
.stock-main small svg {vertical-align:-2px;margin-right:3px}
.stock-main .expiry {color:var(--danger-ink);font-weight:650}
button.android-stock-amount {justify-content:center;min-width:68px;min-height:48px;padding:4px 7px 4px 10px;background:var(--surface);border:0;border-radius:17px;color:var(--muted)}
button.android-stock-amount:active {background:var(--accent-soft)}
.android-stock-amount span {min-width:0}
</style>
