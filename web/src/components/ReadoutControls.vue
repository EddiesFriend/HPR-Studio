<script setup lang="ts">
import {computed} from 'vue'
import {RotateCcw,Undo2} from 'lucide-vue-next'
import {text as t} from '../locale'
import {hexInput,type Layer,type ReadoutStyle} from '../dashboard'
import Dial from './Dial.vue'
import Choice from './Choice.vue'

const props=defineProps<{id:string,label:string,layer:Layer,styleValue:ReadoutStyle,canRestore:boolean}>()
const emit=defineEmits<{reset:[],restore:[]}>()
const gear=computed(()=>props.id==='gear')
const options=computed(()=>[
 {value:'stock',label:t('游戏字体','Game font')},
 {value:'alternate',label:gear.value?t('粗体','Bold'):t('细体','Light')}
])
const colours=['#FFFFFF','#FFF5D8','#FC8539','#42B4FF','#00CC00','#FF0000']
const presets=['#FFFFFF','#32E9D1','#2CFF29','#FFA458','#ED311C','#979797']
const colour=computed(()=>gear.value?props.styleValue.palette:props.styleValue.color)
function change(delta:ReadoutStyle){
 const l=props.layer
 l.hud={...(l.restore?props.styleValue:l.hud),...delta}
 l.restore=false
}
function input(e:Event){
 const el=e.target as HTMLInputElement
 const value=hexInput(el.value)
 if(value)change({color:value})
 el.value=value||props.styleValue.color||'#FFFFFF'
}
</script>
<template>
 <div class="readout scroll grow">
  <div class="spread title">
   <b>{{label}}</b>
   <button class="icon small" :title="t('重置此组件','Reset part')" data-db-reset-layer @click="emit('reset')"><RotateCcw/></button>
  </div>
  <section class="stack">
   <div class="spread">
    <span>{{gear?t('挡位配色','Gear palette'):t('常态颜色','Normal colour')}}</span>
    <button v-if="gear" class="tool small" :class="{on:colour==='stock'}" @click="change({palette:'stock'})">{{t('跟随阵营','Team')}}</button>
    <div v-else class="row gap4">
     <input type="color" aria-label="RGB" :value="colour" @input="input" data-db-color>
     <input class="text hex" aria-label="HEX" :value="colour" @change="input" @keydown.enter="($event.target as HTMLInputElement).blur()" maxlength="7" data-db-hex>
    </div>
   </div>
   <div class="colours">
    <button v-for="c in gear?colours:presets" :key="c" :style="{background:c}" :aria-label="c" :title="c" :aria-pressed="colour===c" @click="change(gear?{palette:c}:{color:c})"/>
   </div>
   <Dial v-if="!gear" :model-value="styleValue.opacity??100" :min="50" :max="100" :default="100" unit="%" :label="t('不透明度','Opacity')" @update:model-value="opacity=>change({opacity})"/>
   <div class="hint" v-if="gear">{{t('挡位使用游戏内置色板，不改变实际换挡。','Gear text uses the game palette. Shifting is unchanged.')}}</div>
  </section>
  <section v-if="id==='speed'" class="stack">
   <div class="spread">
    <span>{{t('极速提示色','Top speed colour')}}</span>
    <button class="tool small" :class="{on:!styleValue.overspeed||styleValue.overspeed==='stock'}" data-db-alert="stock" @click="change({overspeed:'stock'})">{{t('跟随阵营','Team')}}</button>
   </div>
   <div class="colours">
    <button v-for="c of colours" :key="c" :style="{background:c}" :data-db-alert="c" :aria-label="t('极速提示色 ','Top speed ')+c" :title="c" :aria-pressed="styleValue.overspeed===c" @click="change({overspeed:c})"/>
   </div>
   <div class="hint">{{t('在预览中开启「超速」查看。实际触发时机由游戏决定。','Use Overspeed in the preview. The game decides when to change colour.')}}</div>
  </section>
  <section class="stack">
   <Choice :model-value="styleValue.font||'stock'" :label="t('数字字体','Numerals')" :options="options" @update:model-value="value=>change({font:value==='alternate'?'alternate':'stock'})"/>
   <Dial :model-value="styleValue.size??100" :min="80" :max="id==='odo'?115:100" unit="%" :default="100" :label="t('字号','Size')" @update:model-value="size=>change({size})"/>
   <div class="hint">{{t('字体预览为近似效果。部分游戏语言使用单独的字体。','Font preview is approximate. Some game languages select their own font.')}}</div>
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
.colours{display:grid;grid-template-columns:repeat(6,1fr);gap:7px}
.colours button{height:24px;border-radius:5px}
.colours [aria-pressed=true]{outline:1.5px solid var(--ink);outline-offset:2px}
input[type=color]{cursor:pointer;background:none;width:30px;border:0;height:32px;padding:0}
.hex{width:83px;font-family:Consolas,monospace;text-transform:uppercase}
.position{padding-top:12px}
</style>
