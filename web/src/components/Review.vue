<script setup lang="ts">
import {tr,text as t} from '../locale'
import {ref,computed,watch} from 'vue'
import {ArrowRight,Clock,Check,ShieldCheck,AlertTriangle,ChevronDown,LockKeyhole,Gamepad2,LoaderCircle,Inbox} from 'lucide-vue-next'
import {type ReviewItem,originName,prettyBytes,versionName,title} from '../model'
import {memoryLabel} from '../quality'
import {review,session,db,index,byPath,mapping,fileRaces,run,notify,navigate,cancelJob,fail,rescan,backupBlock,demandBackup} from '../studio'
import Modal from './Modal.vue'
import Shot from './Shot.vue'
const plan=review.value!
const backupId=db.value?.details.backup?.manifest_sha256
const recovery=ref('')
const backupIssue=computed(()=>!applying.value&&(recovery.value==='backup'||!!backupBlock.value||db.value?.details.backup?.manifest_sha256!==backupId))
function manage(){review.value=undefined;navigate('backup')}
const game=ref(plan.running)
const applying=ref(false),left=ref(false),external=ref(false),error=ref(''),jobId=ref('')
const mode=ref<'after'|'live'|'now'>(game.value?'after':'now')
const details=computed(()=>Array.from(new Set(plan.items.map(e=>e.instruction))))
const needsScene=computed(()=>mode.value==='live'&&game.value)
const stale=computed(()=>{
 if(applying.value)return false
 if(plan.items.some(r=>byPath.value.get(r.rel)?.sha256!==r.before))return true
 return Object.entries(plan.draftRevisions||{}).some(([token,revision])=>{
  const [key,v]=token.split('.')
  return index.value.get(key)?.files[v as ReviewItem['variant']]?.draftRev!==revision
 })
})
const permitted=computed(()=>!backupIssue.value&&!stale.value&&!applying.value&&(!needsScene.value||plan.canHot&&left.value)&&(!plan.external||external.value))
const progress=computed(()=>session.value.jobs.find(j=>j.id===jobId.value))
const sources=(r:any)=>r.id?{id:String(r.id)}:undefined
const showCount=ref(10)
const impact=computed(()=>new Map(plan.items.flatMap(row=>{
 const a=index.value.get(row.key)
 return a?.kind==='loading'?[[row.rel,fileRaces(a)] as const]:[]
})))
const visibleSlots=ref<string[]>([])
function toggleRow(rel:string){
 const i=visibleSlots.value.indexOf(rel)
 if(i<0)visibleSlots.value.push(rel);else visibleSlots.value.splice(i,1)
}
// The page's native order and the selection order need not agree.
function owners(row:ReviewItem){
 return (row.owners||[]).map(key=>index.value.get(key)).flatMap(a=>{
  const id=a?.files.file?.info.resource_ids?.I
  return a&&id&&row.iconIds?.includes(id)?[{name:title(a),ref:a.ref,id:String(id)}]:[]
 })
}
const label=computed(()=>mode.value==='live'?tr('离开场景后应用'):mode.value==='after'?tr('加入退出队列'):tr('确认应用'))
watch(()=>session.value.gameOn,flag=>{
 if(!applying.value&&flag!==game.value){game.value=flag;mode.value=flag?'after':'now';left.value=false}
})
async function submit(){
 if(!permitted.value||error.value)return
 applying.value=true
 try{
  const value=await run('apply',{id:plan.id,mode:mode.value,externalOK:external.value,left:left.value},{refresh:true,focus:true,onId:id=>jobId.value=id})
  review.value=undefined
  if(value.queued){
   notify(session.value.paused?tr('已保存至暂停中的队列，请在待应用中恢复执行。'):tr('已加入退出队列。保持工作室打开，游戏退出后会再次核验。'),'success',tr('查看队列'),()=>navigate('pending'))
  }else{
   const detail=value.hot?value.instructions.join(' '):tr('启动游戏后查看实际效果。')
   notify(tr('已写入并复核 ')+value.count+tr(' 个文件。',value.count)+t('',' ')+detail,'success',tr('查看记录'),()=>navigate('history'))
  }
 }catch(e){
  error.value=(e as Error).message
  const job=e as {recovery?:string,status?:string}
  recovery.value=job.recovery||(job.status==='conflict'?'scan':'')
  applying.value=false
 }
}
</script>
<template>
 <Modal :title="tr('确认修改')" :width="688" :locked="applying" @close="review=undefined">
  <template #icon><ShieldCheck/></template>
  <div class="stack gap16">
   <div class="spread"><b class="wrap">{{plan.label}}</b><span class="small muted">{{plan.items.length}} {{tr("个文件",plan.items.length)}} <template v-if="plan.skipped">{{tr("· 跳过相同内容")}} {{plan.skipped}}</template></span></div>
   <div class="callout error" role="alert" v-if="stale"><AlertTriangle/>{{tr("目标或待用版本已变化。请关闭此窗口，重新核对后再应用。")}}</div>
   <div v-if="impact.size&&mapping.notice" class="callout" data-map-warning><AlertTriangle/>{{mapping.notice}}</div>
   <div class="diffs scroll">
    <div v-for="r of plan.items.slice(0,showCount)" :key="r.rel" class="file-change" :data-target="r.rel">
    <div class="row diff">
     <div v-if="r.from==='palette'" class="row gap6" data-peak-plan>
      <span v-for="c in r.colours" :key="c" :style="{display:'inline-block',borderRadius:'50%',width:'18px',height:'18px',background:c}" :title="c"/>
      <span v-if="!r.colours?.length">{{t('恢复原色表','Restore palette')}}</span>
     </div>
     <template v-else-if="r.from==='icons'&&r.iconIds?.length&&index.get(r.key)?.files.file">
      <Shot :f="index.get(r.key)!.files.file!" :width="128" :extra="{role:'slot',icon:String(r.iconIds[0])}"/>
      <ArrowRight class="quiet"/>
      <Shot :f="index.get(r.key)!.files.file!" :width="128" from="icons" :extra="{id:plan.id,role:'slot',icon:String(r.iconIds[0])}"/>
     </template>
     <template v-else-if="index.get(r.key)?.files[r.variant]">
      <Shot :f="index.get(r.key)!.files[r.variant]!" :width="160"/>
      <ArrowRight class="quiet"/>
      <Shot :f="index.get(r.key)!.files[r.variant]!" :width="160" :from="r.from" :extra="sources(r)"/>
     </template>
     <div class="stack gap4 grow">
      <div class="row gap6">
       <b class="wrap">{{r.from==='icons'?r.name:index.get(r.key)?title(index.get(r.key)!,r.variant):r.name}}</b><small class="muted">{{versionName[r.variant]}} · {{demandBackup&&r.from==='baseline'?t('首次写入前','Before first write'):originName[r.from]}}</small><span v-if="r.external" class="badge danger">{{tr("外部改动")}}</span>
      </div>
      <button v-if="r.owners&&r.owners.length>1" type="button" class="row gap4 link small peek" :aria-expanded="visibleSlots.includes(r.rel)" data-slots @click="toggleRow(r.rel)">
       {{visibleSlots.includes(r.rel)?tr('收起对比'):tr('查看全部 ')+r.owners.length+tr(' 个图标',r.owners.length)}}<ChevronDown/>
      </button>
      <small v-else-if="r.owners?.length" class="muted wrap">{{tr("对应图案")}}　{{r.owners[0].slice(1)}} {{tr("· 仅更新此格")}}</small>
      <small class="mono ellipsis muted" :title="r.rel">{{r.rel}}</small>
     </div>
     <div class="versions small muted stack gap4" :title="r.before+' → '+r.after">
      <span>{{r.texture?memoryLabel(r.beforeSize):prettyBytes(r.beforeSize)}}</span>
      <b class="subtle">{{r.texture?memoryLabel(r.afterSize):prettyBytes(r.afterSize)}}</b>
      <span v-if="r.texture" class="subtle" data-output-spec>{{r.texture.width}} × {{r.texture.height}} · {{r.texture.format}}</span>
     </div>
    </div>
    <details v-if="impact.get(r.rel)?.length" class="references" data-affected>
     <summary>{{mapping.label}} · {{impact.get(r.rel)!.length}} {{tr("个入口",impact.get(r.rel)!.length)}}{{index.get(r.key)?.note.events?tr(' · 个人标注不会更改游戏引用'):''}}</summary>
     <div class="entry" v-for="e in impact.get(r.rel)" :key="e.key">
      <b class="wrap">{{e.name_en}}</b>
      <small class="muted wrap">{{e.scene}} · {{e.faction}} · {{e.mode}} · {{e.region}}</small>
     </div>
    </details>
    <p v-else-if="impact.has(r.rel)" class="small muted">{{tr("未找到游戏文件中的关联入口，实际影响范围待核对。")}}</p>
    <div v-if="visibleSlots.includes(r.rel)&&index.get(r.key)?.files.file" class="slots">
     <div v-for="item of owners(r)" :key="item.id" class="row gap8 slot">
      <Shot :f="index.get(r.key)!.files.file!" :width="128" :extra="{role:'slot',icon:item.id}" :alt="item.name+tr(' · 当前')"/>
      <ArrowRight class="quiet"/>
      <Shot :f="index.get(r.key)!.files.file!" :width="128" from="icons" :extra="{id:plan.id,role:'slot',icon:item.id}" :alt="item.name+tr(' · 修改后')"/>
      <div class="stack gap4 grow"><b class="ellipsis">{{item.name}}</b><small class="mono muted">{{item.ref}}</small></div>
     </div>
    </div>
    </div>
    <button v-if="plan.items.length>showCount" class="tool small fill" @click="showCount+=40">{{tr("继续查看 · 剩余")}} {{plan.items.length-showCount}} {{tr("个",plan.items.length-showCount)}}</button>
   </div>
   <div class="stack gap6 backup-cost" v-if="demandBackup" data-backup-plan>
    <div class="row gap8"><ShieldCheck class="positive"/><b>{{t('按需备份','On-demand backup')}}</b>
     <b class="accent" v-if="plan.backupCount">{{plan.backupCount}} {{tr('个文件',plan.backupCount)}} · {{prettyBytes(plan.backupBytes??0,2)}}</b>
    </div>
    <p class="small">{{plan.backupCount?t('写入前会自动备份并校验这些文件的当前版本。退出队列会在执行时备份。','Studio will back up and verify these new targets before writing. Queued changes are backed up when the queue runs.'):t('将复用已经保护的副本。','Studio will reuse the existing backups.')}}</p>
   </div>
   <div class="hint"><ShieldCheck class="positive"/>{{tr("将先为每个目标保留当前版本。写入后逐项复核，可从修改记录恢复。")}}</div>
   <div v-if="game" class="running stack gap12">
    <div class="row"><Gamepad2 class="positive"/><b class="grow">{{tr("游戏运行中")}}</b>
     <div class="segment">
      <button :class="{active:mode==='after'}" @click="mode='after'" :disabled="applying">{{tr("退出后应用")}}</button>
      <button v-if="plan.canHot" data-live :class="{active:mode==='live'}" @click="mode='live'" :disabled="applying">{{tr("热替换")}}</button>
     </div>
    </div>
    <template v-if="mode==='after'">
     <p class="small">{{tr("请保持工作室打开。退出游戏后会再次检查文件和安装版本，如有变化则暂停。可在待应用页取消排队。")}}</p>
     <div v-if="!plan.canHot" class="hint"><Clock/>{{tr("包含尚未验证热替换的目标。")}}</div>
     <div v-if="session.paused" class="hint accent">{{tr("队列已暂停，恢复执行后才会应用。")}}</div>
    </template>
    <template v-else>
     <div class="hint" v-for="m of details" :key="m"><ArrowRight/>{{m}}</div>
     <div class="hint">{{tr("工作室无法判断游戏页面。写入成功后仍需回到游戏查看是否已重新加载。")}}</div>
     <label class="check"><input data-left type="checkbox" v-model="left" :disabled="applying"/>{{tr("我已离开以上所有相关场景")}}</label>
    </template>
   </div>
   <div v-if="plan.external" class="callout error stack">
    <div class="row"><AlertTriangle/>{{tr("检测到外部改动，可能来自其他工具。请确认左侧的当前内容。")}}</div>
    <label class="check"><input type="checkbox" v-model="external" :disabled="applying"/>{{tr("我已核对改动，同意保留现有副本后替换")}}</label>
   </div>
   <div class="callout error" v-if="error||backupIssue"><AlertTriangle/>{{error||backupBlock||tr('备份或游戏版本需要检查')}}</div>
   <div class="stack gap6" v-if="applying">
    <div class="spread small"><span>{{progress?.detail||tr('复核待应用内容')}}</span><b class="race">{{Math.floor(100*(progress?.progress||0))}}%</b></div>
    <div class="progress"><i :style="{width:100*(progress?.progress||0)+'%'}"/></div>
   </div>
  </div>
  <template #actions>
   <span class="grow muted small" v-if="!error&&!backupIssue">{{mode==='after'?tr('授权游戏退出后应用所列版本'):tr('仅写入列表内的游戏素材')}}</span>
   <button v-if="applying" class="btn" :disabled="!progress?.canCancel" @click="cancelJob(jobId)">{{progress?.canCancel?tr('取消准备'):tr('正在提交')}}</button>
   <template v-else>
    <button class="btn" @click="review=undefined">{{error||backupIssue?tr('关闭'):tr('取消')}}</button>
    <button v-if="backupIssue" class="btn primary" @click="manage" data-backup-manage>{{tr("备份管理")}}</button>
    <button v-else-if="error&&recovery==='scan'" class="btn primary" @click="review=undefined;rescan(true)">{{tr("重新核对索引")}}</button>
    <button v-else-if="!error" class="btn primary" :disabled="!permitted" data-commit @click="submit"><Check/>{{label}}</button>
   </template>
  </template>
 </Modal>
</template>
<style scoped>
.backup-cost{border:var(--line);border-radius:7px;padding:11px 14px;background:#ffffff03}
.backup-cost b.accent{margin-left:auto}
.diffs{border-block:var(--line);max-height:min(36vh,425px);min-height:68px;flex-shrink:0}
.diff{padding:10px 1px}
.file-change:not(:last-child){border-bottom:var(--line)}
.peek{align-self:flex-start}
.references{margin:0 0 10px 0;font-size:.9rem}
.references summary{cursor:pointer;color:var(--accent);width:fit-content}
.entry{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.35fr);gap:10px;padding:6px 12px;background:var(--hover);margin-top:5px}
.entry b{font-weight:500}.entry small{font-size:.95em}
.peek[aria-expanded=true] svg{transform:rotate(180deg)}
.slots{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px 20px;background:var(--hover);padding:12px;margin:0 0 10px;border-radius:6px}
.slot .shot{width:42px;border-radius:4px}
.slot svg{width:13px}
.slot b{font-size:.94rem}
.diff .shot{width:75px;height:47px;aspect-ratio:auto;border-radius:4px}
.diff .versions{min-width:74px;text-align:right}
.diff b{font-size:.96rem}.diff svg{width:15px}
.running{border:1px solid #83cfac22;background:#83cfac08;border-radius:7px;padding:12px 15px}
</style>
