<script lang="ts">
import MarkdownIt from 'markdown-it'

const markdown=new MarkdownIt({html:false,linkify:false,breaks:true}).disable('image')
markdown.validateLink=url=>/^https?:\/\//iu.test(url)
const openLink=markdown.renderer.rules.link_open
markdown.renderer.rules.link_open=(tokens,index,options,env,renderer)=>{
 const token=tokens[index]!
 token.attrSet('target','_blank')
 token.attrSet('rel','noopener noreferrer')
 return openLink?openLink(tokens,index,options,env,renderer):renderer.renderToken(tokens,index,options)
}
</script>

<script setup lang="ts">
import {computed} from 'vue'
const props=defineProps<{content:string}>()
const rendered=computed(()=>markdown.render(props.content))
</script>

<template>
 <div class="android-answer-markdown" data-android-selectable v-html="rendered"/>
</template>

<style scoped>
.android-answer-markdown {min-width:0;color:var(--android-ink);font-size:1rem;line-height:1.65;overflow-wrap:anywhere;}
.android-answer-markdown :deep(p) {margin:0 0 .64em;}
.android-answer-markdown :deep(ul),.android-answer-markdown :deep(ol) {margin:.4em 0 .75em;padding-inline-start:1.5em;}
.android-answer-markdown :deep(li+li) {margin-top:.28em;}
.android-answer-markdown :deep(li p) {margin-bottom:.25em;}
.android-answer-markdown :deep(h1),.android-answer-markdown :deep(h2),.android-answer-markdown :deep(h3) {font-size:1.12em;line-height:1.45;margin:.8em 0 .4em;}
.android-answer-markdown :deep(blockquote) {margin:.6em 0;padding:0 .8em;border-left:3px solid var(--android-rule);color:var(--android-muted);}
.android-answer-markdown :deep(pre),.android-answer-markdown :deep(table) {display:block;max-width:100%;overflow-x:auto;margin:.5em 0 .85em;}
.android-answer-markdown :deep(pre) {padding:.65em .85em;background:var(--android-tint);border-radius:8px;white-space:pre;}
.android-answer-markdown :deep(code) {font-size:.88em;}
.android-answer-markdown :deep(table) {border-collapse:collapse;}
.android-answer-markdown :deep(th),.android-answer-markdown :deep(td) {padding:.32em .6em;border:1px solid var(--android-rule);vertical-align:top;}
.android-answer-markdown :deep(th) {background:var(--android-tint);}
.android-answer-markdown :deep(> :last-child) {margin-bottom:0;}
</style>
