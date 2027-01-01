<script setup lang="ts">
import {tr} from '../locale'
import {computed} from 'vue'
import {type Asset,type Variant,versionName} from '../model'
const props=defineProps<{asset:Asset,chosen:Variant}>()
defineEmits<{change:[v:Variant]}>()
const available=computed(()=>Object.keys(props.asset.files).sort().reverse() as Variant[])
</script>
<template>
 <div v-if="available.length>1" class="segment">
  <button v-for="v of available" :key="v" :class="{active:chosen===v}" @click="$emit('change',v)">{{versionName[v]}} <span v-if="asset.files[v]?.draft" class="dot accent"/></button>
 </div>
 <span v-else-if="chosen!=='file'" class="small muted">{{tr("仅")}} {{versionName[chosen]}} {{tr("目录")}}</span>
</template>