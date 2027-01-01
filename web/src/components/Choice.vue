<script setup lang="ts">
import {ChevronDown} from 'lucide-vue-next'
defineProps<{options:(string|{value:string,label:string})[],placeholder?:string,label:string,disabled?:boolean}>()
const value=defineModel<string>({required:true})
</script>
<template>
 <label class="choice row gap4" :class="{set:placeholder&&value}" :title="label+(value?' · '+value:'')">
  <slot/><select :disabled="disabled" :aria-label="label" v-model="value">
   <option v-if="placeholder" value="">{{placeholder}}</option>
   <option v-for="o of options" :key="typeof o==='string'?o:o.value" :value="typeof o==='string'?o:o.value">{{typeof o==='string'?o:o.label}}</option>
  </select><ChevronDown/>
 </label>
</template>
<style scoped>
.choice{position:relative;display:inline-flex;height:32px;border-radius:6px;background:#ffffff04;border:var(--rimline);color:var(--body);font-size:.92rem;max-width:100%;min-width:0}
.choice:has(select:disabled){opacity:.52;pointer-events:none}
.choice:hover{background:var(--hover)}
.choice.set{border-color:#ed9d583d;background:var(--glow);color:var(--accent)}
.choice:focus-within{outline:1px solid var(--brand)}
select{cursor:pointer;appearance:none;flex:1;min-width:0;max-width:100%;height:100%;padding:0 27px 0 10px;outline:0;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
select option{color:var(--ink);background:var(--plate)}
.choice>svg.lucide{position:absolute;right:8px;top:50%;transform:translateY(-50%);width:13px;pointer-events:none}
</style>