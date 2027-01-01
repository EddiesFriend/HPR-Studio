<script setup lang="ts">
import {tr} from '../locale'
import {computed} from 'vue'
const p=withDefaults(defineProps<{label:string,min:number,max:number,step?:number,factor?:number,unit?:string,default?:number,disabled?:boolean}>(),{factor:1,step:1,unit:''})
const value=defineModel<number>({required:true})
const clamp=(v:number)=>Math.max(p.min,Math.min(p.max,v))
const position=computed(()=>value.value*p.factor)
const decimals=computed(()=>p.step<.01?3:p.step<.1?2:p.step<1?1:0)
function set(e:Event){
 const t=e.target as HTMLInputElement
 if(Number.isFinite(t.valueAsNumber))value.value=clamp(t.valueAsNumber)/p.factor
 t.value=(value.value*p.factor).toFixed(decimals.value)
}
</script>
<template>
 <div class="dial stack gap4" :class="{disabled}">
  <div class="spread">
   <span @dblclick="!disabled&&p.default!=null&&(value=p.default)" :title="p.default!=null?tr('双击还原'):''">{{label}}</span>
   <label><input type="number" :value="position.toFixed(decimals)" :aria-label="label" :disabled="disabled" :min="min" :max="max" :step="step" @change="set" @keydown.enter="($event.target as HTMLInputElement).blur()" @focus="($event.target as HTMLInputElement).select()"/><small>{{unit}}</small></label>
  </div>
  <input type="range" :value="position" :aria-label="label" :min="min" :max="max" :disabled="disabled" :step="step" @input="value=+($event.target as HTMLInputElement).value/factor"/>
 </div>
</template>
<style scoped>
.dial{font-size:.915rem;color:var(--body)}
.dial label{border:var(--line);border-radius:4px;background:#0002;display:flex;align-items:center;gap:3px;padding:2px 6px;cursor:text}
.dial label:focus-within{border-color:var(--brand)}
.dial label input{width:61px;text-align:right;padding:0;font:13px var(--mono);line-height:1.4}
.dial label small{color:var(--muted)}
.dial.disabled{opacity:.65}
</style>