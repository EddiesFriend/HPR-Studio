<script setup lang="ts">
import {computed,inject} from 'vue'
import {text as t} from '../locale'
import type {ReadoutFontKey} from '../dashboard'
import {fontKey,odometerText,sampleURL} from '../dashboardFonts'

const props=defineProps<{id:string}>()
const value=defineModel<ReadoutFontKey>({required:true})
const book=inject(fontKey)!
const sample=computed(()=>props.id==='gear'?'NR1234567':props.id==='odo'?odometerText(book.value.locale,true):'0123456789')
const names=computed<Record<ReadoutFontKey,string>>(()=>({
 stock:t('跟随游戏语言','Game language'),
 speed:t('英文车速','English speed'),
 gear:t('英文挡位','English gear'),
 zh:t('中文','Chinese'),
 ja:t('日文','Japanese'),
 east:t('东欧语言','Eastern Europe'),
 alternate:t('旧版切换','Legacy swap')
}))
const faces:ReadoutFontKey[]=['stock','speed','gear','zh','ja','east']
const choices=computed(()=>faces.map(key=>({key,src:sampleURL(book.value,props.id,key,sample.value)})))
const missing=computed(()=>choices.value.some(f=>!f.src))
const locale=computed(()=>book.value.locale?book.value.locale.toUpperCase():t('英语估计','EN fallback'))
</script>
<template>
 <div class="fonts stack" role="group" :aria-label="t('数字字体','Numeral font')">
  <div class="spread">
   <span>{{t('数字字体','Numeral font')}}</span>
   <span class="small muted" :title="t('根据游戏安装语言估计。启动时指定的语言可能不同。','Estimated from installation settings. The launch language may differ.')">{{t('预览','Preview')}} · {{locale}}</span>
  </div>
  <div class="list stack">
   <button v-for="face in choices" :key="face.key" :aria-pressed="value===face.key"
      :disabled="!face.src&&face.key!=='stock'" :data-db-font="face.key" @click="value=face.key">
    <span>{{names[face.key]}}</span>
    <img v-if="face.src" :src="face.src" :alt="sample" draggable="false">
    <small v-else>{{t('无样本','No sample')}}</small>
   </button>
  </div>
  <span v-if="value==='alternate'" class="hint">{{t('旧版只切换默认字体。请选择上方具体字体以固定字形。','Legacy swap affects the default style only. Pick a font above to use it for all languages.')}}</span>
  <span v-if="missing" class="hint">{{t('部分本地字体无法读取，对应读数使用近似字形。','Some game fonts could not be read. Their previews use approximate glyphs.')}}</span>
 </div>
</template>
<style scoped>
.fonts{gap:8px}
.list{gap:2px}
.list button{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.16fr);min-height:33px;gap:5px;justify-items:start;border-radius:5px;background:#ffffff05;border:1px solid transparent;padding:4px 8px;font-size:.89rem;text-align:left}
.list button:hover:not(:disabled){background:var(--hover)}
.list button[aria-pressed=true]{color:var(--accent);border-color:#ffa85c80;background:var(--glow)}
.list img{display:block;max-width:100%;width:118px;justify-self:end;opacity:.82}
.list button[aria-pressed=true] img{opacity:1}
.list small{justify-self:end;color:var(--muted)}
</style>
