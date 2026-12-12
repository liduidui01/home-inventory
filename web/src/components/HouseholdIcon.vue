<script lang="ts">
export type HouseholdIconName =
  | 'assistant' | 'search' | 'home' | 'items' | 'reminders' | 'lists' | 'settings'
  | 'expiry' | 'expired' | 'low' | 'archive'
</script>

<script setup lang="ts">
withDefaults(defineProps<{ name: HouseholdIconName; size?: number }>(), { size: 24 })
</script>

<template>
  <svg :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">
    <g v-if="name === 'assistant'">
      <path d="M3 7.5A4.5 4.5 0 0 1 7.5 3h9A4.5 4.5 0 0 1 21 7.5v5a4.5 4.5 0 0 1-4.5 4.5H9l-5.5 3v-5.5A4.5 4.5 0 0 1 3 12.5Z"
        fill="currentColor" fill-opacity=".16"/>
      <path d="M7.5 10h.1m4.4 0h.1m4.4 0h.1" stroke-width="2.5"/>
    </g>
    <g v-else-if="name === 'search'">
      <circle cx="10" cy="10" r="7" fill="currentColor" fill-opacity=".16"/>
      <path d="m15 15 6 6" stroke-width="2.8"/>
      <path d="M6.7 10A3.3 3.3 0 0 1 10 6.7"/>
    </g>
    <g v-else-if="name === 'home'">
      <path d="m2.8 10 8-6.7a1.8 1.8 0 0 1 2.4 0l8 6.7H19v7.8a2.2 2.2 0 0 1-2.2 2.2H7.2A2.2 2.2 0 0 1 5 17.8V10Z"
        fill="currentColor" fill-opacity=".16"/>
      <rect x="8" y="13" width="8" height="4.5" rx="1.35" fill="currentColor" fill-opacity=".26" stroke="none"/>
      <path d="M11 15h2"/>
    </g>
    <g v-else-if="name === 'items'">
      <path d="M9.5 10.5v-5a2 2 0 0 1 2-2H18a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2h-3.5v-1a2 2 0 0 0-2-2Z"
        fill="currentColor" fill-opacity=".24"/>
      <path d="M14 7h2"/>
      <rect x="3.5" y="10.5" width="11" height="10" rx="2" fill="currentColor" fill-opacity=".14"/>
      <path d="M7.5 14h3"/>
    </g>
    <g v-else-if="name === 'reminders' || name === 'expiry'">
      <rect x="3" y="5" width="17.5" height="15" rx="3" fill="currentColor" fill-opacity=".16"/>
      <path d="M3 9h17.5M8 3v3.5M15.5 3v3.5"/>
      <path v-if="name === 'reminders'" d="m8.5 14 2.2 2.2 4.3-4.4" stroke-width="2"/>
      <g v-else>
        <circle cx="15.5" cy="15" r="3.2"/>
        <path d="M15.5 13.5v1.8h1.2M7 13h2m-2 4h2" stroke-width="1.4"/>
      </g>
    </g>
    <g v-else-if="name === 'lists'">
      <rect x="5" y="5" width="14" height="16" rx="2.5" fill="currentColor" fill-opacity=".16"/>
      <rect x="9" y="3" width="6" height="4" rx="1.3" fill="currentColor" stroke="none"/>
      <path d="m8.5 12.7 2.3 2.3 4.7-4.7M9 17.5h6"/>
    </g>
    <g v-else-if="name === 'settings'">
      <path d="M3.5 7h5m5 0h7M3.5 17h7m5 0h5"/>
      <circle cx="11" cy="7" r="2.5" fill="currentColor" fill-opacity=".18"/>
      <circle cx="13" cy="17" r="2.5" fill="currentColor" fill-opacity=".18"/>
    </g>
    <g v-else-if="name === 'expired'">
      <circle cx="12" cy="12" r="8.8" fill="currentColor" fill-opacity=".16"/>
      <path d="M12 7.5v5m0 3.7h.01" stroke-width="2.1"/>
    </g>
    <g v-else-if="name === 'low'">
      <path d="M4.5 10.5h15v7.7a2.3 2.3 0 0 1-2.3 2.3H6.8a2.3 2.3 0 0 1-2.3-2.3Z"
        fill="currentColor" fill-opacity=".16"/>
      <path d="M4.5 10.5 2.8 7l6.7-3.2 2.5 3 2.5-3L21.2 7l-1.7 3.5M12 7v3.5m-3 5h6"/>
    </g>
    <g v-else>
      <path d="M5 9h14v8.5a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3Z" fill="currentColor" fill-opacity=".16"/>
      <rect x="3" y="4" width="18" height="6" rx="2" fill="currentColor" fill-opacity=".24"/>
      <path d="M9.5 14.5h5"/>
    </g>
  </svg>
</template>
