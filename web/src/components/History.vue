<script setup lang="ts">
import {tr,text as t} from '../locale'
import {ref,computed} from 'vue'
import {Search,ChevronDown,HardDrive,Undo2,CheckCircle2,History,ArrowRight,TriangleAlert,Eye,Zap,RotateCcw,Download,FileSearch} from 'lucide-vue-next'
import {db,index,byPath,see,openAsset,navigate,checkChanges,pendingReview,pageOwners,versionTargets,startExport} from '../studio'
import {type Transaction,type FileItem,shortTime,prettyBytes,spec,title,versionName} from '../model'
import Choice from './Choice.vue'
import Shot from './Shot.vue'
const states:Record<string,string>={committed:tr('已完成'),committing:tr('中断'),rolled_back:tr('已回退'),interrupted:tr('待恢复'),damaged:tr('记录损坏')}
const mode:Record<string,string>={now:tr('游戏关闭时写入'),live:tr('热替换'),after:tr('退出队列')}
const query=ref(''),state=ref(''),opened=ref(''),max=ref(30)
const data=computed(()=>db.value!.details)
const list=computed(()=>{
 const term=query.value.trim().replaceAll('\\','/').toLowerCase()
 return data.value.history.filter(j=>{
  if(state.value&&j.state!==state.value)return false
  return !term||[j.label,j.id,j.started_at].join(' ').toLowerCase().includes(term)||j.items.some(x=>{
   const f=lookup(x.rel),a=f&&index.value.get(f.key)
   const aliases=f&&a?[title(a),a.name,a.name_en,a.note.name,a.note.name_en,versionName[f.variant],...(a.note.tags||[])]:[]
   const owners=x.icon_ids?.length?pageOwners(j,x.rel).flatMap(o=>[o.key.slice(1),index.value.get(o.key)?.name]):[]
   return [x.rel,...aliases,...owners].join(' ').toLowerCase().includes(term)
  })
 })
})
const lookup=(path:string)=>byPath.value.get(path)
const relevant=(j:Transaction)=>j.seal===data.value.backup?.manifest_sha256
function restore(j:Transaction,f?:FileItem){
 const fs=f?[f]:versionTargets(j)
 checkChanges(fs.map(x=>spec(x,'history',j.id)),tr('恢复修改前版本 · ')+j.label.slice(0,64))
}
</script>
<template>
 <section class="page grow">
  <div class="page-inner">
   <div class="head">
    <div class="titleline"><h1>{{tr("修改记录")}}</h1><span>{{list.length}} {{tr("批",list.length)}}</span></div>
    <div class="row gap8">
     <label class="input"><Search/><input type="text" :placeholder="tr('名称、路径或编号')" v-model="query"/></label>
     <Choice v-model="state" :label="tr('结果')" :placeholder="tr('所有结果')" :options="Object.entries(states).map(([value,label])=>({value,label}))"/>
    </div>
   </div>
   <div v-if="!list.length" class="empty"><History/><h3>{{query||state?tr('没有匹配的记录'):tr('尚无应用记录')}}</h3><p>{{tr("写入之前会保留当时的文件，可按批次或单独恢复。只生成待用版本不会出现在这里。")}}</p>
    <button class="btn" v-if="query||state" @click="query='';state=''">{{tr("清空筛选")}}</button>
    <button class="btn" v-else @click="navigate('pending')">{{tr("查看待应用")}}</button>
   </div>
   <template v-else>
    <div class="hint"><Undo2/>{{tr("恢复会创建一笔新记录。确认前请核对版本，尤其是同一文件有更新记录时。")}}</div>
    <div class="records">
     <article v-for="j of list.slice(0,max)" :key="j.id" :class="{opened:opened===j.id}">
      <div class="row top">
       <button class="row grow" @click="opened=opened===j.id?'':j.id" :aria-expanded="opened===j.id">
        <span class="status-icon"><CheckCircle2 v-if="j.state==='committed'" class="positive"/><RotateCcw class="muted" v-else-if="j.state==='rolled_back'"/><TriangleAlert class="danger" v-else/></span>
        <div class="stack gap4 grow">
         <b class="ellipsis">{{j.label}}</b>
         <div class="row muted small"><span class="race">{{shortTime(j.started_at)}}</span><span class="sep"/>{{j.items.length}} {{tr("个文件",j.items.length)}}
          <template v-if="j.context?.mode"><span class="sep"/>{{mode[j.context.mode]}}</template>
         </div>
        </div>
        <small class="badge muted">{{states[j.state]}}</small><ChevronDown class="quiet"/>
       </button>
       <button v-if="!relevant(j)" class="tool small" @click="navigate('backup')">{{j.state==='damaged'?tr('检查记录'):tr('其他版本')}}</button>
       <button v-else-if="['committing','interrupted'].includes(j.state)" class="btn small alert" @click="navigate('backup')">{{tr("去恢复")}}</button>
       <button v-else-if="j.state==='committed'" class="btn small" data-undo :disabled="pendingReview||!versionTargets(j).length||versionTargets(j).some(f=>!!f.error)" @click="restore(j)"><Undo2/>{{tr("恢复此批")}}</button>
      </div>
      <div v-if="opened===j.id" class="stack contents">
       <div v-if="j.error" class="callout error">{{j.error}} {{j.errors?.join(' · ')}}</div>
       <div class="spread">
        <div class="small muted">{{tr("事务编号")}}　<code>{{j.id}}</code></div>
        <button v-if="relevant(j)&&j.state==='committed'&&versionTargets(j).length" class="tool small" @click="startExport(versionTargets(j).map(f=>spec(f,'history',j.id)))"><Download/>{{tr("导出修改前版本")}}</button>
       </div>
       <div class="rows scroll">
        <template v-for="row in j.items" :key="row.rel">
        <div v-if="row.rel==='UI/UICONFIG.BNDL'" class="row file-row small muted">{{t('极速提示色表随仪表盘同步恢复，保留其他场景的引用。','The alert palette follows the HUD restore. Other scenes keep their colours.')}}</div>
        <div v-else-if="row.icon_ids?.length&&relevant(j)&&j.state==='committed'&&lookup(row.rel)" class="stack file-row">
         <small class="muted wrap">{{row.rel}} · {{row.icon_ids.length}} {{tr("个选择页图标 · 仅恢复选中图案，其他图标保留",row.icon_ids.length)}}</small>
         <div class="row gap12" v-for="owner of pageOwners(j,row.rel)" :key="owner.key">
          <Shot :f="lookup(row.rel)!" from="history" :extra="{id:j.id,role:'slot',icon:String(owner.info.resource_ids?.I)}" :width="128"/>
          <div class="stack grow gap4"><button class="row" @click="openAsset(owner.key)">{{title(index.get(owner.key)!)}}<FileSearch/></button><small class="muted">{{owner.key.slice(1)}} · {{j.items.some(x=>x.rel===owner.rel)?tr('联动图案'):tr('仅此图标')}}</small></div>
          <button class="icon" :title="tr('导出修改前版本')" @click="startExport([spec(owner,'history',j.id)])"><Download/></button>
          <button v-if="!j.items.some(x=>x.rel===owner.rel)" class="btn small" :disabled="pendingReview||!!owner.error" @click="restore(j,owner)" data-history-item><Undo2/>{{tr("恢复图标")}}</button>
         </div>
        </div>
        <div v-else class="row file-row gap16">
         <button v-if="lookup(row.rel)&&relevant(j)&&j.state==='committed'" :title="tr('预览修改前版本')" @click="see(lookup(row.rel)!,'history',j.id)"><Shot :f="lookup(row.rel)!" from="history" :extra="{id:j.id}" :width="160"/></button>
         <div class="stack gap4 grow">
          <b v-if="lookup(row.rel)&&index.has(lookup(row.rel)!.key)" class="ellipsis">{{title(index.get(lookup(row.rel)!.key)!)}}<template v-if="lookup(row.rel)!.variant!=='file'"> · {{versionName[lookup(row.rel)!.variant]}} {{tr("目录")}}</template></b>
          <span class="small wrap selectable">{{row.rel}}</span>
          <div class="row muted small">
           <code :title="row.before">{{row.before.slice(0,10)}}</code> {{prettyBytes(row.size_before)}} <ArrowRight/>
           <code :title="row.after">{{row.after.slice(0,10)}}</code> {{prettyBytes(row.size_after)}}
          </div>
         </div>
         <template v-if="lookup(row.rel)&&relevant(j)&&j.state==='committed'">
          <span class="badge accent" v-if="lookup(row.rel)!.sha256!==row.after">{{tr("之后有变更")}}</span>
          <button class="icon" :title="tr('在库中查看')" @click="openAsset(lookup(row.rel)!.key,lookup(row.rel)!.variant)"><FileSearch/></button>
          <button class="icon" v-if="!lookup(row.rel)!.key.startsWith('a')" :title="tr('导出修改前版本')" @click="startExport([spec(lookup(row.rel)!,'history',j.id)])"><Download/></button>
          <button class="btn small" v-if="!lookup(row.rel)!.key.startsWith('a')" data-history-item :disabled="pendingReview||!!lookup(row.rel)?.error" @click="restore(j,lookup(row.rel))">{{j.context?.sources?.some(s=>s.owners?.includes(lookup(row.rel)!.key))?tr('恢复图案及图标'):tr('恢复此项')}}</button>
         </template>
        </div>
        </template>
       </div>
      </div>
     </article>
    </div>
    <button v-if="list.length>max" class="btn" @click="max+=30">{{tr("加载更多")}}</button>
   </template>
  </div>
 </section>
</template>
<style scoped>
.empty{min-height:54vh}
.head .input{width:220px}
.records{border-block:var(--line)}
.records article{border-bottom:var(--line)}
.top{padding-right:10px}
.top>button.row{text-align:left;justify-content:flex-start;padding:17px 10px}
.top>button.row:hover{background:var(--hover)}
.opened .top{background:var(--panel)}
.opened .top>button.row>svg{transform:rotate(180deg)}
.contents{padding:12px 18px 15px;background:#ffffff03}
.rows{max-height:45vh}
.file-row{padding:10px 0;border-top:var(--line)}
.file-row .shot{aspect-ratio:16/9;width:84px}
.file-row>button{max-width:135px}.file-row.stack .shot{width:50px;aspect-ratio:1}
.status-icon{width:35px;display:grid;place-items:center}
.status-icon svg{width:20px;height:20px}
</style>
