<script setup lang="ts">
import {tr,text as t} from '../locale'
import {computed,ref,watch} from 'vue'
import {Download,X,ArrowRight,Eye,Layers3,FolderPlus,Trash2,Inbox,Gamepad2,Check,Clock,Pause,Play,ShieldCheck,TriangleAlert,ArrowUpRight} from 'lucide-vue-next'
import {drafts,db,exportFiles,index,see,openAsset,applyDrafts,navigate,hideDraft,notify,pinScheme,session,reload,confirmAction,pendingReview,pendingBatch,backupBlock} from '../studio'
import {prettyBytes,title,versionName,kindName,shortTime,dimensions,sameDraft,secondaryRef,details} from '../model'
import {api} from '../api'
import {memoryLabel} from '../quality'
import Shot from './Shot.vue'
const queued=computed(()=>new Set(db.value!.queue.flatMap(p=>[...p.items.map(x=>x.rel),...Object.keys(p.dependencies||{})])))
const available=computed(()=>drafts.value.filter(f=>!queued.value.has(f.rel)))
// Coming straight from an import must never preselect unrelated drafts.
const initial=pendingBatch.value
pendingBatch.value=undefined
const excluded=ref<string[]>(initial?drafts.value.map(f=>f.rel).filter(p=>!initial.includes(p)):[])
const chosen=computed(()=>available.value.filter(f=>!excluded.value.includes(f.rel)))
const hud=computed(()=>available.value.filter(f=>index.value.get(f.key)?.kind==='dashboard'))
function hudOnly(only:boolean){
 const ids=new Set(hud.value.map(f=>f.rel))
 excluded.value=available.value.filter(f=>ids.has(f.rel)!==only).map(f=>f.rel)
}
const changed=computed(()=>chosen.value.filter(f=>!sameDraft(f)))
const all=computed(()=>available.value.length===chosen.value.length)
function toggle(path:string){excluded.value=excluded.value.includes(path)?excluded.value.filter(p=>p!==path):[...excluded.value,path]}
async function pause(){
 const paused=await api('pause',{paused:!session.value.paused})
 session.value={...session.value,paused}
 notify(paused?tr('已暂停队列。已开始提交的任务将继续。'):tr('队列已恢复'))
}
function unqueue(id:string){
 confirmAction(tr('取消排队？'),tr('不再自动写入此批次。已有待用素材和历史版本会保留。'),tr('取消排队'),async()=>{
  await api('unqueue',{id});await reload()
 })
}
</script>
<template>
 <section class="page pending grow"><div class="page-inner">
  <header class="head">
   <div class="titleline"><h1>{{tr("待应用")}}</h1><span>{{drafts.length}} {{tr("份",drafts.length)}}</span></div>
   <button v-if="db!.queue.length||session.paused" class="btn" @click="pause"><Play v-if="session.paused"/><Pause v-else/>{{session.paused?tr('恢复队列'):tr('暂停队列')}}</button>
  </header>
  <div v-if="db!.queue.length" class="stack gap12">
   <div class="spread"><h3 class="sectiontitle"><Clock/>{{tr("退出队列")}}</h3><span class="small" :class="session.paused?'accent':'muted'">{{session.paused?tr('自动应用已暂停'):session.gameOn?tr('请在游戏退出前保持工作室开启'):tr('游戏已退出，等待安全检查')}}</span></div>
   <article class="queued stack" v-for="p in db!.queue" :key="p.id">
    <div class="row">
     <span class="dot" :class="p.state==='blocked'?'danger':'accent'"/>
     <div class="stack gap4 grow">
      <b class="ellipsis">{{p.label}}</b>
      <small class="muted">{{shortTime(p.when)}} · {{p.items.length}} {{tr("份 ·",p.items.length)}} {{p.state==='blocked'?tr('已阻止'):p.state==='applying'?tr('执行中'):tr('等待执行')}}</small>
     </div>
     <button class="btn small" :disabled="p.state==='applying'" @click="unqueue(p.id)">{{tr("取消排队")}}</button>
    </div>
    <div v-if="p.error" class="callout error"><TriangleAlert/><span class="grow wrap">{{p.error}}</span><button class="link" v-if="p.recovery==='backup'||backupBlock" @click="navigate('backup')">{{tr('备份管理')}}</button></div>
    <p v-else-if="p.backupCount" class="small muted">{{t('执行时按需备份','On-demand backup when applied')}} · {{p.backupCount}} {{tr('个文件',p.backupCount)}} · {{prettyBytes(p.backupBytes??0,2)}}</p>
    <details v-if="p.items.length"><summary>{{tr("查看授权范围")}}</summary>
     <div class="spread small muted" v-for="r in p.items" :key="r.rel"><span class="ellipsis">{{r.rel}}</span><code>{{r.before.slice(0,8)}} → {{r.after.slice(0,8)}}</code></div>
    </details>
   </article>
  </div>
  <template v-if="drafts.length">
   <div class="actions cluster">
    <label class="check">
     <input type="checkbox" :disabled="!available.length" :checked="all&&!!available.length" :indeterminate="!all&&!!chosen.length" @change="excluded=all?available.map(f=>f.rel):[]"/>
     {{chosen.length?tr('已选 ')+chosen.length:tr('全选')}}
    </label>
    <template v-if="hud.length&&hud.length<available.length">
     <button class="tool small" @click="hudOnly(true)">{{tr('仅选仪表盘')}} · {{hud.length}}</button>
     <button class="tool small" @click="hudOnly(false)">{{tr('仅选仪表盘以外的素材')}}</button>
    </template>
    <span class="grow"/>
    <button class="icon" :title="tr('移出待应用')" :disabled="!chosen.length" @click="hideDraft(chosen)"><Trash2/></button>
    <button class="tool" :disabled="!chosen.length" @click="exportFiles(chosen,'draft')" data-export-drafts><Download/>{{tr("导出")}}</button>
    <button class="btn" :disabled="!chosen.length" @click="pinScheme(chosen)"><FolderPlus/>{{tr("保存方案")}}</button>
    <button class="btn primary" :disabled="!changed.length||pendingReview" data-apply-batch @click="applyDrafts(chosen)"><Check/>{{tr("检查并应用")}}</button>
   </div>
   <div class="hint"><ShieldCheck/>{{tr("左侧为当前文件，右侧为待用版本。只有确认修改或授权退出队列后才会写入。")}}</div>
   <div class="stack versions">
    <div class="row gap16 draft" v-for="f in drafts" :key="f.rel" :data-draft="f.rel">
     <input type="checkbox" :aria-label="f.rel" :checked="!queued.has(f.rel)&&!excluded.includes(f.rel)" :disabled="queued.has(f.rel)" @change="toggle(f.rel)"/>
     <button class="diff row" :title="tr('对比版本')" @click="see(f,'draft')">
      <Shot :f="f" :width="224"/><ArrowRight class="quiet"/><Shot :f="f" :width="224" from="draft"/>
     </button>
     <div class="stack grow gap6">
      <button class="row destination" @click="openAsset(f.key,f.variant)">
       <b class="ellipsis">{{title(index.get(f.key)!,f.variant)}}</b><ArrowUpRight/>
      </button>
      <small class="muted ellipsis">{{details(kindName[index.get(f.key)!.kind],secondaryRef(index.get(f.key)!),f.variant==='file'?'':versionName[f.variant],f.draft!.name)}}</small>
      <small v-if="f.key.startsWith('l')" class="compact-output muted">{{dimensions(f.draft!.info)}} · {{f.draft!.info.format}} · {{memoryLabel(f.draft!.size)}}</small>
      <span v-if="sameDraft(f)" class="small muted">{{tr("与当前内容一致，应用时跳过")}}</span>
      <span v-else-if="f.sha256!==f.draft!.expected" class="danger small">{{tr("目标已变化，请重新准备")}}</span>
      <span v-else-if="queued.has(f.rel)" class="accent small">{{tr("已排队")}}</span>
     </div>
     <div class="stack small muted gap4 params">
      <span>{{dimensions(f.draft!.info)}} · {{f.draft!.info.format||f.draft!.info.codec}}</span>
      <span>{{f.key.startsWith('l')?memoryLabel(f.draft!.size):prettyBytes(f.draft!.size)}} · {{shortTime(f.draft!.updated)}}</span>
     </div>
     <button class="icon" @click="see(f,'draft')" :title="tr('预览待用版本')"><Eye/></button>
     <button class="icon" @click="hideDraft([f])" :title="tr('移出此项')" :disabled="queued.has(f.rel)"><X/></button>
    </div>
   </div>
  </template>
  <div class="empty" v-else-if="!db!.queue.length">
   <Inbox/><h3>{{tr("暂无待应用素材")}}</h3>
   <p>{{tr("在素材库导入图片或视频，完成编辑并通过校验后，即可在这里比较版本、保存方案或一次应用多项修改。")}}</p>
   <div class="cluster"><button class="btn" @click="navigate('home')">{{tr("浏览素材")}}</button><button class="btn" @click="navigate('history')">{{tr("查看修改记录")}}</button></div>
  </div>
 </div></section>
</template>
<style scoped>
.pending .page-inner{gap:17px}
.queued{background:var(--panel);padding:15px 18px;border-radius:8px;border:var(--line)}
summary{color:var(--muted);cursor:pointer;font-size:.9rem}details>div{padding-top:7px}
.empty{min-height:54vh}
.actions{padding-block:9px;position:sticky;top:-2px;background:var(--bg);z-index:2;border-bottom:var(--line)}
.versions{gap:0}
.draft{padding:15px 2px;border-bottom:var(--line)}
.diff .shot{height:clamp(47px,5.6vw,77px);width:clamp(84px,9.5vw,133px)}
.destination{justify-content:flex-start}
.destination:hover{color:var(--accent)}
.destination svg{width:15px;opacity:.62}
.params{min-width:191px;text-align:right}
.compact-output{display:none}
@media(max-width:1120px){.draft{gap:10px}.params{display:none}.compact-output{display:block}}
</style>
