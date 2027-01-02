<script setup lang="ts">
import {locale,tr,language,text} from './locale'
import {computed,ref,watchEffect,onMounted,onUnmounted} from 'vue'
import {Film,Download,Search,PanelLeft,Plus,Minus,Square,Copy,X,RefreshCw,ArrowRight,LoaderCircle,FolderOpen,
 ShieldCheck,ShieldAlert,Gamepad2,CheckCircle2,CircleAlert,Info,Inbox,Activity,Check,TriangleAlert,FileImage} from 'lucide-vue-next'
import {allPages,collection,labels,pages} from './navigation'
import {assets,db,session,nowPage,prefs,searchVisible,tasksVisible,jobFocus,editor,review,preview,activeJobs,schemeItems,annotated,
 navigate,host,setLanguage,changingLanguage,maximized,initHost,sync,notice,ask,connect,preferences,rescan,cancelJob,bootError,confirmAction,fail,
 drafts,overlay,dropped,item,variant} from './studio'
import {title} from './model'
import Mark from './components/Mark.vue'
import Modal from './components/Modal.vue'
import QuickFind from './components/QuickFind.vue'
import Home from './components/Home.vue'
import Gallery from './components/Gallery.vue'
import Inspector from './components/Inspector.vue'
import Annotate from './components/Annotate.vue'
import Viewer from './components/Viewer.vue'
import Editor from './components/Editor.vue'
import Review from './components/Review.vue'
import Pending from './components/Pending.vue'
import PlateDesigner from './components/PlateDesigner.vue'
import Sharing from './components/Sharing.vue'
import {droppedPack} from './sharing'
import {choose} from './studio'
import DashboardDesigner from './components/DashboardDesigner.vue'
import Startup from './components/Startup.vue'
import MapView from './components/MapView.vue'
import Research from './components/Research.vue'
import Settings from './components/Settings.vue'
import History from './components/History.vue'
import Backups from './components/Backups.vue'
import BackupPrompt from './components/BackupPrompt.vue'
import {backupBlock,backupPrompt,demandBackup} from './studio'
import Schemes from './components/Schemes.vue'
import SchemeForm from './components/SchemeForm.vue'
import ExportDialog from './components/Export.vue'
import ImportGroup from './components/ImportGroup.vue'
import {dashboardDirty,focusTick,showInspector,exportItems,importGroup,radWelcome,radSetup,radProblem,radProgress,configuring,dismissRad} from './studio'
const drag=ref(0)
const active=computed(()=>activeJobs.value.find(j=>j.id===jobFocus.value)||activeJobs.value[0])
const incomplete=computed(()=>!db.value?.details.backup||!!backupBlock.value||!!db.value?.details.problems.length)
const waiting=computed(()=>drafts.value.length)
const statusNames={get waiting(){return tr('排队中')},get working(){return tr('进行中')},get failed(){return tr('失败')},get cancelled(){return tr('已取消')},get conflict(){return tr('冲突')},get done(){return tr('完成')}}
const gallery=computed(()=>collection.includes(nowPage.value))
const working=computed(()=>activeJobs.value.some(j=>['apply','recover','backup','queue_apply','stage','import','gather','rad','scheme','map_import','verify','sheet'].includes(j.action)))
const navigationActive=computed(()=>nowPage.value==='extra'?'research':nowPage.value)
function closeWindow(){
 if(working.value||editor.value||dashboardDirty.value||db.value?.queue.some(j=>j.state==='waiting')){
  confirmAction(tr('退出 HPR Studio？'),[editor.value||dashboardDirty.value?tr('未保存的构图会丢失。'):'',working.value?tr('转换会停止，已开始的游戏写入会先完成。'):'',
   db.value?.queue.some(j=>j.state==='waiting')?tr('待应用队列会在下次打开工作室时继续。'):''].join(''),tr('退出'),()=>host('close'))
 }else host('close')
}
function taskLabel(progress:number){return Math.min(100,Math.floor(progress*100))+'%'}
function keys(e:KeyboardEvent){
 if(e.defaultPrevented||e.isComposing||document.fullscreenElement)return
 if(e.key==='Escape'&&tasksVisible.value){tasksVisible.value=false;return}
 if(overlay.value||!db.value)return
 if((e.key==='k'||e.key==='K')&&e.ctrlKey){e.preventDefault();searchVisible.value=true;return}
 if(e.target instanceof Element&&e.target.closest('input,textarea,select,[contenteditable]'))return
 if(e.altKey&&e.key.length===1){
  const target=allPages.find(p=>p.hotkey===e.key)
  if(target){e.preventDefault();navigate(target.id)}
 }
 if(!editor.value&&e.key==='F5'){e.preventDefault();rescan()}
}
async function drop(e:DragEvent){
 drag.value=0
 const files=Array.from(e.dataTransfer?.files||[])
 if(!overlay.value&&db.value&&!editor.value&&files.length===1&&/\.hprpack$/i.test(files[0].name)){
  try{
   const [path]=await choose({action:'drop',x:e.clientX,y:e.clientY},files)
   if(path){droppedPack.value=path;navigate('sharing')}
  }catch(error){fail(error)}
  return
 }
 if(!overlay.value&&!editor.value&&db.value&&gallery.value)
   await dropped(e).catch(fail)
}
function dragEnter(e:DragEvent){
 if(e.dataTransfer?.types.includes('Files')&&db.value&&gallery.value&&item.value?.kind!=='extra'&&!overlay.value&&!editor.value)drag.value++
}
watchEffect(()=>{
 document.documentElement.dataset.motion=prefs.motion?'on':'off'
 document.documentElement.dataset.theme=prefs.theme
 document.documentElement.dataset.compact=String(prefs.compact)
})
onMounted(()=>{initHost();sync();window.addEventListener('keydown',keys)})
onUnmounted(()=>window.removeEventListener('keydown',keys))
</script>
<template>
 <div class="shell" @dragover.prevent @dragenter.prevent="dragEnter" @dragleave="drag=Math.max(0,drag-1)" @drop.prevent="drop">
  <header class="titlebar">
   <button class="identity" :title="tr('HPR Studio · 素材总览')" @click="db&&navigate('home')"><Mark/><span>HPR <b>Studio</b></span></button>
   <button v-if="db" class="icon collapse" :title="prefs.compact?tr('展开导航'):tr('收起导航')" @click="preferences({compact:!prefs.compact})"><PanelLeft/></button>
   <button class="quick-bar" v-if="db" @click="searchVisible=true" :title="tr('搜索全部素材和功能')"><Search/>{{tr("搜索素材、赛事或功能")}}<span class="grow"/><kbd>Ctrl K</kbd></button>
   <div class="grow"/>
   <template v-if="db">
    <button class="icon pending-shortcut" :class="{on:waiting>0}" :title="tr('待应用与退出队列')" @click="navigate('pending')"><Inbox/><span v-if="waiting">{{waiting}}</span></button>
    <span class="sep"/>
   </template>
   <div class="win-buttons">
    <button :title="tr('最小化')" @click="host('minimize')"><Minus/></button>
    <button :title="maximized?tr('还原'):tr('最大化')" @click="host('maximize')"><Copy v-if="maximized" style="transform:rotate(90deg)"/><Square v-else/></button>
    <button class="exit" :title="tr('关闭')" @click="closeWindow"><X/></button>
   </div>
  </header>
  <template v-if="db">
   <div class="desk grow" v-if="!editor">
    <nav class="side scroll">
     <section v-for="(group,i) in pages" :key="i" class="navgroup">
      <span v-if="labels[i]" class="navlabel">{{labels[i]}}</span>
      <button v-for="p of group" :key="p.id" :data-page="p.id" :class="{chosen:navigationActive===p.id}" :title="p.label+(p.hotkey?'   Alt + '+p.hotkey:'')"
       :aria-current="navigationActive===p.id?'page':undefined" @click="navigate(p.id)">
       <component :is="p.icon"/><span class="ellipsis">{{p.label}}</span>
       <span class="navnum" v-if="p.id==='pending'&&waiting">{{waiting}}</span>
       <i class="dot accent" v-if="p.id==='backup'&&incomplete"/>
      </button>
     </section>
    </nav>
    <main class="surface grow">
     <button v-if="incomplete&&!['backup','settings'].includes(nowPage)" class="warnbar" @click="navigate('backup')">
      <ShieldAlert/>{{db.details.interrupted.length?tr('发现中断的写入，请先恢复'):db.details.backup||backupBlock?tr('备份或游戏版本需要检查'):text('可先浏览和编辑素材，首次应用时设置备份','Browse and edit now. Set up backup the first time you apply.')}}<ArrowRight/>
     </button>
     <div class="grow region">
      <Home v-if="nowPage==='home'"/>
      <template v-else-if="gallery">
       <Gallery :key="nowPage"/>
       <Inspector v-if="item&&showInspector" :key="item.key" :asset="item"/>
      </template>
      <Pending v-else-if="nowPage==='pending'"/>
      <PlateDesigner v-else-if="nowPage==='plate'" :key="focusTick"/>
      <Sharing v-else-if="nowPage==='sharing'"/>
      <DashboardDesigner v-else-if="nowPage==='dashboard'" :key="focusTick"/>
      <Startup v-else-if="nowPage==='startup'"/>
      <MapView v-else-if="nowPage==='map'"/>
      <Research v-else-if="nowPage==='research'"/>
      <Schemes v-else-if="nowPage==='schemes'"/>
      <History v-else-if="nowPage==='history'"/>
      <Backups v-else-if="nowPage==='backup'"/>
      <Settings v-else-if="nowPage==='settings'" :key="locale"/>
     </div>
    </main>
   </div>
   <Editor v-else :key="editor.source.id"/>
  </template>
  <div v-else class="grow center">
   <div class="intro stack gap16">
    <Mark/>
    <template v-if="bootError&&!active">
     <h1>{{tr("连接本地游戏")}}</h1>
     <div class="segment">
      <button v-for="key in (['auto','zh','en'] as const)" :key="key" :disabled="changingLanguage" :class="{active:language===key}" @click="setLanguage(key)">
       {{key==='auto'?(locale==='en'?'Use Windows':'跟随系统'):key==='zh'?'中文':'English'}}
      </button>
     </div>
     <p class="wrap">{{bootError}}</p>
     <button v-for="dir of session.options" :key="dir" class="btn" :title="dir" @click="connect(dir)"><span class="ellipsis">{{dir}}</span><ArrowRight/></button>
     <button class="btn primary large" @click="connect()"><FolderOpen/>{{tr("选择游戏安装目录")}}</button>
     <p class="small">{{tr("选择包含 NFS11Remastered.exe 的文件夹。首次打开仅读取索引。")}}</p>
    </template>
    <template v-else>
     <h2>{{tr("正在打开素材库")}}</h2>
     <div class="progress"><i :style="{width:taskLabel(active?.progress||.02)}"/></div>
     <small class="muted">{{active?.detail||tr('连接本地工作室')}}</small>
    </template>
   </div>
  </div>
  <footer v-if="db" class="statusbar">
   <div class="row gap6" :class="{positive:session.gameOn}"><Gamepad2/><span>{{session.gameOn?tr('游戏运行中'):tr('游戏未运行')}}</span></div>
   <span class="sep"/>
   <button class="row gap6" :class="{accent:incomplete}" @click="navigate('backup')">
    <ShieldCheck v-if="!incomplete"/><ShieldAlert v-else/>{{incomplete?tr('检查备份'):demandBackup?text('按需备份','On-demand backup'):text('完整备份','Full backup')}}
   </button>
   <span class="grow"/>
   <button class="active-task ellipsis" v-if="active" @click="tasksVisible=true"><LoaderCircle class="spinner accent"/><span class="ellipsis">{{active.title}} · {{active.detail}}</span><b class="mono">{{taskLabel(active.progress)}}</b></button>
   <button v-else :title="tr('查看本次会话任务')" @click="tasksVisible=true"><Activity/>{{tr("任务")}}</button>
   <span class="sep"/>
   <button @click="rescan()" :disabled="activeJobs.some(j=>j.action==='scan')" :title="tr('重新扫描 · F5  /  ')+db.details.scan.completed+tr(' · 另有 ')+assets.filter(a=>a.kind==='extra').length+tr(' 份分类索引')">
    <RefreshCw/>{{assets.filter(a=>a.kind!=='extra').length.toLocaleString()}} {{tr("项素材")}}
   </button>
  </footer>
  <div v-if="drag>0&&item" class="drag-mask center"><div class="stack center"><FileImage/><h2>{{tr("松开以导入到「")}}{{title(item,variant)}}{{tr("」")}}</h2><p>{{tr("单个文件可构图，多份素材可按编号配对")}}</p></div></div>
  <Viewer v-if="preview"/>
  <QuickFind v-if="searchVisible"/>
  <Annotate v-if="annotated" :key="annotated"/>
  <SchemeForm v-if="schemeItems"/>
  <BackupPrompt v-if="backupPrompt"/>
  <Review v-if="review"/>
  <ExportDialog v-if="exportItems"/>
  <ImportGroup v-if="importGroup"/>
  <Modal v-if="tasksVisible" :title="tr('本次会话任务')" :width="540" @close="tasksVisible=false">
   <div class="stack">
    <article v-for="j of session.jobs" :key="j.id" class="task stack gap6">
     <div class="row"><b class="ellipsis">{{j.title}}</b><span class="grow"/><small :class="j.error?'danger':j.finished?'muted':'accent'">{{j.finished?statusNames[j.status]:statusNames[j.status]+' · '+taskLabel(j.progress)}}</small>
      <button v-if="j.canCancel" class="icon small" :title="tr('取消')" @click="cancelJob(j.id)"><X/></button>
     </div>
     <div class="progress" v-if="!j.finished"><i :style="{width:taskLabel(j.progress)}"/></div>
     <p class="small wrap" :class="{danger:j.error}">{{j.error||j.detail}}</p>
    </article>
    <div v-if="!session.jobs.length" class="empty">{{tr("暂无任务")}}</div>
   </div>
  </Modal>
  <Modal v-if="radWelcome" :title="text('启用视频转换功能','Enable video conversion')" :locked="configuring" :width="550" @close="dismissRad()">
    <template #icon><Film/></template>
    <div class="stack gap12 rad-intro" data-rad-intro>
     <p>{{text('HPR Studio 需要使用 RAD Video Tools 处理 Bink 视频。','HPR Studio needs RAD Video Tools to process Bink videos.')}}</p>
     <p>{{text('此组件由 RAD Game Tools 提供，将从官方网站获取，仅用于本地视频处理。','The tools come from the official RAD Game Tools website. Your videos are processed locally.')}}</p>
     <small class="muted">{{text('仅限非商业用途。也可以稍后在设置中配置。','For non-commercial use only. You can also set this up later in Settings.')}}</small>
     <div v-if="radProgress" class="stack gap6" role="status">
      <div class="spread"><span>{{radProgress.detail||radProgress.title}}</span><span>{{taskLabel(radProgress.progress)}}</span></div>
      <div class="progress"><i :style="{width:taskLabel(radProgress.progress)}"/></div>
     </div>
     <p v-if="radProblem" role="alert" class="danger wrap">{{radProblem}}</p>
    </div>
    <template #actions>
     <button class="btn primary" data-rad-get :disabled="configuring" @click="radSetup(true)"><LoaderCircle v-if="radProgress" class="spin"/><Download v-else/>{{text('获取并配置','Download and set up')}}</button>
     <button class="btn" data-rad-choose :disabled="configuring" @click="radSetup(false)"><FolderOpen/>{{text('选择已有工具','Use existing tools')}}</button>
     <button class="tool" data-rad-later :disabled="configuring" @click="dismissRad()">{{text('暂不启用','Not now')}}</button>
    </template>
  </Modal>
  <Modal v-if="ask" :title="ask.title" :width="450" @close="ask=undefined">
    <template #icon><TriangleAlert/></template>
    <p style="white-space:pre-line">{{ask.body}}</p>
    <template #actions><button class="btn" @click="ask=undefined">{{tr("取消")}}</button><button class="btn primary" @click="ask.run">{{ask.confirm}}</button></template>
  </Modal>
  <Transition name="toast">
   <div v-if="notice&&(notice.level==='error'||!(overlay||tasksVisible||editor))" class="toast row" role="status" :class="notice.level">
    <CheckCircle2 v-if="notice.level==='success'" class="positive"/><CircleAlert v-else-if="notice.level==='error'" class="danger"/><Info v-else class="accent"/>
    <span class="wrap scroll">{{notice.message}}</span>
    <button class="link" v-if="notice.click" @click="notice?.click?.();notice=undefined">{{notice.action}}</button>
    <button class="icon small" :aria-label="tr('关闭通知')" @click="notice=undefined"><X/></button>
   </div>
  </Transition>
 </div>
</template>
<style>
.rad-intro{line-height:1.65}
.modal:has(.rad-intro) .modal-footer{justify-content:flex-start;flex-wrap:wrap}
.modal-footer [data-rad-later]{margin-left:auto}
.shell{height:100%;display:flex;flex-direction:column}
.titlebar{height:var(--bar);flex:none;background:var(--nav);border-bottom:var(--line);display:flex;align-items:center;app-region:drag}
.titlebar button,.win-buttons,:fullscreen,:fullscreen *{app-region:no-drag}
.identity{display:flex;align-items:center;gap:9px;font-size:17px;font-weight:780;color:var(--ink);letter-spacing:-.04em;margin:0 22px}
.identity span{transform:skew(-8deg)}.identity b{font-weight:440}
.identity .hpr-mark{width:32px;height:23px;color:var(--brand)}
.titlebar>.collapse{margin-left:-7px}
.quick-bar:lang(en){min-width:clamp(270px,35vw,316px)}
.quick-bar{white-space:nowrap;position:absolute;left:50%;transform:translateX(-50%);background:#ffffff07;border:1px solid #ffffff12;height:30px;border-radius:6px;font-size:.91rem;width:clamp(252px,27vw,470px);padding:0 8px 0 12px;gap:9px;color:var(--muted)}
.quick-bar:hover{border-color:#ffffff30;background:var(--hover)}
.quick-bar svg.lucide{width:15px}.quick-bar kbd{background:#0001;border-color:#ffffff13}
.win-buttons{height:100%;display:flex;align-items:stretch}
.win-buttons button{width:46px}
.win-buttons button svg.lucide{width:13px;height:13px;stroke-width:1.55}
.win-buttons button.exit svg{width:17px;height:17px}
.win-buttons button:hover{background:var(--hover2)}
.win-buttons button.exit:hover{color:white;background:#c93832}
.titlebar .sep{margin:0 6px 0 11px}
.pending-shortcut{width:auto;min-width:30px;padding-inline:8px}
.pending-shortcut span{font:13px var(--race)}
.desk,.region{display:flex;min-height:0}
.surface{display:flex;flex-direction:column}
.warnbar{padding:8px 15px;gap:9px;color:var(--accent);border-bottom:1px solid #ff9c4022;background:var(--glow);font-size:.9rem}
.side{width:var(--side);flex:none;background:var(--nav);display:flex;flex-direction:column;border-right:var(--line);padding:14px 11px 11px;scrollbar-width:none}
.navgroup{display:flex;flex-direction:column;gap:3px;padding:6px 0 15px;position:relative}
.navgroup:last-child{margin-top:auto;padding:11px 0 0;border-top:var(--line)}
.navlabel{font-weight:510;font-size:.85rem;line-height:22px;color:var(--quiet);padding:1px 11px 6px}
.navgroup button{width:100%;padding-inline:11px;justify-content:flex-start;gap:11px;height:36px;border-radius:6px;color:var(--body);font-size:.975rem;position:relative}
.navgroup button svg{color:var(--muted);width:18px;height:18px}
.navgroup button:hover{background:var(--hover)}
.navgroup .chosen,.navgroup .chosen:hover{color:var(--ink);background:#ffffff10;font-weight:570}
.navgroup .chosen svg{color:var(--accent)}
.navnum{color:var(--accent);font:13px var(--race);margin-left:auto}
.navgroup .dot{margin-left:auto}
.intro{width:min(465px,84vw)}.intro .hpr-mark{width:62px;color:var(--brand);margin-bottom:8px}
.drag-mask{position:fixed;inset:calc(var(--bar) + 5px) 8px var(--foot);border:1px dashed var(--brand);background:#131416ee;z-index:35;pointer-events:none;border-radius:12px}
.drag-mask .stack{text-align:center;align-items:center}.drag-mask svg.lucide{width:44px;height:44px;color:var(--brand)}
.statusbar{height:var(--foot);background:var(--nav);border-top:var(--line);display:flex;align-items:center;flex:none;font-size:.84rem;gap:12px;color:var(--muted);padding:0 17px;font-variant-numeric:tabular-nums}
.statusbar button{font-size:inherit;color:inherit}
.statusbar button.accent{color:var(--accent)}
.statusbar svg.lucide{height:14px;width:14px}
.statusbar .sep{margin:0;height:12px}
.statusbar .active-task{flex-shrink:1}
.task{padding:7px 0 12px;border-bottom:var(--line)}
.task:last-of-type{border-bottom:0}
.toast{position:fixed;bottom:calc(var(--foot) + 20px);left:50%;transform:translateX(-50%);z-index:70;background:#292b30;color:var(--ink);box-shadow:0 6px 32px #0006;padding:9px 10px 9px 15px;border:var(--rimline);border-radius:9px;font-size:.93rem;width:max-content;max-width:min(660px,87vw);user-select:text}
.toast .scroll{max-height:28vh}
.toast-enter-active,.toast-leave-active{transition:opacity var(--time),bottom var(--time)}
.toast-enter-from,.toast-leave-to{opacity:0;bottom:calc(var(--foot) + 10px)}
:root[data-compact=true]{--side:58px}
:is([data-compact=true] .side){padding:10px 7px}
[data-compact=true] .navgroup button{justify-content:center;padding:0}
[data-compact=true] .navgroup span{display:none}
[data-compact=true] .navgroup .dot{position:absolute;right:4px;top:4px}
@media(max-height:740px){
 .navgroup button{height:33px}.navlabel{font-size:11px;line-height:17px;padding-bottom:3px}
 .navgroup{gap:2px;padding:3px 0 9px}
}
@media(max-width:1150px),(max-height:615px){
 .side{padding:10px 6px}.navgroup span,.titlebar .collapse{display:none}
 .navgroup button{justify-content:center;padding:0}
 .navgroup .dot{position:absolute;right:4px;top:4px}
 .navgroup:not(:last-child){border-bottom:var(--line);padding:6px 0}
 .navgroup:first-child{padding-top:0}.navgroup:last-child{border:0}
}
@media(max-height:615px){
 .side,[data-compact=true] .side{padding:3px 6px}
 .navgroup{gap:0}.navgroup:not(:last-child),.navgroup:last-child{padding:3px 0}
 .navgroup button{height:clamp(25px,calc((100vh - 100px)/13),34px)}
 .navgroup button svg{width:16px;height:16px}
 .quick-bar{height:27px}.identity{margin-inline:14px}
}
</style>
