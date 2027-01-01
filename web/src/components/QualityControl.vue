<script setup lang="ts">
import {computed} from 'vue'
import {ChevronRight,RefreshCw} from 'lucide-vue-next'
import {text} from '../locale'
import type {FileItem} from '../model'
import {distribution,memoryLabel,qualities,qualityLabel,resolutionLabel,summary,
 type QualityChoice,type QualityPlan} from '../quality'

const props=defineProps<{targets:FileItem[],plan?:QualityPlan,disabled?:boolean,compact?:boolean,
 pending?:boolean,error?:string,allowAuto?:boolean,overrides?:boolean}>()
const emit=defineEmits<{retry:[],uniform:[]}>()
const value=defineModel<QualityChoice>()
const rows=computed(()=>Object.values(props.plan?.outputs||{}))
const state=computed(()=>summary(props.targets))
const fixed=computed(()=>rows.value.filter(r=>r.fixed&&!r.archive).length)
const adjustable=computed(()=>rows.value.length?rows.value.some(r=>!r.fixed):state.value.count>0)
const first=computed(()=>rows.value[0])
const auto=computed(()=>first.value?.auto)
const space=computed(()=>props.plan?.space)
const preserve=computed(()=>state.value.mixed?text('各自保留','Keep each'):qualityLabel('keep'))
function select(choice:QualityChoice){
 value.value=choice
 emit('uniform')
}
</script>
<template>
 <div class="quality stack gap8" :class="{compact}" :aria-busy="pending">
  <div v-if="adjustable" class="spread gap8">
   <h4>{{overrides?text('单项已调整','Per image'):text('输出画质','Output quality')}}</h4>
   <button class="small keep" :class="{active:!overrides&&(!value||value==='keep')}" :disabled="disabled"
    :aria-pressed="!overrides&&(!value||value==='keep')" data-quality="keep" @click="select('keep')">{{preserve}}</button>
  </div>
  <div v-if="adjustable" class="segment wide" role="group" :aria-label="text('输出画质','Output quality')">
   <button v-if="allowAuto" :class="{active:!overrides&&value==='auto'}" :disabled="disabled" :aria-pressed="!overrides&&value==='auto'"
     data-quality="auto" @click="select('auto')">{{qualityLabel('auto')}}</button>
   <button v-for="k of qualities" :key="k" :class="{active:!overrides&&value===k}" :disabled="disabled"
     :data-quality="k" :aria-pressed="!overrides&&value===k" @click="select(k)">{{qualityLabel(k)}}</button>
  </div>
  <div v-if="error" class="small danger wrap info">{{error}} <button class="link" :disabled="disabled" @click="emit('retry')">{{text('重试','Retry')}}</button></div>
  <div v-else-if="!plan||!space||!first" class="small muted info">{{text('正在核对输出规格…','Checking output…')}}</div>
  <template v-else>
   <div class="stats small info" data-quality-output :class="{changing:pending}" aria-live="polite">
    <div v-if="rows.length===1" class="stack gap4">
     <b v-if="auto" class="accent">{{qualityLabel('auto')}} · {{qualityLabel(auto.quality)}}</b>
     <span class="subtle">{{first.width}} × {{first.height}} · {{first.format}} · {{memoryLabel(plan.bytes)}}</span>
    </div>
    <div v-else class="cluster gap8">
     <span class="subtle">{{distribution(rows)}}</span>
     <b class="accent">{{text('纹理合计','Textures')}} {{memoryLabel(plan.bytes)}}</b>
    </div>
    <p v-if="fixed" class="muted">{{text(fixed+' 份特殊纹理保持原规格。',fixed+' custom texture(s) keep their format.')}}</p>
   </div>
   <details class="info small" data-quality-details>
    <summary class="row gap4 muted"><ChevronRight/><span>{{plan.display?resolutionLabel(plan.display)+' · ':''}}{{text('空间估算','Space estimate')}}</span></summary>
    <div class="breakdown stack gap6">
     <template v-if="rows.length===1&&auto">
      <div>{{text('原图','Source')}} <b>{{auto.original[0]}} × {{auto.original[1]}}</b></div>
      <div>{{text('有效区域（约）','Effective area (est.)')}} <b>{{auto.effective.width}} × {{auto.effective.height}}</b></div>
      <p>{{auto.quality==='standard'?
        text('可见细节或显示面积有限，标准档更省空间。','Limited visible detail or display area. Standard saves space.'):
        auto.quality==='qhd'?text('避免块压缩，保留细线和渐变。','Avoids block compression for finer lines and gradients.'):
        text('有效像素和游戏分辨率均适合 4K。','Visible detail and game resolution both support 4K.')}}</p>
     </template>
     <p v-if="plan.display">{{text('可在设置里指定游戏分辨率。','Override the game resolution in Settings.')}}</p>
     <div>{{text('待用文件','Draft files')}} <b>{{memoryLabel(space.candidates)}}</b></div>
     <div>{{text('按需备份','On-demand backup')}} <b>{{memoryLabel(space.backup)}}</b></div>
     <p v-if="space.unlinked">{{text('按首次修改前保护所选素材估算，初次备份的个人档案另计。','Assumes on-demand backup of these assets. Initial profile backups need additional space.')}}</p>
     <div v-if="space.history">{{text('撤销副本','Undo copies')}} <b>{{memoryLabel(space.history)}}</b></div>
     <div>{{text('写入与回退','Write and rollback')}} <b>{{memoryLabel(space.transaction)}}</b></div>
     <p>{{text('预计峰值 / 可用空间，含临时文件和安全余量','Estimated peak / free, including temporary files and reserve')}}</p>
     <div :class="{danger:space.workspaceFree<space.workspaceNeed}">
      {{space.shared?text('同一磁盘','Shared drive'):text('工作区','Workspace')}} <b>{{memoryLabel(space.workspaceNeed)}} / {{memoryLabel(space.workspaceFree)}}</b>
     </div>
     <div v-if="!space.shared" :class="{danger:space.gameFree<space.gameNeed}">
      {{text('游戏盘','Game drive')}} <b>{{memoryLabel(space.gameNeed)}} / {{memoryLabel(space.gameFree)}}</b>
     </div>
    </div>
   </details>
   <div v-if="!space.enough" class="small danger info wrap">{{text('剩余空间不足，请降低画质或释放空间。','Insufficient space. Reduce quality or free up disk space.')}}
    <button class="link" :disabled="disabled||pending" @click="emit('retry')"><RefreshCw/>{{text('重新检查','Recheck')}}</button>
   </div>
  </template>
 </div>
</template>
<style scoped>
.quality .segment button{padding-inline:5px;flex:1 0 auto}
.keep{color:var(--muted);padding:3px 7px;border-radius:4px}
.keep.active{background:var(--glow);color:var(--accent)}
.keep:hover,summary:hover{color:var(--ink)}
.quality.compact{display:grid;grid-template-columns:auto minmax(210px,1fr);align-items:center;gap:5px 14px}
.compact .info{grid-column:1/-1}
.compact .stats>.stack{flex-flow:row wrap;gap:8px}
.stats.changing{opacity:.65}
.stats b,.breakdown b{font-weight:550}
summary{cursor:pointer;list-style:none}
summary svg{width:13px;height:13px;flex:none}
details[open] summary svg{transform:rotate(90deg)}
.breakdown{font-variant-numeric:tabular-nums;margin-top:7px;padding:9px;border:var(--line);border-radius:6px;color:var(--muted);background:var(--hover)}
.breakdown>div{display:flex;justify-content:space-between;flex-wrap:wrap;gap:2px 4px}
.breakdown b{color:var(--ink)}
.breakdown .danger b{color:inherit}
.compact .breakdown{display:grid;grid-template-columns:1fr 1fr;column-gap:18px}
.compact .breakdown p{grid-column:1/-1}
@media(max-width:650px){.quality.compact,.compact .breakdown{grid-template-columns:1fr}}
</style>
