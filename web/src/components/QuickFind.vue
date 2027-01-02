<script setup lang="ts">
import {tr} from '../locale'
import {computed,ref,watch,nextTick} from 'vue'
import {Search,CornerDownLeft,ArrowUp,ArrowDown,ScanSearch} from 'lucide-vue-next'
import {allPages} from '../navigation'
import {type Asset,type Variant,title,kindName,secondaryRef,subtitle,versionName} from '../model'
import {assets,recentFiles,prefs,searchFile,searchTerms,navigate,openAsset,searchVisible,races,eventMatches} from '../studio'
import {folderQuery} from '../variants'
import Modal from './Modal.vue'
import Shot from './Shot.vue'
const q=ref(''),i=ref(0),scroll=ref<HTMLElement>()
const options=computed(()=>{
 const terms=searchTerms(q.value),word=terms.join(' '),dir=folderQuery(q.value)
 const preferred=prefs.defaultMovie as Variant
 const found=word?assets.value.flatMap(a=>{
  const file=searchFile(a,terms,preferred,dir)
  return file?[{a,file,score:rank(a,word,file.variant)}]:[]
 }).sort((a,b)=>a.score-b.score):recentFiles.value
 const actions=allPages.filter(p=>!word||p.label.toLowerCase().includes(word)||
   (p.id==='plate'&&['plate','license plate','车牌','号码'].some(k=>k.includes(word)))||
   (p.id==='sharing'&&['分享','分享包','hprpack','share','sharing'].some(k=>k.includes(word)))||
   (p.id==='dashboard'&&['武器','小地图','后视镜','信息栏','equipment','mirror','minimap','hud','dashboard','dashboard designer','tachometer','speedometer','仪表盘','速度表','转速表'].some(k=>k.includes(word))))
 const pages=actions.map(p=>({id:p.id,file:null,icon:p.icon,label:p.label,sub:tr('前往页面'),run:()=>navigate(p.id)}))
 const promote=(p:{id:string})=>p.id==='dashboard'&&['武器','小地图','后视镜','信息栏','equipment','mirror','minimap','hud','dashboard','dashboard designer','tachometer','speedometer','仪表盘','仪表盘设计器','速度表','转速表'].includes(word)
 return [
   ...pages.filter(promote),
   ...found.slice(0,65).map(({a,file})=>{
    const entry=word&&a.kind==='loading'?races(a).find(e=>eventMatches(e,terms)):undefined
    const icon=a.kind==='decal'&&file.info.resource_ids?.I
    const detail=entry?entry.name_en+' · '+entry.scene+' · '+entry.mode:
      icon&&terms.includes(String(icon))?[tr('选择页图标 ')+icon,a.meta.cat_file].filter(Boolean).join(' · '):subtitle(a)
    const sub=[kindName[a.kind],a.kind==='video'?versionName[file.variant]+tr(' 目录'):'',secondaryRef(a),detail].filter(Boolean).join('  ·  ')
    return {id:a.key+'.'+file.variant,file,icon:null,label:title(a,file.variant),sub,run:()=>openAsset(a.key,file.variant)}
   }),
   ...pages.filter(p=>!promote(p))]
})
function rank(a:Asset,s:string,v:Variant){
 if(a.ref===s||title(a,v).toLowerCase()===s)return 0
 if([title(a,v),subtitle(a),a.name].some(t=>t.toLowerCase().includes(s)))return 1
 if(a.note.tags?.some(tag=>tag.toLowerCase()===s)||a.category.toLowerCase().includes(s))return 2
 return 3
}
function adjust(k:number){
 const n=options.value.length
 i.value=n?(k+n)%n:0
 nextTick(()=>scroll.value?.children[i.value]?.scrollIntoView({block:'nearest'}))
}
function choose(n:number){if(options.value[n]){searchVisible.value=false;options.value[n].run()}}
watch(q,()=>adjust(0))
</script>
<template>
 <Modal :title="tr('全局搜索')" :width="616" compact @close="searchVisible=false">
  <label class="find row"><Search/><input class="grow" v-model="q" :placeholder="tr('在全部素材、赛事、标签和功能中搜索')" autofocus
  @keydown.up.prevent="adjust(i-1)" @keydown.down.prevent="adjust(i+1)" @keydown.enter.prevent="!$event.isComposing&&choose(i)"/><button @click="searchVisible=false"><kbd>Esc</kbd></button></label>
  <div ref="scroll" class="results scroll">
   <button v-for="(op,k) in options" :key="op.id" :class="{matched:k===i}" @click="choose(k)" @pointermove="i=k">
    <Shot v-if="op.file" :f="op.file" :width="160"/>
    <div v-else class="symbol"><component :is="op.icon"/></div>
    <div class="stack gap4 grow"><b class="ellipsis">{{op.label}}</b><small class="ellipsis muted">{{op.sub}}</small></div><CornerDownLeft v-if="i===k" class="accent"/>
   </button>
   <div v-if="!options.length" class="empty"><ScanSearch/><h3>{{tr("没有匹配项")}}</h3><p>{{tr("试试资源编号、短一点的赛事名或标签。")}}</p></div>
  </div>
  <template #actions><span class="grow muted small">{{options.length>=65?tr('优先显示前 65 项素材'):q?tr('搜索结果'):tr('最近打开与页面')}}</span><small class="muted row gap4"><ArrowUp/><ArrowDown/>{{tr("选择")}}</small><small class="muted row gap4"><CornerDownLeft/>{{tr("打开")}}</small></template>
 </Modal>
</template>
<style scoped>
.find{padding:16px 18px;border-bottom:var(--line);color:var(--muted)}
.find input{font-size:1.06rem;color:var(--ink)}
.results{max-height:min(58vh,470px);padding:6px}
.results button{height:54px;gap:13px;display:flex;width:100%;justify-content:flex-start;border-radius:6px;padding:7px 14px;text-align:left}
.results button.matched{background:var(--hover2);color:var(--ink)}
.results .shot,.symbol{width:50px;height:32px;display:grid;place-items:center}
.symbol{color:var(--muted)}.results b{font-size:.965rem}
</style>
