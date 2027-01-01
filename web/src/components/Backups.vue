<script setup lang="ts">
import {tr} from '../locale'
import {computed,ref} from 'vue'
import {Info as InfoIcon,FileCheck,Archive,HardDrive,ShieldCheck,ShieldAlert,CheckCircle2,Clock,Undo2,RefreshCw,History,AlertTriangle,FolderCheck,LockKeyhole,ArrowRight,Gamepad2} from 'lucide-vue-next'
import {assets,db,session,run,navigate,notify,fail,confirmAction,activeJobs,cancelJob,checkChanges,pendingReview} from '../studio'
import {prettyBytes,shortTime,spec,files,buildLabel} from '../model'
const info=computed(()=>db.value!.details)
const base=computed(()=>info.value.backup)
const busy=computed(()=>activeJobs.value.find(j=>['backup','verify','recover'].includes(j.action)))
const current=computed(()=>info.value.verified?.id===base.value?.manifest_sha256?info.value.verified:null)
const changed=computed(()=>assets.value.filter(a=>a.kind!=='extra').flatMap(a=>files(a)).filter(f=>(f.modified||f.categoryModified)&&f.sha256&&f.baseline))
const error=ref(''),pending=ref(false)
const dictionary:Record<string,string>={texture_library:tr('已有贴图素材库'),game:tr('游戏安装目录'),profile:tr('存档与配置'),prior_profile:tr('其他存档与配置'),local_config:tr('本机配置'),roaming_config:tr('漫游配置'),origin_local:tr('EA 本地内容'),custom:tr('自定义素材'),artwork:tr('自定义素材'),designs:tr('自定义素材')}
function label(key:string,location:string){
 if(location.endsWith(tr('贴图')))return tr('自定义贴图资料')
 if(key.includes('steam'))return tr('Steam 游戏资料')
 return dictionary[key.replace(/_\d+$/,'')]||key
}
const needsBackup=computed(()=>!base.value||info.value.versionChanged||!!info.value.profilesChanged)
const name=computed(()=>!base.value?tr('建立首次备份'):info.value.versionChanged?(info.value.matchingBackup?tr('复核并关联已有备份'):tr('为新版本建立备份')):info.value.profilesChanged?tr('补充存档与配置'):tr('完整复核'))
async function act(action:string,id=''){
 error.value='';pending.value=true
 try{
  const r=await run(action,{id,newVersion:!!base.value&&needsBackup.value},{focus:true,refresh:true})
  notify(action==='verify'?tr('完整复核通过，共 ')+r.count.toLocaleString()+tr(' 个文件',r.count):action==='backup'?(r.reused?tr('已有备份复核通过，已重新关联。'):tr('备份与源文件核验通过，已关联此版本。')):tr('已回退中断的变更。'),'success')
 }catch(e){error.value=(e as Error).message}finally{pending.value=false}
}
function start(){
 if(!needsBackup.value)act('verify')
 else if(info.value.versionChanged&&info.value.matchingBackup){
  const match=info.value.matchingBackup
  confirmAction(tr('重新关联已有备份？'),tr('找到了这个游戏版本的备份，位于 ')+match.path+tr('。将逐项复核 ')+match.count.toLocaleString()+tr(' 个文件和相关补充备份。通过后切换记录，游戏文件和现有备份都保持不变。'),tr('复核并关联'),()=>act('backup'))
 }
 else if(base.value&&!info.value.versionChanged&&info.value.profilesChanged)
  confirmAction(tr('备份新发现的资料？'),tr('将单独复制下方列出的存档和配置目录，完成逐项核验。接管前版本和历史记录保持不变。'),tr('补充备份'),()=>act('backup'))
 else confirmAction(name.value+'？',tr('将完整复制安装目录和已找到的存档、配置及相关资料，并逐个核对源文件和副本。当前已有的自定义内容会一起保留。请等到校验完成后再启动游戏。'),tr('建立备份'),()=>act('backup'))
}
</script>
<template>
 <section class="page grow"><div class="page-inner backups">
  <header class="head">
   <div class="titleline"><h1>{{tr("备份管理")}}</h1></div>
   <button class="btn" @click="navigate('history')"><History/>{{tr("修改记录")}}</button>
  </header>
  <div v-if="error" class="callout error"><ShieldAlert/>{{error}}</div>
  <div v-for="(problem,n) of info.problems" :key="n" class="callout error"><AlertTriangle/>{{problem}}</div>
  <div v-for="tid of info.interrupted" :key="tid" class="callout error row">
   <ShieldAlert/><div class="grow"><b>{{tr("检测到中断的应用")}}</b><p class="small">{{tr("请先退出游戏。仅恢复本次已经改动、且之后没有再变化的目标。事务")}} {{tid}}</p></div>
   <button class="btn" :disabled="session.gameOn||pending" @click="act('recover',tid)">{{tr("回退中断修改")}}</button>
  </div>
  <article class="safety stack gap16">
   <div v-if="info.missingProfiles?.length" class="stack gap6">
    <b>{{tr("尚未纳入备份的资料目录")}}</b>
    <code class="wrap muted" v-for="path in info.missingProfiles" :key="path">{{path}}</code>
   </div>
   <div class="row gap16">
    <div class="shield" :class="{safe:base&&!info.problems.length}"><ShieldCheck v-if="base"/><Archive v-else/></div>
    <div class="stack gap4 grow">
     <h2>{{base?tr('接管前版本'):tr('保护当前安装')}}</h2>
     <p class="small" v-if="base">{{shortTime(base.started_at)}}　·　{{base.count.toLocaleString()}} {{tr("个文件　·",base.count)}}　{{prettyBytes(base.bytes,2)}}</p>
     <p class="small" v-else>{{tr("建立完整备份并通过校验后才能写入游戏。")}}</p>
    </div>
    <button class="btn" :class="{primary:needsBackup}" :disabled="pending||!!busy||(needsBackup&&session.gameOn)" @click="start" data-verify>
     <RefreshCw v-if="!needsBackup" :class="{spinner:busy?.action==='verify'}"/><FolderCheck v-else/>{{name}}
    </button>
   </div>
   <div class="stack" v-if="busy">
    <div class="spread small"><b>{{busy.title}}</b><span class="race accent">{{(100*busy.progress).toFixed(1)}}%</span></div>
    <div class="progress"><i :style="{width:busy.progress*100+'%'}"/></div>
    <div class="spread"><span class="muted small ellipsis">{{busy.detail}}</span><button v-if="busy.canCancel" class="link" @click="cancelJob(busy.id)">{{tr("取消")}}</button></div>
   </div>
   <div class="hint"><InfoIcon/>{{tr("完整备份保留首次接管时已经存在的修改。恢复素材只会触及经确认的目标，不会回写存档、设置或更改其他资料。")}}</div>
   <div v-if="session.gameOn&&needsBackup" class="callout"><Gamepad2/>{{tr("请先退出游戏再建立备份。")}}</div>
   <div v-if="base" class="stack gap8 backup-info">
    <div class="row gap16"><span>{{tr("最近完整校验")}}</span><b :class="current&&!current.ok?'danger':'positive'">{{current&&!current.ok?tr('未通过'):tr('通过')}}　{{shortTime(current?.when||base.verified_at)}}</b></div>
    <div class="row gap16" v-if="buildLabel(base?.capturedBuild)"><span>{{tr("接管时版本")}}</span><code>{{buildLabel(base?.capturedBuild)}}</code></div>
    <div class="row gap16"><span>{{tr("保存位置")}}</span><code>{{base.path}}</code></div>
    <div class="row gap16"><span>{{tr("清单 SHA-256")}}</span><code>{{base.manifest_sha256}}</code></div>
    <div v-if="current?.errors?.length" class="callout error wrap">{{tr("发现")}} {{current.errorCount}} {{tr("项问题",current.errorCount)}}　{{current.errors.slice(0,8).join(' · ')}}</div>
   </div>
   <div class="spread">
    <span class="small muted">{{tr("工作区可用")}} {{prettyBytes(info.free)}}　{{tr("·　游戏盘可用")}} {{prettyBytes(info.gameFree)}}</span>
    <button class="btn" :disabled="!changed.length||pending||pendingReview||needsBackup" @click="checkChanges(changed.map(t=>spec(t,'baseline')),tr('批量恢复接管前版本'))"><Undo2/>{{tr("恢复已改动素材 ·")}} {{changed.length}}</button>
   </div>
  </article>
  <section class="stack">
   <h3 class="sectiontitle"><HardDrive/>{{base?tr('已封存的来源'):tr('将备份的来源')}}</h3>
   <div class="source row" v-for="(where,k) in (base?.roots||db!.sources)" :key="k">
    <div class="stack gap6 grow"><b>{{label(String(k),String(where))}}</b><code class="muted">{{where}}</code></div>
    <div v-if="base?.sources[k]" class="row gap16 muted small"><span>{{base.sources[k].files.toLocaleString()}} {{tr("个文件",base.sources[k].files)}}</span><span class="race">{{prettyBytes(base.sources[k].bytes,2)}}</span></div>
   </div>
  </section>
  <section class="stack">
   <h3 class="sectiontitle"><FileCheck/>{{tr("游戏原版核对")}}</h3>
   <p v-if="db!.stock.available&&db!.stock.when">{{tr("Steam 本地清单对应的构建中，")}}{{db!.stock.matched?.toLocaleString()}} / {{db!.stock.total?.toLocaleString()}} {{tr("个接管时的可编辑资源与记录一致。未收录或不匹配的文件会保留，详情见各素材的版本页。")}}</p>
   <p v-else>{{db!.stock.reason||tr('尚未完成接管前版本与本机清单的对照。')}}</p>
   <div class="hint"><LockKeyhole/>{{tr("只使用本机已有的校验记录和通过复核的副本，不会触发 Steam 下载或验证完整性。")}}</div>
  </section>
  <section v-if="info.profileBackups?.length" class="stack">
   <h3>{{tr("补充存档与配置")}}</h3>
   <div class="source stack" v-for="b in info.profileBackups" :key="b.path">
    <b>{{shortTime(b.started_at)}} · {{b.count.toLocaleString()}} {{tr("个文件 ·",b.count)}} {{prettyBytes(b.bytes)}}</b>
    <code>{{b.path}}</code>
    <code class="muted" v-for="where of Object.values(b.roots)" :key="String(where)">{{where}}</code>
   </div>
  </section>
  <section v-if="info.otherBackups.length" class="stack"><h3>{{tr("其他封存版本")}}</h3><p>{{tr("仅用于保存旧版本。当前游戏不会自动使用其他版本的素材。")}}</p>
   <div v-for="b in info.otherBackups" :key="b.path" class="source stack">
    <b>{{shortTime(b.started_at)}} · {{prettyBytes(b.bytes)}}　{{buildLabel(b.capturedBuild)}}</b>
    <code>{{b.path}}</code>
    <code v-for="extra of b.profileBackups" :key="extra.path" class="muted">{{tr("补充备份")}}　{{extra.path}}</code>
   </div>
  </section>
  <details v-if="base" class="restore-notes">
   <summary>{{tr("如何找回备份里的存档或设置？")}}</summary>
   <p>{{tr("请先退出游戏并另存现有进度。按上方版本、备份日期和来源目录找到对应副本，在")}} <code>manifest.json</code> {{tr("的 roots 中核对原路径。需要手动恢复时，只复制确认过的文件，并留意云端同步提示。工作室的素材恢复不会修改这些数据。")}}</p>
  </details>
 </div></section>
</template>
<style scoped>
.backups{max-width:1050px}
.safety{background:var(--panel);border:var(--line);border-radius:9px;padding:clamp(15px,2vw,27px)}
.shield{border-radius:10px;width:50px;height:50px;display:grid;place-items:center;color:var(--accent);background:var(--glow)}
.shield.safe{color:var(--green);background:#83cfac0f}
.shield svg{width:28px;height:28px;stroke-width:1.45}
.backup-info{border-block:var(--line);padding:15px 0;font-size:.93rem}
.backup-info span{color:var(--muted);width:110px;flex:none}
.backup-info code,.source code{font-size:.88rem}
.source{border-bottom:var(--line);padding:8px 1px 14px}
.source span.race{width:91px;text-align:right;font-size:.94rem}
.backups p{font-size:.94rem}
.restore-notes{padding-bottom:12px}
.restore-notes summary{cursor:pointer;color:var(--body)}
.restore-notes p{padding-top:10px;line-height:1.75}
.backups code{overflow-wrap:anywhere}
@media(max-width:940px){.backup-info span{width:94px}.source span.race{width:72px}}
</style>
