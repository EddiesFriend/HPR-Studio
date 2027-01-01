<script setup lang="ts">
import {computed} from 'vue'
import {RotateCcw,Undo2} from 'lucide-vue-next'
import {text as t} from '../locale'
import {type Layer,type ReadoutStyle} from '../dashboard'
import ReadoutColour from './ReadoutColour.vue'
import Dial from './Dial.vue'
import ReadoutFont from './ReadoutFont.vue'

const props=defineProps<{id:string,label:string,layer:Layer,styleValue:ReadoutStyle,canRestore:boolean,cop:boolean}>()
const emit=defineEmits<{reset:[],restore:[]}>()
const gear=computed(()=>props.id==='gear')
const team=computed(()=>props.cop?'#33BBFF':'#ED311C')
function change(delta:ReadoutStyle){
 const l=props.layer
 l.hud={...(l.restore?props.styleValue:l.hud),...delta}
 l.restore=false
}
</script>
<template>
 <div class="readout scroll grow">
  <div class="spread title">
   <b>{{label}}</b>
   <button class="icon small" :title="t('重置此组件','Reset part')" data-db-reset-layer @click="emit('reset')"><RotateCcw/></button>
  </div>
  <section class="stack">
   <ReadoutColour v-if="gear" kind="gear" :label="t('挡位颜色','Gear colour')" :team="team" :colour="styleValue.palette||'stock'" @pick="palette=>change({palette})"/>
   <ReadoutColour v-else kind="normal" :label="id==='speed'?t('常态颜色','Normal colour'):t('里程颜色','Odometer colour')" :team="team" :colour="styleValue.color||'#FFFFFF'" @pick="color=>change({color})"/>
   <Dial v-if="!gear" :model-value="styleValue.opacity??100" :min="50" :max="100" :default="100" unit="%" :label="t('不透明度','Opacity')" @update:model-value="opacity=>change({opacity})"/>
  </section>
  <section v-if="id==='speed'" class="stack">
   <ReadoutColour kind="alert" limited :label="t('极速提示色','Top speed colour')" :team="team" :colour="styleValue.overspeed||'stock'" @pick="overspeed=>change({overspeed})"/>
   <div class="hint">{{t('在预览中开启「超速」查看。实际触发时机由游戏决定。','Use Overspeed in the preview. The game decides when to change colour.')}}</div>
  </section>
  <section class="stack">
   <ReadoutFont :id="id" :model-value="styleValue.font||'stock'" @update:model-value="font=>change({font})"/>
   <Dial :model-value="styleValue.size??100" :min="80" :max="id==='odo'?115:100" unit="%" :default="100" :label="t('字号','Size')" @update:model-value="size=>change({size})"/>
   <details>
    <summary>{{t('微调位置','Fine positioning')}}</summary>
    <div class="stack position">
     <Dial :model-value="styleValue.x??0" :min="-3" :max="3" :default="0" :label="t('水平','Horizontal')" @update:model-value="x=>change({x})"/>
     <Dial :model-value="styleValue.y??0" :min="-3" :max="3" :default="0" :label="t('垂直','Vertical')" @update:model-value="y=>change({y})"/>
    </div>
   </details>
  </section>
  <section class="stack">
   <button class="btn" :disabled="!canRestore" :class="{on:layer.restore}" data-db-restore @click="emit('restore')"><Undo2/>{{t('取回备份中的组件','Use backed-up part')}}</button>
   <div class="hint" v-if="!canRestore">{{t('首次应用后可从备份恢复。','Restore is available after the first application.')}}</div>
  </section>
 </div>
</template>
<style scoped>
.readout{color:var(--body);font-size:.93rem}
.title{padding:12px 14px 0;color:var(--ink);font-size:1.05rem}
section{padding:15px;border-bottom:var(--line);gap:13px}
.position{padding-top:12px}
</style>
