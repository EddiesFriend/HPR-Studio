<script setup lang="ts">
import {tr} from '../locale'
import {ref} from 'vue'
import {ChevronRight,CheckCircle2,Route} from 'lucide-vue-next'
import {type Race,capitalize} from '../model'
import {selectedRace,navigate} from '../studio'
defineProps<{items:Race[],confirmed?:string[]}>()
const active=ref('')
function show(r:Race){selectedRace.value=r.key;navigate('map')}
</script>
<template>
 <div>
  <article v-for="e in items" :key="e.key" class="evt">
   <button class="spread fill" @click="active=active===e.key?'':e.key" :title="e.name_en">
    <div class="grow stack gap4">
     <span class="event-name"><CheckCircle2 v-if="confirmed?.includes(e.key)" class="positive"/>{{e.name_en}}</span>
     <small class="muted wrap">{{e.faction}} · {{e.mode}} · {{capitalize(e.region)}}</small>
    </div>
    <ChevronRight :class="['quiet',{rotated:e.key===active}]"/>
   </button>
   <div v-if="active===e.key" class="extra stack gap6">
    <div class="cluster"><span class="badge">{{e.scene}}</span><span class="badge">{{e.tier_zh||e.tier}}</span><span class="badge" :class="{positive:confirmed?.includes(e.key)}">{{confirmed?.includes(e.key)?tr('游戏内实测'):tr('关联记录')}}</span></div>
    <p>{{capitalize(e.track)}} <br/>{{e.weather?.join(' · ')}} <span v-if="e.hours!=null">/ {{e.hours}} {{tr("时")}}</span></p>
    <code class="muted">{{e.evidence}}</code>
    <button class="btn small" @click="show(e)"><Route/>{{tr("在地图上查看")}}</button>
   </div>
  </article>
  <p v-if="!items.length" class="small">{{tr("暂无关联记录，可在研究页补充。")}}</p>
 </div>
</template>
<style scoped>
.evt{border-bottom:var(--line)}
.evt>button{text-align:left;padding:9px 0;gap:6px}
.evt>button:hover .event-name{color:var(--accent)}
.event-name{font:500 .955rem/1.4 var(--race);letter-spacing:.015em;color:var(--ink);overflow-wrap:anywhere}
.event-name svg{width:13px;height:13px;margin-right:6px;margin-top:-2px}
.evt>button>svg{width:14px;transition:transform var(--time)}
.rotated{transform:rotate(90deg)}.extra{font-size:.9rem;padding-bottom:14px}
</style>