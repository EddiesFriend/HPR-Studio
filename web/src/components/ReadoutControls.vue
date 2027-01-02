<script setup lang="ts">
import {computed} from 'vue'
import {RotateCcw,Undo2} from 'lucide-vue-next'
import {text as t} from '../locale'
import {isText} from '../hudScene'
import {type Layer,type ReadoutStyle} from '../dashboard'
import ReadoutColour from './ReadoutColour.vue'
import Dial from './Dial.vue'
import ReadoutFont from './ReadoutFont.vue'

const props=defineProps<{id:string,label:string,layer:Layer,styleValue:ReadoutStyle,canRestore:boolean,cop:boolean}>()
const emit=defineEmits<{reset:[],restore:[]}>()
const iconColour=computed(()=>props.styleValue.icons&&props.styleValue.icons!=='stock'?props.styleValue.icons:'')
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
  <section v-if="isText(id)" class="stack">
   <div v-if="id==='hudWeaponText'" class="stack gap6">
    <div class="segment row wide">
     <button :class="{active:!iconColour}" :aria-pressed="!iconColour" @click="change({icons:'stock'})" data-weapon-labels>{{t('文字','Text')}}</button>
     <button :class="{active:!!iconColour}" :aria-pressed="!!iconColour" @click="!iconColour&&change({icons:'#B2FDFF'})" data-weapon-icons>{{t('图标','Icons')}}</button>
    </div>
    <div v-if="iconColour" class="hint">{{t('选择装备来上传图片。次数与冷却由游戏控制，空槽保留图标。','Choose a slot to upload artwork. Counts and cooldowns stay live. Icons remain on empty slots.')}}</div>
   </div>
   <slot v-if="iconColour"/>
   <ReadoutColour v-if="id==='hudWeaponText'&&iconColour" kind="normal" :label="t('内置图标颜色','Built-in icon colour')" :team="team" :colour="iconColour" @pick="icons=>change({icons})"/>
   <template v-else>
   <div class="hint" v-if="id==='hudWeaponText'&&layer.hud?.icons==='stock'">{{t('切回文字后，游戏会移除这组图标。草稿中的自定义图片仍可再次启用。','Text removes icons from the game. Your draft keeps uploaded images for later use.')}}</div>
   <ReadoutColour kind="normal" :label="id.startsWith('hudWeapon')?t('常态颜色','Normal colour'):t('文字颜色','Text colour')" :team="team" :colour="styleValue.color??'#FFFFFF'" @pick="color=>change({color})"/>
   <template v-if="id.startsWith('hudWeapon')">
    <button class="btn small" @click="change({color:'stock'})">{{t('跟随阵营','Team colour')}}</button>
    <details>
     <summary>{{t('高亮与空槽','Active and empty slots')}}</summary>
     <div class="stack position">
      <ReadoutColour kind="normal" :label="t('高亮','Active')" :team="team" :colour="styleValue.active??'#000000'" @pick="active=>change({active})"/>
      <ReadoutColour kind="normal" :label="t('空槽 · 50%','Empty · 50%')" :team="team" :colour="styleValue.empty??'#FFFFFF'" @pick="empty=>change({empty})"/>
     </div>
    </details>
   </template>
   <Dial :model-value="styleValue.size??100" :min="85" :max="100" :default="100" unit="%" :label="t('字号','Size')" @update:model-value="size=>change({size})"/>
   <p class="hint">{{t('该文字样式用于同一场景的多处读数。内容和高亮仍由游戏决定。','Several values in the same scene can share this style. Content and highlights stay dynamic.')}}</p>
   </template>
  </section>
  <section v-else class="stack">
   <ReadoutColour v-if="gear" kind="gear" :label="t('挡位颜色','Gear colour')" :team="team" :colour="styleValue.palette||'stock'" @pick="palette=>change({palette})"/>
   <ReadoutColour v-else kind="normal" :label="id==='speed'?t('常态颜色','Normal colour'):t('里程颜色','Odometer colour')" :team="team" :colour="styleValue.color||'#FFFFFF'" @pick="color=>change({color})"/>
   <Dial v-if="!gear" :model-value="styleValue.opacity??100" :min="50" :max="100" :default="100" unit="%" :label="t('不透明度','Opacity')" @update:model-value="opacity=>change({opacity})"/>
  </section>
  <section v-if="id==='speed'" class="stack">
   <ReadoutColour kind="alert" :label="t('极速提示色','Top speed colour')" :team="team" :colour="styleValue.overspeed||'stock'" @pick="overspeed=>change({overspeed})"/>
   <div class="hint">{{t('自选色会在退出游戏后同步独立色表。开启「超速」查看效果。','Custom alerts sync with the palette when the game is closed. Preview with Overspeed.')}}</div>
  </section>
  <section v-if="!isText(id)" class="stack">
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
