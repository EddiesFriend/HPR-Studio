<script setup lang="ts">
import {tr,text as t} from '../locale'
import {computed,ref} from 'vue'
import {Info as InfoIcon,FileCheck,Archive,HardDrive,ShieldCheck,ShieldAlert,CheckCircle2,Clock,Undo2,RefreshCw,History,AlertTriangle,FolderCheck,LockKeyhole,ArrowRight,Gamepad2} from 'lucide-vue-next'
import {assets,db,session,run,navigate,notify,confirmAction,activeJobs,cancelJob,checkChanges,pendingReview,backupBlock,backupChoice} from '../studio'
import {prettyBytes,shortTime,spec,files,buildLabel} from '../model'
const info=computed(()=>db.value!.details)
const base=computed(()=>info.value.backup)
const busy=computed(()=>activeJobs.value.find(j=>['backup','verify','recover','apply','queue_apply'].includes(j.action)))
const mode=ref(backupChoice.value)
backupChoice.value='demand'
const fresh=computed(()=>!base.value? !backupBlock.value:info.value.versionChanged&&!info.value.matchingBackup)
const demand=computed(()=>fresh.value?mode.value==='demand':base.value?.mode==='demand')
const blocked=computed(()=>!base.value&&!!backupBlock.value)
const sources=computed(()=>{
 if(!fresh.value)return base.value?.roots||{}
 return Object.fromEntries(Object.entries(db.value!.sources).filter(([name])=>name!=='game'||!demand.value))
})
const modeLabel=(value:string)=>value==='demand'?t('按需备份','On-demand backup'):t('完整备份','Full backup')
const modeName=computed(()=>modeLabel(fresh.value?mode.value:base.value?.mode))
const countGame=computed(()=>base.value?.protectedCount??base.value?.sources?.game?.files??0)
const bytesGame=computed(()=>base.value?.protectedBytes??base.value?.sources?.game?.bytes??0)
const current=computed(()=>info.value.verified?.id===base.value?.manifest_sha256?info.value.verified:null)
const changed=computed(()=>assets.value.filter(a=>a.kind!=='extra').flatMap(a=>files(a)).filter(f=>(f.modified||f.categoryModified)&&f.sha256&&f.baseline))
const error=ref(''),pending=ref(false)
const noChange=computed(()=>!!info.value.interrupted.length||blocked.value||pending.value||!!busy.value)
const dictionary:Record<string,string>={texture_library:tr('已有贴图素材库'),game:tr('游戏安装目录'),profile:tr('存档与配置'),prior_profile:tr('其他存档与配置'),local_config:tr('本机配置'),roaming_config:tr('漫游配置'),origin_local:tr('EA 本地内容'),custom:tr('自定义素材'),artwork:tr('自定义素材'),designs:tr('自定义素材')}
function label(key:string,location:string){
 if(location.endsWith(tr('贴图')))return tr('自定义贴图资料')
 if(key.includes('steam'))return tr('Steam 游戏资料')
 return dictionary[key.replace(/_\d+$/,'')]||key
}
const needsBackup=computed(()=>!base.value||info.value.versionChanged||!!info.value.profilesChanged)
const name=computed(()=>fresh.value?
  (demand.value?t('启用按需备份','Enable on-demand'):t('建立完整备份','Create full backup')):
  !base.value?tr('检查备份'):info.value.versionChanged?tr('复核并关联已有备份'):info.value.profilesChanged?tr('补充存档与配置'):tr('完整复核'))
async function act(action:string,id=''){
 error.value='';pending.value=true
 try{
  const options=action==='backup'?{newVersion:!!base.value&&needsBackup.value,mode:fresh.value?mode.value:(info.value.matchingBackup?.mode??base.value?.mode??'full')}:{id}
  const r=await run(action,options,{focus:true,refresh:true})
  notify(action==='verify'?tr('完整复核通过，共 ')+r.count.toLocaleString()+tr(' 个文件',r.count):action==='backup'?(r.reused?tr('已有备份复核通过，已重新关联。'):tr('备份与源文件核验通过，已关联此版本。')):tr('已回退中断的变更。'),'success')
 }catch(e){error.value=(e as Error).message}finally{pending.value=false}
}
function start(){
 if(noChange.value||(needsBackup.value&&session.value.gameOn))return
 if(!needsBackup.value)act('verify')
 else if(info.value.versionChanged&&info.value.matchingBackup){
  const match=info.value.matchingBackup
  confirmAction(tr('重新关联已有备份？'),tr('找到了这个游戏版本的备份，位于 ')+match.path+tr('。将逐项复核 ')+match.count.toLocaleString()+tr(' 个文件和相关补充备份。通过后切换记录，游戏文件和现有备份都保持不变。'),tr('复核并关联'),()=>act('backup'))
 }
 else if(base.value&&!info.value.versionChanged&&info.value.profilesChanged)
  confirmAction(tr('备份新发现的资料？'),tr('将单独复制下方列出的存档和配置目录，完成逐项核验。接管前版本和历史记录保持不变。'),tr('补充备份'),()=>act('backup'))
 else{
  const message=demand.value?t('先核对版本并备份存档和配置。每个游戏文件以首次写入前的实际内容为准，备份并校验通过后才会修改。','Studio checks the game version and backs up saves and settings now. Each game file is backed up and verified as it exists just before the first write.'):
    tr('将完整复制安装目录和已找到的存档、配置及相关资料，并逐个核对源文件和副本。当前已有的自定义内容会一起保留。请等到校验完成后再启动游戏。')
  confirmAction(name.value+t('？','?'),message+'\n\n'+t('该游戏版本的备份方式确定后不可切换。','The backup mode cannot be changed for this game version.'),name.value,()=>act('backup'))
 }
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
  <div class="callout error wrap" v-if="backupBlock&&!info.problems.includes(backupBlock)&&!info.interrupted.length"><ShieldAlert/>{{backupBlock}}</div>
  <div v-if="info.incompleteCount" class="hint wrap" data-backup-incomplete><InfoIcon/>{{t('发现 '+info.incompleteCount+' 份未完成的副本，已保留，不作为可恢复的备份。','Unfinished copies are kept separately and excluded from recovery ('+info.incompleteCount+').')}}</div>
  <div v-for="tid of info.interrupted" :key="tid" class="callout error row">
   <ShieldAlert/><div class="grow"><b>{{tr("检测到中断的应用")}}</b><p class="small">{{tr("请先退出游戏。仅恢复本次已经改动、且之后没有再变化的目标。事务")}} {{tid}}</p></div>
   <button class="btn" :disabled="session.gameOn||pending||!!busy" @click="act('recover',tid)">{{tr("回退中断修改")}}</button>
  </div>
  <article class="safety stack gap16">
   <div v-if="fresh" class="stack gap12">
    <h2>{{base?t('为当前游戏版本选择备份方式','Protect this game version'):t('选择备份方式','Choose a backup mode')}}</h2>
    <div class="mode-grid" role="radiogroup" :aria-label="t('备份方式','Backup mode')">
     <label v-for="id in (['demand','full'] as const)" :key="id" :class="{chosen:id===mode}" class="stack gap8" :data-backup-mode="id">
      <span class="row gap8"><input type="radio" v-model="mode" :value="id" name="backupMode" :disabled="noChange"/>
       <b>{{modeLabel(id)}}</b><small v-if="id==='demand'" class="accent">{{t('推荐','Recommended')}}</small></span>
      <p>{{id==='demand'?t('现在备份存档和配置。游戏素材在首次写入前单独备份并校验。','Save profiles and settings now. Back up and verify each asset before its first change.'):t('立即复制整个游戏目录、存档和配置，并逐一校验。需要更多空间和时间。','Copy and verify the whole game, saves and settings now. This takes more space and time.')}}</p>
     </label>
    </div>
    <div class="hint"><InfoIcon/>{{t('此版本只能选一次。按需备份会保留首次写入前的实际内容，包括之前由其他工具做的修改。','You can choose once per game version. On-demand copies include any changes made by other tools before Studio first writes to each file.')}}</div>
   </div>
   <div v-if="info.missingProfiles?.length" class="stack gap6">
    <b>{{tr("尚未纳入备份的资料目录")}}</b>
    <code class="wrap muted" v-for="path in info.missingProfiles" :key="path">{{path}}</code>
   </div>
   <div class="row gap16 archive-head">
    <div class="shield" :class="{safe:base&&!info.problems.length&&!backupBlock}"><ShieldCheck v-if="base&&!backupBlock"/><Archive v-else/></div>
    <div class="stack gap4 grow">
     <h2>{{fresh?tr('保护当前安装'):base?modeName:tr('检查备份')}}</h2>
     <p v-if="fresh" class="small wrap">{{buildLabel(info.build)}} · {{info.game}}</p>
     <p class="small" v-else-if="base">{{shortTime(base.started_at)}}　·　{{base.count.toLocaleString()}} {{tr("个文件　·",base.count)}}　{{prettyBytes(base.bytes,2)}}</p>
     <p v-if="!fresh&&base&&demand" class="small" data-protected-count>{{t('已保护游戏文件','Game files protected')}} · {{countGame.toLocaleString()}} · {{prettyBytes(bytesGame,2)}}</p>
    </div>
    <button class="btn" :class="{primary:needsBackup}" :disabled="noChange||(needsBackup&&session.gameOn)" @click="start" data-verify>
     <RefreshCw v-if="!needsBackup" :class="{spinner:busy?.action==='verify'}"/><FolderCheck v-else/>{{name}}
    </button>
   </div>
   <div class="stack" v-if="busy">
    <div class="spread small"><b>{{busy.title}}</b><span class="race accent">{{(100*busy.progress).toFixed(1)}}%</span></div>
    <div class="progress"><i :style="{width:busy.progress*100+'%'}"/></div>
    <div class="spread"><span class="muted small ellipsis">{{busy.detail}}</span><button v-if="busy.canCancel" class="link" @click="cancelJob(busy.id)">{{tr("取消")}}</button></div>
   </div>
   <div class="hint" v-if="!fresh&&base"><InfoIcon/>{{demand?t('未经修改的文件可能尚无副本。首次写入前会自动备份并校验，之后复用。恢复只涉及已选素材，存档和配置不变。','Untouched files may have no copy yet. Studio verifies a copy before first writing each file and reuses it later. Restore changes only selected assets. Saves and settings stay untouched.'):tr("完整备份保留首次接管时已经存在的修改。恢复素材只会触及经确认的目标，不会回写存档、设置或更改其他资料。")}}</div>
   <div v-if="session.gameOn&&needsBackup" class="callout"><Gamepad2/>{{tr("请先退出游戏再建立备份。")}}</div>
   <div v-if="base" class="stack gap8 backup-info">
    <b v-if="info.versionChanged" class="accent">{{t('之前关联的版本 · ','Previously linked version · ')}}{{modeLabel(base.mode)}}</b>
    <div class="row gap16"><span>{{current?tr("最近完整校验"):t('初始备份校验','Initial check')}}</span><b :class="current&&!current.ok?'danger':'positive'">{{current&&!current.ok?tr('未通过'):tr('通过')}}　{{shortTime(current?.when||base.verified_at)}}</b></div>
    <div class="row gap16" v-if="buildLabel(base?.capturedBuild)"><span>{{tr("接管时版本")}}</span><code>{{buildLabel(base?.capturedBuild)}}</code></div>
    <div class="row gap16"><span>{{tr("保存位置")}}</span><code>{{base.path}}</code></div>
    <div class="row gap16"><span>{{base.mode==='demand'?t('初始清单 SHA-256','Initial SHA-256'):tr("清单 SHA-256")}}</span><code>{{base.manifest_sha256}}</code></div>
    <div v-if="current?.errors?.length" class="callout error wrap">{{tr("发现")}} {{current.errorCount}} {{tr("项问题",current.errorCount)}}　{{current.errors.slice(0,8).join(' · ')}}</div>
   </div>
   <div class="spread storage">
    <span class="small muted">{{tr("工作区可用")}} {{prettyBytes(info.free)}}　{{tr("·　游戏盘可用")}} {{prettyBytes(info.gameFree)}}</span>
    <button class="btn" :disabled="!changed.length||noChange||pendingReview||needsBackup||!!backupBlock" @click="checkChanges(changed.map(f=>spec(f,'baseline')),demand?t('恢复首次写入前的版本','Restore first-write backups'):tr('批量恢复接管前版本'))"><Undo2/>{{tr("恢复已改动素材 ·")}} {{changed.length}}</button>
   </div>
  </article>
  <section class="stack">
   <h3 class="sectiontitle"><HardDrive/>{{fresh?tr('将备份的来源'):tr('已封存的来源')}}</h3>
   <p class="small" v-if="fresh&&demand&&!Object.keys(sources).length">{{t('未发现存档或配置目录。将先记录游戏版本。','No save or settings folders found. Studio will record the game version.')}}</p>
   <div class="source row" v-for="(where,k) in sources" :key="k">
    <div class="stack gap6 grow"><b>{{label(String(k),String(where))}}<span v-if="k==='game'&&demand" class="muted"> · {{t('仅已保护的文件','Protected files only')}}</span></b><code class="muted">{{where}}</code></div>
    <div v-if="!fresh&&base?.sources[k]" class="row gap16 muted small"><span>{{base.sources[k].files.toLocaleString()}} {{tr("个文件",base.sources[k].files)}}</span><span class="race">{{prettyBytes(base.sources[k].bytes,2)}}</span></div>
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
    <b>{{modeLabel(b.mode)}} · {{shortTime(b.started_at)}} · {{prettyBytes(b.bytes)}}　{{buildLabel(b.capturedBuild)}}</b>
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
.mode-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.mode-grid label{border:var(--line);border-radius:8px;padding:15px 17px;cursor:pointer;background:#ffffff02}
.mode-grid label:hover{background:var(--hover)}
.mode-grid label.chosen{border-color:var(--accent);background:var(--glow)}
.mode-grid label p{line-height:1.55}
.mode-grid small{margin-left:auto}
.storage,.archive-head,.mode-grid label span{flex-wrap:wrap}
.archive-head .grow{min-width:190px}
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
