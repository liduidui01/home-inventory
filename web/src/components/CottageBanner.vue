<script setup lang="ts">
import cottage from '../assets/pantry-cover.svg'
</script>

<template>
 <header class="home-welcome">
  <div class="home-welcome-copy"><slot/></div>
  <img :src="cottage" alt="" width="960" height="167" draggable="false"/>
 </header>
</template>

<style scoped>
.home-welcome {
 position: relative;
 isolation: isolate;
 display: flex;
 align-items: center;
 min-height: clamp(210px, 19vw, 254px);
 overflow: hidden;
 border-radius: var(--radius-feature);
 background: linear-gradient(115deg, #e6fbff, #bdeefc 58%, #91dcfa);
 color: #233750;
}
.home-welcome::after {
 content: "";
 position: absolute;
 pointer-events: none;
 z-index: -2;
 width: clamp(34px,4.2vw,60px); aspect-ratio: 1;
 border-radius: 50%; top: 12%; right: 38%;
 background: #ffda64;
 box-shadow: 0 0 0 8px #ffffff40;
}
.home-welcome-copy {
 padding: 26px 0 36px clamp(22px,3.6vw,46px);
 width: 51%;
 overflow-wrap: anywhere;
}
img {
 position: absolute;
 bottom: 0; right: 0; z-index: -1;
 width: 159%; height: 100%; max-width: none;
 object-fit: contain; object-position: right bottom;
 pointer-events: none;
}
[data-system-theme=dark] .home-welcome {
 background: linear-gradient(115deg,#303753,#293458 56%,#395787);
 color: var(--ink);
}
[data-system-theme=dark] .home-welcome::after { background:#fff6b7; box-shadow:0 0 22px #ffeaa080; }
[data-system-theme=dark] .home-welcome img { filter: brightness(.77) saturate(.83); }
@media(max-width: 767px) {
 .home-welcome { min-height: 170px; border-radius: 22px; }
 .home-welcome-copy { width: 57%; padding: 18px 0 24px 17px; }
 .home-welcome img { width: 195%; right: -9%; }
 .home-welcome::after { top: 14%; right: 15%; width: 28px; box-shadow: 0 0 0 5px #ffffff40; }
}
@media(min-width: 540px) and (max-width: 767px) {
 .home-welcome img { width: 156%; right: 0; }
 .home-welcome::after { right: 37%; }
}
</style>
