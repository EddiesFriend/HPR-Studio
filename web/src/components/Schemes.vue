<script setup lang="ts">
import {tr} from '../locale'
import {ref,computed} from 'vue'
import {Download,Layers3,Plus,Archive,RotateCcw,ArchiveRestore,Check,Eye,PenLine,ArrowRight,ChevronDown,FolderPlus} from 'lucide-vue-next'
import {api} from '../api'
import {index,db,byPath,startExport,schemeItems,pendingReview,checkChanges,see,notify,fail,reload,confirmAction} from '../studio'
import {type Scheme,type Candidate,type FileItem,kindName,versionName,shortTime,prettyBytes,spec,title,secondaryRef,details} from '../model'
import Shot from './Shot.vue'
import Modal from './Modal.vue'
const hidden=ref(false),opened=ref(''),rename=ref(''),name=ref('')
const list=computed(()=>db.value!.schemes.filter(s=>!!s.hidden===hidden.value))
const stored=computed(()=>db.value!.schemes.filter(s=>s.hidden).length)
const items=(s:Scheme)=>Object.values(s.items)
const itemFile=(c:Candidate)=>index.value.get(c.key)?.files[c.variant]
function itemName(c:Candidate){
 const a=index.value.get(c.key)
 return a?title(a):c.key.startsWith('d')?c.name:c.key.slice(1)
}
function itemDetails(c:Candidate){
 const a=index.value.get(c.key)
 const ref=a?secondaryRef(a):c.key.startsWith('d')?c.key.slice(1):''
 return details(ref,versionName[c.variant],prettyBytes(c.size))
}
const total=(s:Scheme)=>items(s).reduce((p,c)=>p+c.size,0)
function inUse(c:Candidate){
 const f=itemFile(c)
 return f?.sha256===c.sha256&&(!c.categorySha||!!c.categoryFingerprint&&c.categoryFingerprint===f.categoryFingerprint)
}
const current=(s:Scheme)=>items(s).filter(c=>inUse(c)).length
const other=(s:Scheme)=>items(s).some(c=>!itemFile(c)||!!c.baseline&&itemFile(c)?.baseline!==c.baseline||!!c.categoryBaseline&&byPath.value.get(c.category!)?.baseline!==c.categoryBaseline)
function apply(s:Scheme){checkChanges(items(s).map(c=>spec(c,'scheme',s.id)),tr('切换方案 · ')+s.name)}
async function update(id:string,action:string){
 await api('scheme_'+action,{id,name:name.value})
 await reload();rename.value=''
 notify(action==='rename'?tr('名称已更新'):action==='hide'?tr('已移至归档，素材仍会保留。'):tr('方案已还原'),'success')
}
</script>
<template>
 <section class="page grow">
  <div class="page-inner">
   <header class="head">
    <div class="titleline"><h1>{{tr("自定义方案")}}</h1><span>{{list.length}} {{tr("组",list.length)}}</span></div>
    <div class="row"><button class="tool" v-if="stored||hidden" :class="{on:hidden}" @click="hidden=!hidden"><Archive/>{{hidden?tr('返回方案'):tr('已归档 · ')+stored}}</button>
    <button class="btn primary" @click="schemeItems=[]"><Plus/>{{tr("新建方案")}}</button></div>
   </header>
   <div v-if="!list.length" class="empty"><Layers3/><h3>{{hidden?tr('暂无归档'):tr('把常用搭配存成方案')}}</h3>
    <template v-if="!hidden"><p>{{tr("将贴图、赛事加载图和菜单视频一起保存。下次切换方案时，只会修改清单中的文件。")}}</p>
     <button class="btn" @click="schemeItems=[]"><FolderPlus/>{{tr("选择素材")}}</button></template>
   </div>
   <article class="scheme" v-for="s of list" :key="s.id">
    <div class="row gap16 heading">
     <div class="stack grow gap6">
      <h2 class="ellipsis">{{s.name}}</h2><p class="small" v-if="s.description">{{s.description}}</p>
      <div class="row gap8 small muted">
       <span>{{shortTime(s.updated)}}</span><span class="sep"/><span>{{items(s).length}} {{tr("份 ·",items(s).length)}} {{prettyBytes(total(s))}}</span>
       <span class="badge positive" v-if="current(s)===items(s).length">{{tr("全部在用")}}</span>
       <span class="badge accent" v-else-if="other(s)">{{tr("接管版本不同")}}</span>
       <span v-else-if="current(s)" class="badge">{{current(s)}} {{tr("份在用")}}</span>
      </div>
     </div>
     <button class="icon" :title="tr('导出方案素材')" @click="startExport(items(s).map(c=>({...spec(c,'scheme',s.id),sha:c.sha256})))" data-export-scheme><Download/></button>
     <button class="icon" :title="tr('重命名')" @click="rename=s.id;name=s.name"><PenLine/></button>
     <button class="icon" v-if="!hidden" :title="tr('归档')" @click="update(s.id,'hide')"><Archive/></button>
     <button class="btn" v-else @click="update(s.id,'restore')"><ArchiveRestore/>{{tr("移回方案")}}</button>
     <button class="btn" v-if="!hidden" :disabled="current(s)===items(s).length||pendingReview||other(s)" @click="apply(s)"><Check/>{{tr("应用方案")}}</button>
    </div>
    <div class="covers">
     <template v-for="c of items(s).slice(0,6)" :key="c.rel">
      <button v-if="itemFile(c)" :title="c.name" @click="see(itemFile(c)!,'scheme',s.id)">
       <Shot :f="itemFile(c)!" from="scheme" :extra="{id:s.id}" :width="360"/>
      </button>
     </template>
    </div>
    <button class="tool disclosure" :class="{opened:opened===s.id}" @click="opened=opened===s.id?'':s.id">{{opened===s.id?tr('收起'):tr('查看清单')}} · {{items(s).length}} <ChevronDown/></button>
    <div v-if="opened===s.id" class="scroll lines">
     <div class="spread detail" v-for="c of items(s)" :key="c.rel">
      <button class="row grow" :disabled="!itemFile(c)" @click="see(itemFile(c)!,'scheme',s.id)"><Eye/>{{itemName(c)}}</button>
      <small class="muted">{{itemDetails(c)}}</small>
      <span class="badge" :class="inUse(c)?'positive':'muted'">{{inUse(c)?tr('在用'):itemFile(c)?tr('未应用'):tr('目标缺失')}}</span>
     </div>
    </div>
   </article>
  </div>
 </section>
 <Modal v-if="rename" :title="tr('重命名方案')" @close="rename=''">
  <input class="text fill" autofocus v-model="name" maxlength="72" :placeholder="tr('方案名称')" @keydown.enter="name.trim()&&update(rename,'rename')"/>
  <template #actions><button class="btn" @click="rename=''">{{tr("取消")}}</button><button class="btn primary" :disabled="!name.trim()" @click="update(rename,'rename')">{{tr("保存")}}</button></template>
 </Modal>
</template>
<style scoped>
.empty{min-height:58vh}
.scheme{background:var(--panel);border:var(--line);border-radius:9px}
.heading{padding:18px 20px}
.heading h2{font-size:1.23rem}
.covers{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px;padding-inline:20px}
.covers .shot{aspect-ratio:16/9}
.disclosure{margin:8px 10px}.opened svg{transform:rotate(180deg)}
.detail{border-top:var(--line);padding:11px 21px}
.detail button{justify-content:flex-start}
.lines{max-height:340px}
</style>
