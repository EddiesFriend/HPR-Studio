<script setup lang="ts">
import {tr,english as en} from '../locale'
import {computed,ref} from 'vue'
import {PencilLine,Search,RotateCcw,Link,Check,ChevronDown} from 'lucide-vue-next'
import {annotated,index,saveNote,fail,notify,db,eventMatches,searchTerms} from '../studio'
import {type Annotation,capitalize,title,scenes,secondaryRef,numbered} from '../model'
import Modal from './Modal.vue'
const a=index.value.get(annotated.value)!
const separator=en.value?', ':'，'
const name=ref(a.note.name||''),english=ref(a.note.name_en||''),tags=ref(a.note.tags?.join(separator)||'')
const text=ref(a.note.note||''),scene=ref(scenes(a).join(separator)),confirmed=ref(a.note.confirmed||false)
const active=new Set(db.value!.events.map(e=>e.key))
const selected=ref((a.note.events??a.events).filter(id=>active.has(id)))
const custom=ref(!!a.note.events)
const showSelected=ref(false),query=ref(''),busy=ref(false),view=ref('general')
const terms=computed(()=>searchTerms(query.value))
const results=computed(()=>(db.value?.events||[]).filter(e=>(!showSelected.value||selected.value.includes(e.key))&&eventMatches(e,terms.value)))
const split=(s:string)=>s.split(/[,，、;；\n]/).map(v=>v.trim()).filter(Boolean)
function fields():Annotation{
 return {name:name.value.trim(),name_en:english.value.trim(),note:text.value.trim(),tags:split(tags.value),
  confirmed:confirmed.value,scenes:scene.value===a.scenes.join(separator)?a.scenes:split(scene.value),
  events:custom.value?[...selected.value]:null}
}
const original=fields()
function reset(){
 custom.value=false
 selected.value=[...a.events]
}
async function save(){
 busy.value=true
 try{
  const patch=fields()
  for(const key of Object.keys(patch) as (keyof Annotation)[]){
   if(JSON.stringify(patch[key])===JSON.stringify(original[key]))delete patch[key]
  }
  await saveNote(a.key,patch)
  annotated.value='';notify(tr('标注已保存，游戏文件未改动。'),'success')
 }catch(e){fail(e)}
 finally{busy.value=false}
}
</script>
<template>
 <Modal :title="tr('编辑标注 · ')+a.ref" :width="620" :locked="busy" @close="annotated=''">
  <template #icon><PencilLine/></template>
  <div class="stack gap16">
   <div class="summary stack gap4"><b v-if="secondaryRef(a)" class="wrap">{{title(a)}}</b><p class="small">{{a.files.std&&a.files['4k']?tr('普通与 4K 目录共享此编号的个人标注。'):tr('标注仅用于个人整理。')}}{{tr("文件引用和实测依据会保留。")}}</p></div>
   <div class="tabs" v-if="a.kind==='loading'">
    <button :class="{active:view==='general'}" @click="view='general'">{{tr("名称与场景")}}</button>
    <button data-associations :class="{active:view==='events'}" @click="view='events'">{{tr("关联赛事 ·")}} {{selected.length}}</button>
   </div>
   <template v-if="view==='general'">
    <div class="row">
     <label class="grow"><span>{{tr("显示名称")}}</span><input v-model="name" :placeholder="numbered(a)?tr('可选'):en?title(a):a.name" class="text fill" maxlength="80" autofocus/></label>
     <label class="grow"><span>{{tr("英文名称")}}</span><input v-model="english" :placeholder="numbered(a)?tr('可选'):a.name_en||tr('可选')" class="text fill" maxlength="120"/></label>
    </div>
    <label><span>{{tr("标签 · 使用逗号分隔")}}</span><input class="text fill" v-model="tags" :placeholder="tr('输入自定义标签')"/></label>
    <div class="stack gap6"><div class="spread"><span class="muted small">{{tr("关联场景 · 使用逗号分隔")}}</span><button class="link" @click="scene=a.scenes.join(separator)">{{tr("沿用文件记录")}}</button></div>
     <textarea v-model="scene" rows="2" :aria-label="tr('关联场景')"></textarea>
    </div>
    <label><span>{{tr("备注")}}</span><textarea v-model="text" rows="3" maxlength="1200" :placeholder="tr('记录游戏位置、识别线索或使用建议')"/></label>
    <label class="check"><input type="checkbox" v-model="confirmed"/>{{tr("我已确认这项映射")}}</label>
   </template>
   <template v-else>
    <div class="row">
     <label class="input grow"><Search/><input v-model="query" :placeholder="tr('筛选赛事、编号或区域')"/></label>
     <label class="check"><input type="checkbox" v-model="showSelected"/>{{tr("只看已选")}}</label>
    </div>
    <div class="event-list scroll">
     <label v-for="e in results" :key="e.key" class="row">
      <input type="checkbox" v-model="selected" :value="e.key" @change="custom=true"/>
      <div class="grow stack gap4">
       <span class="event-id">{{e.name_en}}</span>
       <small class="muted">{{e.scene}} · {{e.faction}} · {{e.mode}} · {{capitalize(e.region)}}</small>
      </div>
      <small class="mono muted">{{e.id}}</small>
     </label>
     <div v-if="!results.length" class="empty">{{tr("没有匹配的赛事入口")}}</div>
    </div>
    <div class="spread"><span class="muted small">{{tr("使用")}}{{custom?tr('个人标注'):tr('文件引用')}} {{tr("· 已选")}} {{selected.length}} {{tr("项",selected.length)}}</span><button @click="reset" class="tool small"><RotateCcw/>{{tr("恢复原关联")}}</button></div>
    <p v-if="custom&&!selected.length" class="small">{{tr("保存后个人映射为空。文件引用仍可在详情中查看。")}}</p>
   </template>
  </div>
  <template #actions><button class="btn" @click="annotated=''">{{tr("取消")}}</button><button class="btn primary" :disabled="busy" @click="save"><Check/>{{tr("保存标注")}}</button></template>
 </Modal>
</template>
<style scoped>
.summary{background:var(--hover);padding:12px 14px;border-radius:6px}.event-list{max-height:335px;border-block:var(--line)}
.event-list label{padding:8px 6px;cursor:pointer;border-bottom:var(--line)}
.event-list label:hover{background:var(--hover)}.event-id{font:14px var(--race)}
</style>
