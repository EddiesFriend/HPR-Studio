<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,shallowRef,watch} from 'vue'
import {ArrowRight,Check,ChevronRight,Copy,Eye,FolderOpen,ImagePlus,Info,Layers3,Moon,Move,Redo2,
 RefreshCw,RotateCcw,Save,Scan,Search,Send,Sun,Undo2,X} from 'lucide-vue-next'
import {api} from '../api'
import {english,text as t} from '../locale'
import {prettyBytes,type Source} from '../model'
import {index,current as currentAsset,run,notify,fail,pick,choose,imageFilter,confirmAction,applyDrafts,pinScheme,remember,overlay,
 dashboardDirty,rescan,backupBlock,navigate} from '../studio'
import {clamp,decode} from '../dashboard'
import {incomingPlate} from '../sharing'
import {platePlacement,modelRatio} from '../plateFit'
import {templates,plateScopes,plateDefault,plateOrigin,jpFields,expandPlate,plateImageSettings,plateText,getTemplate,plateItems,plateKeys,plateFiles,wideKeys,wideModels,
 renderPlate,renderPlates,type PlateAssets,type PlateOptions,type PlateScope,type PlateSection,type PlateDesign,type SavedPlate} from '../plate'
import {plateModels} from '../plateModels'
import Choice from './Choice.vue'
import PlateProperties from './PlateProperties.vue'
import '../plate.css'

type Draft={wide:string[],targets:Partial<Record<PlateScope,PlateOptions>>,restore:PlateScope[]}
const file=computed(()=>index.value.get('p1')?.files.file)
const at=(key:string)=>index.value.get(key)?.files.file
const disk=computed(()=>['p1',...wideKeys].map(key=>at(key)?.sha256).join(':'))
const data=shallowRef<PlateAssets>()
const originals=shallowRef<Record<string,PlateAssets>>({})
const saved=shallowRef<SavedPlate|null>(null),baseDisk=ref('')
const staged=shallowRef<{stamp:string,revisions:string[]}>()
const state=ref<Draft>({targets:{},wide:[...wideKeys],restore:[]}),active=ref<PlateScope>('racer')
const o=computed(()=>state.value.targets[active.value])
const wide=computed(()=>active.value==='eu')
const currentKey=computed(()=>wide.value?state.value.wide[0]:'p1')
const ratio=computed(()=>wide.value?modelRatio(currentKey.value):2)
const projected=computed(()=>({'--uv':String(ratio.value)}))
const wideFile=shallowRef<PlateAssets>(),wideProblem=ref('')
const modifiedWide=computed(()=>wideKeys.filter(k=>at(k)?.modified&&at(k)?.baseline&&!at(k)?.error))
const current=computed(()=>wide.value?wideFile.value:data.value)
const groupList=['racer','cop','eu','other'] as const
const resetting=computed(()=>state.value.restore.includes(active.value))
const sections=computed(()=>[
 {value:'Studio',label:t('原创','Studio')},{value:'US',label:t('美国','United States')},
 {value:'CN',label:t('中国','China')},{value:'JP',label:t('日本','Japan')},
 {value:'NFS',label:t('城市致敬','NFS cities')},{value:'recent',label:t('最近使用','Recent')}
])
const section=ref<PlateSection|'recent'>('Studio'),recent=ref<string[]>([])
const list=ref<HTMLElement>(),stageCanvas=ref<HTMLCanvasElement>()
const plateArt:Record<string,HTMLImageElement>={}
const thumbnails=new Map<string,string>()
const available=computed(()=>section.value==='recent'?recent.value.map(getTemplate):templates.filter(x=>x.section===section.value))
const light=ref(false),compare=ref(false),busy=ref(false),problem=ref(''),movingArt=ref(true)
const showModels=ref(false),showGroup=ref<PlateScope|'other'>('racer'),filterModels=ref('')
const changed=computed(()=>plateScopes.filter(k=>state.value.targets[k]||state.value.restore.includes(k)))
const stamp=computed(()=>JSON.stringify(state.value)),savedStamp=ref(stamp.value)
function effectiveStamp(s:string){
 if(!s)return ''
 const d:Draft=JSON.parse(s)
 if(!d.targets.eu&&!d.restore.includes('eu'))d.wide=[]
 return JSON.stringify(d)
}
const dirty=computed(()=>!!data.value&&effectiveStamp(stamp.value)!==effectiveStamp(savedStamp.value))
const stale=computed(()=>!!data.value&&baseDisk.value!==disk.value)
const outdated=computed(()=>!!saved.value&&(saved.value.sha!==data.value?.sha||
 Object.entries(saved.value.wideSha).some(([key,hash])=>at(key)?.sha256!==hash)))
const keys=computed(()=>plateKeys(changed.value,state.value.wide))
const targetSize=computed(()=>keys.value.reduce((n,k)=>n+(at(k)?.size??0),0))
const revisions=()=>keys.value.map(k=>at(k)?.draftRev||'')
const ready=computed(()=>!!staged.value&&!stale.value&&staged.value.stamp===stamp.value&&
 revisions().every((r,i)=>r&&r===staged.value!.revisions[i]))
const canRestore=computed(()=>!stale.value&&!backupBlock.value&&
 (wide.value?state.value.wide:['p1']).every(k=>at(k)?.baseline&&!at(k)?.error)&&
 (wide.value?state.value.wide:['p1']).some(k=>at(k)?.baseline!==at(k)?.sha256))
const blocked=computed(()=>keys.value.some(k=>!at(k)?.sha256||at(k)?.error))
const canSave=computed(()=>!blocked.value&&!stale.value&&!state.value.restore.length&&changed.value.length>0)
const activePhoto=computed(()=>!!o.value?.source&&!o.value.off)
const dragPhoto=computed(()=>activePhoto.value&&(movingArt.value||!o.value?.showNumber||o.value.imageOnly))
const visible=computed(()=>o.value&&!compare.value&&!showModels.value)
const caption=computed(()=>compare.value||(!o.value&&!resetting.value)?t('游戏当前','Current in game'):
 resetting.value?t('接管前','Before changes'):t('设计预览','Design preview'))
const history=ref<string[]>([]),redo=ref<string[]>([])
const handoff=ref(false),draftIssue=ref('')
const models=computed(()=>plateModels.filter(m=>m.group===showGroup.value&&m.name.toLowerCase().includes(filterModels.value.trim().toLowerCase())))
let lastStamp=stamp.value,lastWhen=0,lastGesture=0,gesture=0,alive=true
function label(k:PlateScope){return k==='racer'?t('车手','Racer'):k==='cop'?t('警察','Cop'):t('长牌','Wide')}
function groupName(k:PlateScope|'other'){
 return k==='eu'?t('长版','Wide plates'):k==='other'?t('未关联','Unlinked'):label(k)
}
function groupInfo(k:PlateScope){
 if(k==='eu')return t('已选 '+state.value.wide.length+' / 16 份长牌资源',state.value.wide.length+' of 16 wide plates selected')
 return k==='racer'?t('65 份车型资源与 14 份交通车辆资源','65 vehicle packages and 14 traffic packages'):
 t('40 份车型资源与 2 份交通车辆资源','40 vehicle packages and 2 traffic packages')
}
function icon(id:string){
 const k=id+'-'+modelRatio(currentKey.value)
 if(!thumbnails.has(k))thumbnails.set(k,renderPlate(plateDefault(id),undefined,true,wide.value,currentKey.value).toDataURL('image/png'))
 return thumbnails.get(k)
}
function openModels(){
 showGroup.value=active.value;filterModels.value='';showModels.value=true
}
function snapshot():PlateDesign{
 const targets=JSON.parse(stamp.value).targets
 return {version:1,targets,...(targets.eu||state.value.restore.includes('eu')?{wide:[...state.value.wide]}:{})}
}
function start(value:Draft){
 state.value=value
 lastStamp=savedStamp.value=stamp.value;history.value=[];redo.value=[]
}
function keepArt(){
 const keep=new Set<string>()
 for(const doc of [...history.value,...redo.value,stamp.value]){
  const st:Draft=JSON.parse(doc)
  for(const opt of Object.values(st.targets))if(opt?.source)keep.add(opt.source)
 }
 for(const ref of Object.keys(plateArt))if(!keep.has(ref))delete plateArt[ref]
}
watch(stamp,s=>{
 if(s===lastStamp)return
 const now=performance.now()
 if(gesture!==lastGesture||now-lastWhen>580||!history.value.length)history.value=[...history.value.slice(-49),lastStamp]
 lastStamp=s;lastGesture=gesture;lastWhen=now;redo.value=[]
 compare.value=false
 if(Object.keys(plateArt).length>8){
  while(history.value.length>1&&Object.keys(plateArt).length>8){history.value.shift();keepArt()}
 }
})
watch(dirty,v=>{dashboardDirty.value=v},{flush:'sync'})
watch(section,()=>{if(list.value)list.value.scrollTop=0})
watch(active,()=>{
 compare.value=false;showModels.value=false
 if(o.value?.imageOnly)movingArt.value=true
 if(o.value)section.value=getTemplate(o.value.template).section
})
watch([currentKey,data],async([key,assets])=>{
 wideFile.value=undefined;wideProblem.value=''
 if(key==='p1'||!assets)return
 try{
  const [f]=plateFiles([key])
  const old=await run<PlateAssets>('plate',{op:'read',sha:f.sha256,key})
  if(alive&&currentKey.value===key&&assets===data.value&&old.sha===at(key)?.sha256)wideFile.value=old
 }catch(e){if(alive&&currentKey.value===key)wideProblem.value=e instanceof Error?e.message:String(e)}
})
watch([stamp,active,visible,stageCanvas],()=>{
 const dest=stageCanvas.value,option=o.value
 if(!dest||!option||!visible.value)return
 const image=option.source?plateArt[option.source]:undefined
 if(dest.width!==(wide.value?1024:512))dest.width=wide.value?1024:512
 dest.getContext('2d')!.drawImage(renderPlate(option,image,false,wide.value,currentKey.value),0,0)
},{flush:'post'})
function step(forward=false){
 if(busy.value)return
 const from=forward?redo:history,to=forward?history:redo
 const s=from.value.pop()
 if(!s)return
 to.value.push(stamp.value)
 lastStamp=s;gesture++;state.value=JSON.parse(s)
 compare.value=false;showModels.value=false
}
function setTarget(k:PlateScope,option?:PlateOptions,restore=false){
 compare.value=false;showModels.value=false
 state.value.restore=state.value.restore.filter(s=>s!==k)
 if(restore)state.value.restore.push(k)
 if(option)state.value.targets[k]=option
 else delete state.value.targets[k]
}
function select(id:string){
 const option=plateDefault(id),previous=o.value
 if(previous){
  const before=plateOrigin(previous)
  if(previous.jpType)Object.assign(before,jpFields(previous,previous.jpType))
  const overrides=['number','line2','kana','series','header','footer','showNumber'] as const
  for(const key of overrides)if(previous[key]!==before[key])Object.assign(option,{[key]:previous[key]})
  if(previous.source){
   option.source=previous.source
   for(const key of Object.keys(plateImageSettings) as (keyof typeof plateImageSettings)[])Object.assign(option,{[key]:previous[key]})
  }
 }
 setTarget(active.value,option)
 recent.value=[id,...recent.value.filter(k=>k!==id)].slice(0,10)
}
function copyToOther(){
 const k=active.value==='racer'?'cop':'racer'
 const go=()=>{setTarget(k,{...o.value!});active.value=k}
 if(state.value.targets[k]||state.value.restore.includes(k))confirmAction(t('替换另一组设计？','Replace the other design?'),
   t('当前设计将复制到另一组，可撤销。','Copy this plate to the other group. You can undo this.'),t('复制','Copy'),go)
 else go()
}
async function execute(job:()=>Promise<void>){
 if(busy.value)return
 busy.value=true
 try{await job()}catch(error){if(alive){
  if(!data.value)problem.value=error instanceof Error?error.message:String(error)
  else fail(error)
 }}finally{busy.value=false}
}
async function artwork(request:{ref:string}|{source:string}){
 const {ref,url}=await run<{ref:string,url:string}>('dashboard_art',request,{focus:true})
 try{
  plateArt[ref]=await decode(url)
  return ref
 }finally{void api('unpin',{url}).catch(()=>{})}
}
async function compose(design:PlateDesign,initial=false){
 const draft:Draft={targets:{},wide:[...design.wide??wideKeys],restore:[]}
 for(const k of plateScopes){
  const recipe=design.targets[k]
  if(!recipe)continue
  const options=expandPlate(recipe)
  if(options.source&&!plateArt[options.source])await artwork({ref:options.source})
  draft.targets[k]=options
 }
 if(!alive)return
 if(initial)start(draft)
 else state.value=draft
 active.value=draft.targets.racer?'racer':draft.targets.cop?'cop':'eu'
 section.value=getTemplate(o.value!.template).section
 recent.value=Array.from(new Set(Object.values(draft.targets).map(a=>a.template)))
 compare.value=false
}
function load(keep=false){
 return execute(async()=>{
  problem.value=''
  const f=file.value
  if(!f?.sha256||f.error)throw new Error(f?.error||t('找不到可用的共享车牌，请重新扫描。','No compatible shared plates. Rescan the game.'))
  const version=disk.value
  const assets=await run<PlateAssets>('plate',{op:'read',sha:f.sha256})
  let design:SavedPlate|null=null
  draftIssue.value=''
  try{design=await run<SavedPlate|null>('plate',{op:'load'})}
  catch{draftIssue.value=t('无法读取已存草稿。可继续生成待用版本，原草稿会保留。','Saved draft unavailable. You can still stage plates. The old draft is preserved.')}
  const hand=incomingPlate.value
  if(!alive)return
  saved.value=design
  data.value=assets;originals.value={};baseDisk.value=version
  staged.value=undefined;showModels.value=compare.value=false
  const focus=currentAsset.value
  const selected=wideKeys.includes(focus)&&at(focus)
  remember(selected||f)
  if(keep){
   state.value.restore=[];savedStamp.value=changed.value.length?'':stamp.value
   history.value=[];redo.value=[];lastStamp=stamp.value
  }else{
   start({targets:{},wide:[...wideKeys],restore:[]})
   if(hand){
    await compose(hand)
    if(incomingPlate.value===hand)incomingPlate.value=null
    handoff.value=true
   }else if(selected){
    handoff.value=!!design
    start({targets:{},wide:[focus],restore:[]})
    active.value='eu'
   }else if(design&&!outdated.value)await compose(design.design,true)
   keepArt()
  }
 })
}
function openSaved(){
 const restore=()=>execute(async()=>{
  await compose(saved.value!.design)
  handoff.value=false;savedStamp.value=outdated.value?'':stamp.value
 })
 if(dirty.value||outdated.value)confirmAction(t('打开已存设计？','Open saved design?'),
  t('新设计可以撤销。若游戏文件已有变化，请对比后再生成。','You can undo this. Compare with the current game before staging.'),t('打开','Open'),restore)
 else void restore()
}
function reload(){
 if(dirty.value||changed.value.length)confirmAction(t('保留设计并重新读取？','Keep your design and reload?'),
 t('会保留编辑参数，清除恢复标记。请重新核对车牌范围。','Keeps your edits and clears restore selections. Check affected plates again.'),t('继续','Continue'),()=>load(true))
 else void load()
}
async function saveAsDesign(){
 const d=snapshot()
 const sha=data.value!.sha
 const wideSha=d.targets.eu?Object.fromEntries(plateFiles(state.value.wide).map(f=>[f.key,f.sha256])):{}
 const answer=await run<{updated:string,revision:string}>('plate',{op:'save',sha,wideSha,revision:saved.value?.revision??null,design:d})
 saved.value={...answer,sha,wideSha,design:d}
 handoff.value=false;savedStamp.value=stamp.value
 notify(t('车牌设计已保存，可在创意分享中导出。','Saved locally. Export this design from Creative Sharing.'),'success',
  t('创意分享','Share'),()=>navigate('sharing'))
}
function save(){
 if(!canSave.value||!dirty.value||draftIssue.value)return
 const go=()=>execute(saveAsDesign)
 if(saved.value&&(handoff.value||outdated.value))confirmAction(t('替换已保存的车牌草稿？','Replace saved plate draft?'),
  t('只更新本机车牌草稿，不会写入游戏或替换分享库方案。','Only the local plate draft changes. Game files and saved packs stay intact.'),
  t('保存','Save'),go)
 else void go()
}
function restore(){
 if(!canRestore.value)return
 void execute(async()=>{
  const target=active.value
  const key=currentKey.value
  const [f]=plateFiles([key])
  const old=await run<PlateAssets>('plate',{op:'read',sha:f.sha256,key,baseline:true})
  if(key!==currentKey.value)return
  originals.value={...originals.value,[key]:old}
  setTarget(target,undefined,true)
 })
}
function dropImage(ev:DragEvent){
 if(Array.from(ev.dataTransfer?.files??[]).some(f=>/\.hprpack$/i.test(f.name)))return
 ev.stopPropagation()
 if(!busy.value&&!overlay.value)importImage(ev)
}
function importImage(ev?:DragEvent){
 const target=active.value
 void execute(async()=>{
  let path=''
  if(ev){
   const files=Array.from(ev.dataTransfer?.files||[])
   if(files.length!==1)throw new Error(t('请一次拖入一张图片。','Drop one image at a time.'))
   ;[path]=await choose({action:'drop',x:ev.clientX,y:ev.clientY},files)
  }else path=await pick(t('选择车牌背景','Choose plate artwork'),imageFilter())
  if(!path)return
  const src=await run<Source>('import',{path,kind:'picture'},{focus:true})
  try{
   const source=await artwork({source:src.id})
   if(!alive)return
   setTarget(target,{...o.value??plateDefault('studio-solid'),...plateImageSettings,source})
   movingArt.value=true
  }finally{void api('unpin',{url:src.url}).catch(()=>{})}
 })
}
const invalid=computed(()=>Object.values(state.value.targets).some(v=>
 v.showNumber&&(!v.source||v.off||!v.imageOnly)&&!v.number.trim()||![v.number,v.line2,v.header,v.footer,v.kana].every(s=>plateText.test(s))||!/^[0-9]{0,3}$/.test(v.series)))
const wideList=computed(()=>wideModels.filter(m=>m.name.toLowerCase().includes(filterModels.value.trim().toLowerCase())))
function toggleWide(key:string){
 const prior=state.value.wide
 if(prior.includes(key)&&prior.length===1)return
 if(state.value.restore.includes('eu'))setTarget('eu')
 state.value.wide=wideKeys.filter(k=>k===key?!prior.includes(k):prior.includes(k))
}
function selectAllWide(modified=false){
 if(state.value.restore.includes('eu'))setTarget('eu')
 state.value.wide=[...(modified?modifiedWide.value:wideKeys)]
}
function review(saveScheme=false){
 if(!ready.value)return
 const items=plateFiles(keys.value)
 if(saveScheme)pinScheme(items)
 else applyDrafts(items)
}
function stage(){
 if(!data.value||!changed.value.length||busy.value||stale.value||invalid.value||blocked.value)return
 const before=revisions()
 const key=stamp.value
 const go=()=>execute(async()=>{
  if(key!==stamp.value||revisions().some((r,i)=>r!==before[i])||stale.value)throw new Error(t('车牌版本已变化，请重新核对。','Plates changed. Review again.'))
  const design=snapshot()
  const items=plateItems(design,renderPlates(design,plateArt),state.value.restore)
  await run('stage',{items},{focus:true,refresh:true})
  staged.value={stamp:key,revisions:revisions()}
  notify(t('车牌已生成待用版本，尚未写入游戏。','Plates staged. No game files changed.'),'success')
 })
 if(before.some(Boolean))confirmAction(t('替换车牌待用版本？','Replace staged plates?'),
  t('将从游戏当前版本重新生成所选文件。车手与警察短牌共用同一个文件，尚未应用的旧版修改不会叠加。',
    'Starts from the game files. Any staged edits to the same files will be replaced. Both short plates share one file.'),t('替换','Replace'),go)
 else void go()
}
function keydown(e:KeyboardEvent){
 if(overlay.value||busy.value||!data.value)return
 if(e.key==='Escape'&&showModels.value){e.stopImmediatePropagation();showModels.value=false;return}
 if(showModels.value||!e.ctrlKey||e.altKey)return
 const key=e.key.toLowerCase()
 if(!['s','enter','z','y'].includes(key))return
 if((key==='z'||key==='y')&&(e.target as HTMLElement)?.matches('input:not([type=range])'))return
 e.preventDefault();e.stopImmediatePropagation()
 if(e.target instanceof HTMLInputElement)e.target.blur()
 if(key==='s'){if(!invalid.value)save()}
 else if(key==='enter')stage()
 else step(key==='y'||e.shiftKey)
}
let drag:{id:number,left:number,top:number,x:number,y:number,photo:boolean}|undefined
function down(e:PointerEvent){
 if(!o.value||compare.value||e.button!==0)return
 stageCanvas.value?.setPointerCapture(e.pointerId)
 const photo=dragPhoto.value
 drag={id:e.pointerId,left:e.clientX,top:e.clientY,x:photo?o.value.x:o.value.tx,y:photo?o.value.y:o.value.ty,photo}
}
function move(e:PointerEvent){
 if(!drag||drag.id!==e.pointerId||!o.value||!stageCanvas.value)return
 const rect=stageCanvas.value.getBoundingClientRect()
 const fit=platePlacement(o.value,currentKey.value)
 const dx=(e.clientX-drag.left)/rect.width*stageCanvas.value.width/fit.w
 const dy=(e.clientY-drag.top)/rect.height*stageCanvas.value.height/fit.h
 if(drag.photo){
  o.value.x=clamp(Math.round(drag.x+dx*100),-250,250)
  o.value.y=clamp(Math.round(drag.y+dy*100),-250,250)
 }else if(o.value.showNumber){
  o.value.tx=clamp(Math.round(drag.x+dx*512),-200,200)
  o.value.ty=clamp(Math.round(drag.y+dy*256),-110,110)
 }
}
function wheel(e:WheelEvent){
 if(!o.value||!dragPhoto.value||compare.value)return
 e.preventDefault()
 o.value.zoom=clamp(Math.round(o.value.zoom*(e.deltaY>0 ? .9 : 1.1)),10,500)
}
onMounted(()=>{window.addEventListener('keydown',keydown,true);void load()})
onBeforeUnmount(()=>{alive=false;dashboardDirty.value=false;window.removeEventListener('keydown',keydown,true)})
</script>
<template>
 <div class="plate-root grow stack" data-plate @pointerdown.capture="gesture++" @drop.prevent="dropImage">
  <div class="row plate-header gap6">
   <h2>{{t('车牌设计器','License Plate Designer')}}</h2>
   <span v-if="dirty" class="dot accent" :title="t('有未保存的修改','Unsaved edits')"/>
   <span class="grow"/>
   <template v-if="data">
    <button class="icon" :disabled="busy||!history.length" :title="t('撤销','Undo')+' · Ctrl Z'" @click="step()"><Undo2/></button>
    <button class="icon" :disabled="busy||!redo.length" :title="t('重做','Redo')+' · Ctrl Y'" @click="step(true)"><Redo2/></button>
    <span class="sep"/>
    <button class="icon" :disabled="busy" :title="t('重新读取游戏车牌','Reload plates')" @click="reload"><RefreshCw/></button>
    <button class="icon" :disabled="busy||!saved" :title="t('打开已存车牌草稿','Open saved plate draft')" @click="openSaved"><FolderOpen/></button>
    <button class="btn" data-plate-save :disabled="busy||!dirty||invalid||!canSave||!!draftIssue" :title="t('保存设计，恢复操作不会写进草稿','Save design without restore actions')+' · Ctrl S'" @click="save">
     <Save/>{{t('保存草稿','Save draft')}}
    </button>
    <button class="tool" @click="navigate('sharing')" :disabled="busy||dirty||!saved" :title="t('先保存草稿，即可在创意分享导出','Save your draft to export it from Creative Sharing')">
     <Send/><span>{{t('分享','Share')}}</span>
    </button>
   </template>
  </div>
  <div v-if="!data" class="empty">
   <h3>{{problem||t('正在读取车牌…','Reading plates…')}}</h3>
   <div v-if="problem" class="row">
    <button class="btn" :disabled="busy" @click="load()"><RefreshCw/>{{t('重试','Retry')}}</button>
    <button class="btn" :disabled="busy" @click="rescan(true)"><Scan/>{{t('重新扫描','Rescan')}}</button>
   </div>
  </div>
  <template v-else>
   <div v-if="stale" class="plate-warning row">
    <span class="grow">{{t('游戏文件已变化。保留设计并重新读取后，再次检查修改范围。','The game files changed. Reload and check the selection before staging.')}}</span>
    <button class="btn small" @click="reload" :disabled="busy">{{t('保留并重读','Reload & keep edits')}}</button>
   </div>
   <div v-else-if="draftIssue" class="plate-warning">{{draftIssue}}</div>
   <div v-else-if="outdated&&!changed.length" class="plate-warning row">
    <span class="grow">{{t('已存设计使用的是较早的游戏版本。','Your saved draft uses older game files.')}}</span>
    <button class="btn small" @click="openSaved" :disabled="busy">{{t('打开草稿','Open draft')}}</button>
   </div>
   <div class="plate-surface grow" :inert="busy">
    <aside class="plate-library stack gap8">
     <div class="plate-label spread"><b>{{t('模板库','Templates')}}</b><small class="muted">{{templates.length}}</small></div>
     <Choice :options="sections" v-model="section" data-plate-section :label="t('模板分类','Category')"/>
     <div class="stack gap6 scroll grow" ref="list">
      <button v-for="p in available" :key="p.id" class="plate-tile" :class="{on:p.id===o?.template}" :data-plate-template="p.id" @click="select(p.id)">
       <img :src="icon(p.id)" :style="wide?{aspectRatio:String(modelRatio(currentKey))}:{}" alt="" draggable="false"/>
       <small>{{english?p.en:p.zh}}</small>
      </button>
      <p v-if="!available.length" class="hint">{{t('选择过的模板会列在这里。','Templates you use will appear here.')}}</p>
     </div>
    </aside>
    <div class="plate-main stack">
     <div class="plate-controls row">
      <div class="segment">
       <button v-for="k in plateScopes" :key="k" :data-plate-target="k" :class="{active:active===k}" @click="active=k">
        {{label(k)}}<span class="dot accent" v-if="changed.includes(k)"/>
       </button>
      </div>
      <span class="grow"/>
      <button class="icon" :class="{on:compare}" :aria-pressed="compare" :disabled="!o&&!resetting||showModels" :title="t('对比游戏当前版本','Compare current game')" @click="compare=!compare"><Eye/></button>
      <button class="icon" :class="{on:light}" :title="t('切换明暗背景','Light or dark backdrop')" :disabled="showModels" @click="light=!light"><Sun v-if="!light"/><Moon v-else/></button>
     </div>
     <div v-if="showModels" class="plate-models stack grow">
      <div class="row">
       <h3 class="grow">{{t('车辆范围','Affected models')}}</h3>
       <button class="icon" :title="t('返回设计','Return to design')" @click="showModels=false"><X/></button>
      </div>
      <div class="segment wide">
       <button v-for="k in groupList" :key="k" :class="{active:k===showGroup}" @click="showGroup=k">{{groupName(k)}}</button>
      </div>
      <label class="input"><Search/><input v-model="filterModels" :placeholder="t('搜索车型','Search models')"/></label>
      <div v-if="showGroup==='eu'" class="hint">
       <span class="grow">{{t('按车辆文件选择。它们共用资源编号，同场显示可能相互影响。','Choose vehicle files. They use the same texture ID and may affect one another in a shared scene.')}}</span>
       <div class="stack gap4">
        <button class="btn small" :disabled="state.wide.length===wideKeys.length" @click="selectAllWide()">{{t('全选','All')}}</button>
        <button v-if="modifiedWide.length" class="btn small" @click="selectAllWide(true)">{{t('仅已修改','Modified')}}</button>
       </div>
      </div>
      <p v-else class="hint">{{showGroup==='other'?t('未发现受支持的车牌材质。部分车辆可能没有车牌。','No supported plate material found. Some models may have no plate.'):t('对应车型和交通车辆一起变化。位置来自模型解析，未逐车实测。','Models and traffic change together. Positions are from model data, not individual game tests.')}}</p>
      <div class="scroll grow" v-if="showGroup==='eu'">
       <label v-for="m in wideList" :key="m.key" class="row plate-model">
        <input type="checkbox" :checked="state.wide.includes(m.key)" :disabled="state.wide.length===1&&state.wide.includes(m.key)" @change="toggleWide(m.key)"/>
        <span class="grow">{{m.name}} <small v-if="!at(m.key)?.sha256||at(m.key)?.error" class="danger">{{t('不可用','Unavailable')}}</small>
         <small v-else-if="at(m.key)?.modified" class="positive">{{t('已修改','Edited')}}</small>
         <small :class="m.cop?'sky':'accent'">{{label(m.cop?'cop':'racer')}}</small></span>
        <span class="stack plate-side"><small class="muted">{{m.both?t('前后','Both'):t('后','Rear')}}</small><small class="mono muted">{{m.id}}</small></span>
       </label>
       <p v-if="!wideList.length">{{t('没有匹配车型','No matching models')}}</p>
      </div>
      <div class="scroll grow" v-else>
       <div class="row plate-model" v-for="m in models" :key="m.name+m.side+m.traffic">
        <span class="grow">{{m.name}} <small v-if="m.count>1" class="muted">× {{m.count}}</small></span>
        <small :class="m.variant==='cop'?'sky':'accent'" v-if="m.variant">{{label(m.variant)}}</small>
        <small class="accent" v-if="m.traffic">{{t('交通','Traffic')}}</small>
        <small class="muted">{{m.side==='both'?t('前后','Both'):m.side==='front'?t('前','Front'):m.side==='rear'?t('后','Rear'):t('未确认','Unknown')}}</small>
       </div>
       <p v-if="!models.length">{{t('没有匹配车型','No matching models')}}</p>
      </div>
      <button class="btn" @click="showModels=false">{{t('返回设计','Back to design')}}</button>
     </div>
     <div v-else class="plate-preview stack grow">
      <div class="plate-stage grow" :class="{light}" :style="projected">
       <div class="plate-caption spread">
        <span>{{caption}}</span>
        <span v-if="wide">{{wideModels.find(m=>m.key===currentKey)?.name}} · 1024 × 256</span>
        <span v-else>512 × 256</span>
       </div>
       <canvas v-if="visible" width="512" height="256" data-plate-preview ref="stageCanvas" :class="{wide}" @pointerdown="down" @pointermove="move" @lostpointercapture="drag=undefined" @wheel="wheel"/>
       <img v-else-if="current" :src="resetting&&!compare?originals[currentKey]?.images[active]:current.images[active]" draggable="false" :alt="caption" :class="{wide}"/>
       <span v-else-if="wideProblem" class="danger">{{wideProblem}}</span>
       <span v-else>{{t('正在读取…','Loading…')}}</span>
       <div class="plate-caption plate-modes center" v-if="visible">
        <div class="segment" v-if="activePhoto">
         <button :class="{active:dragPhoto}" @click="movingArt=true"><Move/>{{t('背景','Background')}}</button>
         <button :class="{active:!dragPhoto}" :disabled="!o?.showNumber||o?.imageOnly" @click="movingArt=false"><Move/>{{t('号码','Number')}}</button>
        </div>
        <span v-else-if="o?.showNumber" class="inline gap6"><Move/>{{t('拖动号码调整位置','Drag to position the number')}}</span>
       </div>
      </div>
      <div class="plate-impact stack gap6">
       <button class="spread" @click="openModels" data-plate-models>
        <span class="row gap6"><Info/>{{groupInfo(active)}}</span>
        <span class="row gap4 accent">{{wide?t('选择车辆','Select'):t('查看车型','View')}}<ChevronRight/></span>
       </button>
       <span class="hint">{{wide?t('长牌可选车辆文件，共享编号可能影响同场车辆。','Shared texture IDs may affect other wide plates in the same scene.'):t('短牌贴图由此组共享，无法单独指定车型。','All models in this group share one short plate.')}}</span>
      </div>
     </div>
    </div>
    <aside class="plate-options scroll">
     <PlateProperties v-if="o" :o="o" @choose="importImage()" @drag="v=>movingArt=v"/>
     <section v-else class="plate-welcome stack gap12">
      <h3>{{resetting?t('准备恢复','Ready to restore'):t('制作自己的车牌','Make your own plate')}}</h3>
      <p v-if="resetting">{{t('生成并应用后，会恢复所选车牌接管前的图案和凹凸效果。','Stage and apply to bring back the selected face and relief from backup.')}}</p>
      <p v-else>{{t('选择一个模板，或直接拖入背景图片。号码、文字和边框均可独立编辑。','Choose a template or drop an image. Edit the number, lettering and frame separately.')}}</p>
      <button v-if="!resetting" class="btn" @click="select('studio-coast')">{{t('试试海岸公路','Try Coastal Drive')}}<ArrowRight/></button>
      <button class="btn" @click="importImage()"><ImagePlus/>{{t('导入背景图片','Import artwork')}}</button>
     </section>
     <section class="stack gap8 plate-tools">
      <button v-if="o&&!wide" class="tool small" @click="copyToOther"><Copy/>{{active==='racer'?t('复制到警察组','Copy to cop group'):t('复制到车手组','Copy to racer group')}}</button>
      <button v-if="o||resetting" class="tool small" @click="setTarget(active)"><RotateCcw/>{{t('放弃这组编辑','Discard this group’s edits')}}</button>
      <button v-if="!resetting" class="tool small" :disabled="!canRestore" @click="restore"><RefreshCw/>{{t('恢复这组接管前车牌','Restore original plates')}}</button>
      <small class="muted">{{t('车牌会合成为图片，原有凸字将一并清除。实际外观受光照、镜头与车身影响。','The plate is flattened, removing old raised text. Lighting, camera and bodywork affect its appearance.')}}</small>
     </section>
    </aside>
   </div>
   <div class="row plate-actions">
    <div class="stack grow gap4">
     <span v-if="blocked" class="danger">{{t('请在车型列表中取消选择不可用的长牌。','Deselect unavailable files in the wide plate list.')}}</span>
     <span v-else-if="invalid" class="danger">{{t('请检查号码与地区文字。','Check plate text and region.')}}</span>
     <span v-else-if="!changed.length" class="muted">{{t('选择模板或拖入图片开始设计','Choose a template or drop an image to start')}}</span>
     <div v-else class="row gap6">
      <span v-for="k in changed" :key="k" class="plate-chip">{{label(k)}}{{state.restore.includes(k)?t(' · 恢复',' · Restore'):''}}</span>
     </div>
     <small v-if="keys.length" class="muted">{{t('涉及 '+keys.length+' 个文件','Touches '+keys.length+' file'+(keys.length===1?'':'s'))}} · {{prettyBytes(targetSize)}}</small>
    </div>
    <template v-if="ready">
     <button class="btn" :disabled="busy" @click="review(true)"><Layers3/>{{t('存为方案','Save preset')}}</button>
     <button class="btn primary" data-plate-apply :disabled="busy" @click="review()"><Check/>{{t('检查并应用','Review & apply')}}</button>
    </template>
    <button v-else class="btn primary" :disabled="busy||blocked||stale||invalid||!changed.length" data-plate-stage @click="stage" :title="t('生成待用版本','Stage plates')+' · Ctrl Enter'">
     {{busy?t('正在处理…','Working…'):t('生成待用版本','Stage plates')}}<ArrowRight/>
    </button>
   </div>
  </template>
 </div>
</template>
