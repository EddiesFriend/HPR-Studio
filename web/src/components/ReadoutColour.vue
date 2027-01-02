<script lang="ts">
import {ref} from 'vue'
// Session-only history, shared by the three readouts.
const recent=ref<string[]>([])
</script>
<script setup lang="ts">
import {computed,watch} from 'vue'
import {text as t} from '../locale'
import {hexInput,hex,rgb} from '../dashboard'
import {alertColours,baseColours,closestAlert,rememberColour} from '../readoutColour'

const p=defineProps<{label:string,kind:'normal'|'gear'|'alert',colour:string,team:string,limited?:boolean}>()
const emit=defineEmits<{pick:[colour:string]}>()
const current=computed(()=>p.colour==='stock'?p.team:p.colour)
const tentative=ref('')
watch(current,()=>{tentative.value=''})
const sample=computed(()=>tentative.value||current.value)
const closest=computed(()=>tentative.value?closestAlert(tentative.value):'')
const channels=computed(()=>rgb(sample.value))
const swatches=computed(()=>p.kind==='normal'?baseColours:alertColours)
function choose(s:string,commit=true){
 if(!s)return
 if(p.limited&&s!=='stock'&&!swatches.value.includes(s)){tentative.value=s;return}
 tentative.value=''
 if(commit)recent.value=rememberColour(recent.value,s)
 if(s!==p.colour)emit('pick',s)
}
function input(e:Event){
 const el=e.target as HTMLInputElement
 const v=hexInput(el.value)
 choose(v,e.type==='change')
 if(el.type==='text')el.value=v||sample.value
}
function channel(i:number,e:Event){
 const el=e.target as HTMLInputElement,arr=[...channels.value]
 if(Number.isFinite(el.valueAsNumber)){
   arr[i]=el.valueAsNumber
   const result=hex(arr)
   choose(result)
   el.value=String(rgb(result)[i])
 }else el.value=String(arr[i])
}
</script>
<template>
 <div class="stack inks">
  <div class="spread">
   <b>{{label}}</b>
   <button v-if="kind!=='normal'" class="tool small" :class="{on:colour==='stock'}" :data-db-alert="kind==='alert'?'stock':undefined"
    @click="choose('stock')">{{t('跟随阵营','Team colour')}}</button>
  </div>
  <div class="fields">
   <input type="color" :aria-label="label" :value="sample" @input="input" @change="input" :data-db-color="kind">
   <input class="text hex" :aria-label="label+' HEX'" :value="sample" @change="input" @keydown.enter="($event.target as HTMLInputElement).blur()" maxlength="7" :data-db-hex="kind">
   <input v-for="(v,i) of channels" :key="i" :aria-label="label+' '+'RGB'[i]" :title="'RGB'[i]" type="number" min="0" max="255"
      class="text channel" :value="v" @change="channel(i,$event)" @keydown.enter="($event.target as HTMLInputElement).blur()">
  </div>
  <button v-if="kind==='alert'&&!limited&&!swatches.includes(current)" class="tool small" @click="choose(closestAlert(current))"><i :style="{background:closestAlert(current)}"/>{{t('改用相近内置色','Use closest built-in')}} {{closestAlert(current)}}</button>
  <div v-if="closest" class="match stack gap4">
   <div class="spread"><span>{{t('输入','Requested')}} {{tentative}}</span>
    <button class="link small" @click="tentative=''">{{t('取消','Cancel')}}</button></div>
   <button class="btn compact" @click="choose(closest)"><i :style="{background:closest}"/>{{t('使用近似色','Use nearest')}} {{closest}}</button>
   <span class="muted">{{t('未应用。当前输出 ','Not applied. Current output ')}}{{current}}</span>
  </div>
  <div class="colours" :class="{wide:swatches.length>6}">
   <button v-for="c of swatches" :key="c" :style="{background:c}" :data-db-alert="kind==='alert'?c:undefined"
    :aria-label="kind==='alert'?label+' '+c:c" :title="c" :aria-pressed="colour===c" @click="choose(c)"/>
  </div>
  <div v-if="recent.length" class="row gap4 recent">
    <small class="muted">{{t('最近','Recent')}}</small>
    <button v-for="c in recent" :key="c" :style="{background:c}" :title="c" :aria-label="t('最近 ','Recent ')+c" @click="choose(c)"/>
  </div>
  <span v-if="limited" class="hint">{{t('仅支持游戏色板。输入其他颜色后，可确认使用近似色。','Game palette only. Confirm the nearest match to use a different colour.')}}</span>
 </div>
</template>
<style scoped>
.inks{gap:10px}
.fields{display:grid;grid-template-columns:30px minmax(72px,1.8fr) repeat(3,minmax(32px,1fr));gap:4px}
.fields input{width:100%;min-width:0;height:30px;padding:2px;text-align:center;font:inherit;font-variant-numeric:tabular-nums}
.fields input[type=color]{cursor:pointer;background:none;border:0;padding:0}
.fields .hex{font-family:Consolas,monospace;text-transform:uppercase}
.channel::-webkit-inner-spin-button{appearance:none}
.colours{display:grid;grid-template-columns:repeat(6,1fr);gap:7px}
.wide{grid-template-columns:repeat(10,1fr);gap:6px}
.colours button,.recent button,.match i{height:21px;border-radius:4px;box-shadow:0 0 0 1px #81818135 inset}
.colours [aria-pressed=true]{outline:1.5px solid var(--ink);outline-offset:2px}
.recent button,.match i{width:18px;height:18px}
.recent small{margin-right:5px}
.match{border-left:2px solid var(--accent);padding-left:10px}
</style>
