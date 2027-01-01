<script setup lang="ts">
import {computed} from 'vue'
import {text} from '../locale'
import {prettyBytes,type FileItem} from '../model'
import {qualities,surfaces,summary,type Quality} from '../quality'

const props=defineProps<{targets:FileItem[],disabled?:boolean,compact?:boolean}>()
const value=defineModel<Quality>()
const plan=computed(()=>summary(props.targets,value.value))
const selected=computed(()=>plan.value.active&&surfaces[plan.value.active])
const label=(k:Quality)=>k==='standard'?text('标准','Standard'):k==='qhd'?'1440p':'4K'
</script>
<template>
 <div class="quality stack gap8" :class="{compact}">
  <div class="spread gap8">
   <h4>{{text('输出画质','Output quality')}}</h4>
   <small v-if="plan.count" class="muted">{{plan.count>1?text('合计 ','Total '):''}}{{prettyBytes(plan.bytes)}}</small>
  </div>
  <div v-if="plan.count" class="segment wide" role="group" :aria-label="text('输出画质','Output quality')">
   <button v-if="plan.mixed" :class="{active:!plan.active}" :disabled="disabled" :aria-pressed="!plan.active"
     data-quality="auto" @click="value=undefined">{{text('各自保留','Keep each')}}</button>
   <button v-for="k of qualities" :key="k" :class="{active:plan.active===k}" :disabled="disabled"
     :data-quality="k" :aria-pressed="plan.active===k" @click="value=k">{{label(k)}}</button>
  </div>
  <div v-if="plan.count" class="small muted output">
   <span v-if="selected" class="race">{{selected.width}} × {{selected.height}} · {{selected.format}}</span>
   <span v-else>{{text('保留每个目标的当前规格','Keep each target’s current format')}}</span>
   <span v-if="!compact">{{plan.active==='standard'?
    text('优化压缩，节省空间。','Optimised compression saves space.'):
    text('按游戏分辨率选择。高清占用更多空间。','Match the game resolution. HD uses more space.')}}</span>
   <span v-else-if="plan.active&&plan.active!=='standard'">{{text('建议与游戏分辨率一致','Match game resolution')}}</span>
  </div>
  <p v-if="plan.fixed" class="small muted">{{text('另有 '+plan.fixed+' 份特殊纹理保持原规格。',plan.fixed+' nonstandard target(s) keep their format.')}}</p>
 </div>
</template>
<style scoped>
.quality .output{display:flex;flex-direction:column;gap:4px}
.quality .race{color:var(--body)}
.quality .segment button{padding-inline:6px;flex:1 0 auto}
.quality.compact{display:flex;flex-flow:row wrap;align-items:center;gap:7px 16px}
.compact .spread{gap:12px}
.compact .segment{flex:0 1 auto;min-width:252px}
.compact .output{flex:1 1 164px;gap:2px}
</style>
