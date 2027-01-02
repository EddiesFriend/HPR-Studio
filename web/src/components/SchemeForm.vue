<script setup lang="ts">
import {tr,text} from '../locale'
import {computed,ref} from 'vue'
import {Search,Layers3,Check,Trash2,Plus,LoaderCircle} from 'lucide-vue-next'
import {assets,schemeItems,index,matches,searchTerms,drafts,run,notify,navigate,fail,session,cancelJob} from '../studio'
import {folderQuery} from '../variants'
import {files,modified,kindName,versionName,originName,fileOf,title,type FileItem,type RefSpec,schemeSpec,secondaryRef,details} from '../model'
import Modal from './Modal.vue'
import Choice from './Choice.vue'
import Shot from './Shot.vue'
const token=(f:{key:string,variant:string})=>f.key+'.'+f.variant
const chosen=ref<Record<string,RefSpec>>(Object.fromEntries((schemeItems.value||[]).map(s=>[token(s),s])))
const name=ref(''),description=ref(''),query=ref(''),kind=ref(''),mode=ref(schemeItems.value?.length?tr('已选'):tr('全部'))
const uid=ref(''),busy=ref(false),count=ref(35)
const progress=computed(()=>session.value.jobs.find(j=>j.id===uid.value))
const selected=computed(()=>Object.values(chosen.value))
const stale=computed(()=>selected.value.filter(s=>{
 const f=index.value.get(s.key)?.files[s.variant]
 return !f||f.error||!s.sha||s.from==='draft'&&s.draftRev!==f.draftRev||s.sha!==(s.from==='draft'?f.draft?.sha256:f.sha256)
}))
const terms=computed(()=>searchTerms(query.value)),folder=computed(()=>folderQuery(query.value))
const rows=computed(()=>assets.value.filter(a=>a.kind!=='extra'&&(!kind.value||a.kind===kind.value)).flatMap(a=>files(a).map(f=>({f,a,k:token(f)}))).filter(({f,a,k})=>{
 if(f.error||(folder.value&&folder.value!==f.variant)||(terms.value.length&&!matches(a,terms.value,undefined,f.variant)))return false
 return mode.value===tr('已选')?chosen.value[k]:mode.value===tr('已修改')?f.modified||f.categoryModified:mode.value===tr('待应用')?f.draft:mode.value===tr('已收藏')?a.note.favorite:true
}))
function add(f:FileItem,draft=!!f.draft){chosen.value[token(f)]=schemeSpec(f,draft?'draft':'current')}
function toggle(f:FileItem){if(chosen.value[token(f)])delete chosen.value[token(f)];else add(f)}
async function save(){
 if(busy.value||!name.value.trim()||!selected.value.length||stale.value.length)return
 busy.value=true
 try{
  const response=await run('scheme',{name:name.value,description:description.value,items:selected.value},{focus:true,refresh:true,onId:id=>uid.value=id})
  schemeItems.value=undefined
  notify(tr('已保存「')+name.value+tr('」，共 ')+response.count+tr(' 份素材。',response.count),'success',tr('打开方案'),()=>navigate('schemes'))
 }catch(e){fail(e)}
 finally{busy.value=false}
}
</script>
<template>
 <Modal :title="tr('保存自定义方案')" :width="730" :locked="busy" @close="schemeItems=undefined">
  <template #icon><Layers3/></template>
  <div class="stack gap12">
   <div class="row">
    <input class="text fill grow" v-model="name" :disabled="busy" maxlength="72" :placeholder="tr('输入方案名称')" autofocus/>
    <input class="text fill grow" v-model="description" :disabled="busy" maxlength="330" :placeholder="tr('说明（可选）')"/>
   </div>
   <div class="cluster">
    <label class="input grow"><Search/><input v-model="query" :placeholder="tr('搜索要加入的素材')"/></label>
    <Choice v-model="kind" :label="tr('素材分类')" :options="[{value:'decal',label:tr('贴图')},{value:'loading',label:tr('加载图')},{value:'video',label:tr('视频')},{value:'dashboard',label:text('驾驶界面','HUD')},{value:'plate',label:text('车牌','Plates')}]" :placeholder="tr('全部分类')"/>
    <Choice v-model="mode" :label="tr('范围')" :options="[tr('全部'),tr('已选'),tr('已修改'),tr('待应用'),tr('已收藏')]"/>
    <button class="tool small" :disabled="busy" @click="rows.forEach(({f})=>add(f))">{{tr("选中筛选项")}}</button>
   </div>
   <div class="contents scroll">
    <div class="one row" v-for="{a,f,k} in rows.slice(0,count)" :key="k">
     <input type="checkbox" :aria-label="title(a,f.variant)+' '+versionName[f.variant]" :checked="!!chosen[k]" :disabled="busy" @change="toggle(f)"/>
     <Shot :f="f" :from="chosen[k]?.from||(f.draft?'draft':'current')" :width="160"/>
     <div class="stack gap4 grow">
      <b class="ellipsis">{{title(a,f.variant)}}</b>
      <small class="muted">{{details(kindName[a.kind],secondaryRef(a),versionName[f.variant])}}</small>
     </div>
     <div class="segment" v-if="f.draft">
      <button :disabled="busy" @click="add(f,false)" :class="{active:chosen[k]?.from==='current'}">{{tr("当前使用")}}</button>
      <button :disabled="busy" @click="add(f,true)" :class="{active:chosen[k]?.from==='draft'}">{{tr("待用版本")}}</button>
     </div>
     <small class="muted" v-else>{{tr("当前使用")}}</small>
    </div>
    <button v-if="count<rows.length" class="tool fill" @click="count+=60">{{tr("继续加载 · 剩余")}} {{rows.length-count}} {{tr("份",rows.length-count)}}</button>
    <div v-if="rows.length===0" class="empty"><span>{{tr("当前没有符合条件的素材")}}</span><button class="link" @click="mode=tr('全部');kind='';query=''">{{tr("查看全部")}}</button></div>
   </div>
   <div v-if="stale.length" class="callout error row"><span class="grow">{{stale.length}} {{tr("份选择已发生变化，请移出后重新选择。",stale.length)}}</span><button class="btn small" :disabled="busy" @click="stale.forEach(s=>delete chosen[token(s)])">{{tr("移出变动项")}}</button></div>
   <p v-else class="small">{{tr("已选")}} {{selected.length}} {{tr("份。保存时会核对来源并保留独立的素材版本，之后修改游戏或移出待应用列表不影响方案。",selected.length)}}</p>
   <div v-if="busy" class="stack gap4"><div class="progress"><i :style="{width:100*(progress?.progress||0)+'%'}"/></div><small>{{progress?.detail}}</small></div>
  </div>
  <template #actions>
   <button v-if="busy" class="btn" :disabled="!progress?.canCancel" @click="cancelJob(uid)">{{tr("取消保存")}}</button>
   <template v-else>
    <button class="tool" @click="chosen={}" :disabled="!selected.length">{{tr("清空选择")}}</button><span class="grow"/>
    <button class="btn" @click="schemeItems=undefined">{{tr("取消")}}</button><button class="btn primary" :disabled="!selected.length||!name.trim()||!!stale.length" @click="save"><Check/>{{tr("保存方案")}}</button>
   </template>
  </template>
 </Modal>
</template>
<style scoped>
.contents{max-height:min(42vh,385px);border-block:var(--line);flex:none}
.one{border-bottom:var(--line);padding:9px 6px}
.one .shot{width:70px;height:41px}
</style>
