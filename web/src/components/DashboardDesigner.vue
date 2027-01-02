<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,provide,ref,shallowRef,watch} from 'vue'
import {Undo2,Redo2,RotateCcw,Save,FolderOpen,Eye,EyeOff,Layers3,Check,
 ArrowRight,Image,Hash,Gauge,Sun,PanelTop,BatteryMedium,Wrench,Clock3,Scan,RefreshCw,
 Circle,CircleDot,Flame,Paintbrush,Activity,Zap} from 'lucide-vue-next'
import {Map as MapIcon,PanelTopOpen,Timer,ScanLine,Crosshair,CaseSensitive} from 'lucide-vue-next'
import {isText,regionOf,regions,weaponArt,weaponPreview,isWeaponArt,iconsEnabled,hasPixels,type Region} from '../hudScene'
import {incomingHud} from '../sharing'
import {api} from '../api'
import {english,text as t} from '../locale'
import {spec,type Source,type FileItem} from '../model'
import {index,assets,current as entry,run,notify,fail,pick,choose,imageFilter,reveal,confirmAction,applyDrafts,
 pinScheme,checkChanges,remember,overlay,dashboardDirty,rescan,demandBackup,backupBlock} from '../studio'
import {copScene,clamp,decode,decodeMap,freshLayers,hasEffect,removeImage,resetLayer,serialize,snapshot,
 resolvedStyles,isReadout,withStyles,type HudStyles,type DashboardAssets,type Images,type Layers,type SavedDesign,type Surface} from '../dashboard'
import {backdrop,type Backdrop} from '../dashboardArt'
import {decodeFonts,emptyBook,fontKey,conflictingFaces} from '../dashboardFonts'
import {asStage,paintPart,palette,themes,type Theme} from '../dashboardPaint'
import ReadoutControls from './ReadoutControls.vue'
import DashboardProperties from './DashboardProperties.vue'
import DashboardStage from './DashboardStage.vue'

// Scope is fixed for this editor session. Navigating to another dashboard
// re-mounts the page after Studio has checked for unsaved edits.
const requested=incomingHud.value
const specific=index.value.get(entry.value)?.kind==='dashboard'&&!(requested?.key==='h1')
const origin=specific?entry.value:'h1'
const previewCop=ref(copScene(origin))
const file=computed(()=>index.value.get(origin)?.files.file)
const mayRestore=computed(()=>!!file.value?.baseline&&!stale.value&&!backupBlock.value)
const members=computed(()=>assets.value.filter(a=>a.kind==='dashboard').flatMap(a=>a.files.file?[a.files.file]:[]))
const disk=computed(()=>members.value.map(f=>[f.key,f.sha256,f.baseline].join(':')).join(','))
const baseDisk=ref(''),data=shallowRef<DashboardAssets>(),saved=shallowRef<SavedDesign|null>(null)
const current=shallowRef<Images>({}),baseline=shallowRef<Images>({}),masks=shallowRef<Images>({})
const pictures:Images={},sources:Record<string,string>={},thumbs:Record<string,string>={}
const baselineStyles=shallowRef<HudStyles>({})
const fonts=shallowRef(emptyBook())
provide(fontKey,fonts)
const styleSet=computed(()=>resolvedStyles(data.value?.styles??{},baselineStyles.value,effective.value))
const fontConflict=computed(()=>conflictingFaces(styleSet.value))
const scene=shallowRef<Surface>()
const selected=ref('face'),busy=ref(false),problem=ref(''),stale=computed(()=>!!data.value&&disk.value!==baseDisk.value)
const layers=ref<Layers>({}),layer=computed(()=>layers.value[selected.value])
const canBlend=computed(()=>{
 const {face,numbers}=layers.value
 return !!face?.source&&!face.off&&!face.hidden&&!!numbers&&!numbers.hidden&&(!numbers.source||numbers.off)
})
const effective=computed(()=>{
 const {numbers}=layers.value
 const result={...layers.value}
 if(numbers?.blend&&!canBlend.value)result.numbers={...numbers,blend:false}
 // Text mode retains imported images in drafts, excluding them from staging.
 const labels=result.hudWeaponText
 const mode=labels?.hud?.icons??(labels?.restore?baselineStyles.value:data.value?.styles)?.hudWeaponText?.icons
 if(!iconsEnabled(mode))for(const key of weaponArt)if(result[key])result[key]=resetLayer()
 return result
})
const changed=computed(()=>Object.keys(effective.value).filter(id=>!!effective.value[id].hud||hasEffect(effective.value[id])||effective.value[id].restore))
const ids=computed(()=>[...data.value?.supported??[],...data.value?.supportedStyles.filter(id=>isReadout(id)||isText(id))??[]])
const label=(id:string)=>{
 if(isReadout(id))return id==='speed'?t('车速','Speed'):id==='gear'?t('挡位','Gear'):t('里程','Mileage')
 const text=data.value?.textKinds?.[id]
 if(text)return t(text[1],text[2])
 const d=data.value!.metadata[id];return t(d.zh,d.en)}
const icons:Record<string,unknown>={speed:Gauge,gear:Hash,odo:Activity,face:Image,outer:Circle,inner:CircleDot,numbers:Hash,panels:PanelTop,needle:Gauge,
 ticks:Sun,healthBase:Activity,bottle:Zap,boost:BatteryMedium,redline:Flame,wrench:Wrench,health:Activity}
const sections=computed(()=>({
 dial:t('仪表盘','Gauges'),weapon:t('武器栏','Equipment'),map:t('小地图','Minimap'),
 left:t('赏金','Bounty'),right:t('赛事信息','Race info'),mirror:t('后视镜','Mirror')
}))
const sectionIcons={dial:Gauge,weapon:Crosshair,map:MapIcon,left:ScanLine,right:Timer,mirror:PanelTopOpen}
const activePart=computed(()=>regionOf(selected.value))
const sectionIds=(area:Region)=>ids.value.filter(id=>regionOf(id)===area&&!isWeaponArt(id))
function switchTab(area:Region){
 const key=({weapon:'hudWeapon',map:previewCop.value?'hudCopArrow':'hudArrow',left:'hudBountyText',right:'hudTime',mirror:'hudMirror',dial:'face'})[area]
 selected.value=layers.value[key]?key:sectionIds(area)[0]||selected.value
}
const groups=computed(()=>activePart.value!=='dial'?[{title:sections.value[activePart.value],ids:sectionIds(activePart.value)}]:[
 {title:t('表盘','Dial'),ids:['face','outer','inner','ticks','numbers','panels','needle','redline']},
 {title:t('动态读数','Live readouts'),ids:['speed','gear','odo']},
 {title:t('状态','Indicators'),ids:['bottle','boost','wrench','health','healthBase']}
].map(g=>({...g,ids:g.ids.filter(id=>ids.value.includes(id))})))
const cache=new Map<string,{key:string,im:HTMLCanvasElement}>()
const parts=computed(()=>{
 // A shared layout may carry just the condition indicators. The other
 // parts are context only and must never enter the outgoing edit payload.
 const out:Images={...current.value}
 for(const [id,l] of Object.entries(effective.value)){
   if(isReadout(id)||isText(id))continue
   const blend=id==='numbers'&&l.blend
   const key=JSON.stringify(blend?[l,effective.value.face]:l)
   const c=cache.get(id)
   if(c?.key===key){out[id]=c.im;continue}
   const original=l.restore?baseline.value[id]:current.value[id]
   const face=effective.value.face
   const under=blend?paintPart('face',current.value.face,face,pictures[face.source!]):undefined
   const im=paintPart(id,original,l,l.source?pictures[l.source]:undefined,masks.value[id],under)
   cache.set(id,{key,im})
   out[id]=im
 }
 return out
})
const iconColor=computed(()=>styleSet.value.hudWeaponText?.icons)
const cells=computed(()=>weaponArt.filter(k=>layers.value[k]).map(k=>({
 id:k,label:label(k),custom:hasPixels(parts.value[k]),
 src:weaponPreview(parts.value,k,iconColor.value||'stock').toDataURL()
})))
const currentIcon=computed(()=>isWeaponArt(selected.value)?cells.value.find(c=>c.id===selected.value):undefined)
watch(iconColor,v=>{if(!iconsEnabled(v)&&isWeaponArt(selected.value))selected.value='hudWeaponText'})
function markIcon(){
 const l=layers.value.hudWeaponText
 if(!l)return
 const color=iconColor.value
 l.hud={...l.hud,icons:iconsEnabled(color)?color:'#B2FDFF'}
 l.restore=false
}
function useBuiltIn(){
 const id=selected.value
 if(!isWeaponArt(id))return
 markIcon()
 layers.value[id]={...resetLayer(),hidden:true}
}
const stamp=computed(()=>JSON.stringify(layers.value)),savedStamp=ref('{}')
const dirty=computed(()=>!!data.value&&stamp.value!==savedStamp.value)
watch(dirty,value=>{dashboardDirty.value=value},{flush:'sync'})
const outdated=computed(()=>!!saved.value&&data.value?.group!==saved.value.group)
const past=shallowRef<Layers[]>([]),future=shallowRef<Layers[]>([])
let previous:Layers={},gesture=0,previousGesture=-1,last=0,serial=0,alive=true
function setState(newLayers:Layers,clean=false){
 previous=snapshot(newLayers);layers.value=newLayers
 previousGesture=-1
 if(clean){savedStamp.value=stamp.value;past.value=[];future.value=[]}
}
function trimSources(){
 const keep=new Set<number>()
 for(const state of [layers.value,...past.value,...future.value]){
   for(const l of Object.values(state))if(l.source)keep.add(l.source)
 }
 for(const k of Object.keys(sources))if(!keep.has(+k)){delete sources[k];delete pictures[k];delete thumbs[k]}
}
watch(stamp,s=>{
 if(s===JSON.stringify(previous))return
 const now=performance.now()
 if(gesture!==previousGesture||now-last>500)past.value=[...past.value.slice(-59),previous]
 previousGesture=gesture;last=now;future.value=[]
 previous=snapshot(layers.value)
 trimSources()
})
function step(redo=false){
 if(busy.value)return
 const from=redo?future:past,to=redo?past:future
 if(!from.value.length)return
 to.value=[...to.value,snapshot(layers.value)]
 setState(from.value[from.value.length-1])
 from.value=from.value.slice(0,-1)
}
function theme(a:Theme){
 palette(layers.value,a.colors)
 const [rim,accent,light]=a.colors
 for(const [key,l] of Object.entries(layers.value)){
   if(!key.startsWith('hud')||l.restore)continue
   if(isText(key)){
     const color=key==='hudRoadName'||key==='hudWeaponText'?accent:key==='hudBountyText'?rim:light
     l.hud={...l.hud,color,...(key==='hudWeaponText'&&iconsEnabled(iconColor.value)?{icons:accent}:{})}
   }else if(!l.source&&['hudWeaponTrim','hudMirror','hudChase','hudRoute','hudTimer','hudCount'].includes(key)){
     l.tint=key==='hudTimer'||key==='hudCount'?accent:rim
   }
 }
 if(activePart.value==='dial'&&layers.value.outer)selected.value='outer'
}
function move(dx:number,dy:number){
 const l=layer.value
 l.x=clamp(l.x+dx,-250,250);l.y=clamp(l.y+dy,-250,250)
}
function zoomArtwork(factor:number){layer.value.zoom=clamp(Math.round(layer.value.zoom*factor),10,500)}
async function execute(fn:()=>Promise<void>,loading=false){
 if(busy.value)return
 busy.value=true
 try{await fn()}
 catch(e){if(alive){if(loading&&!data.value)problem.value=e instanceof Error?e.message:String(e);else fail(e)}}
 finally{busy.value=false}
}
async function readBaseline(){
 const f=file.value!
 if(backupBlock.value)throw new Error(backupBlock.value)
 if(!f?.baseline)throw new Error(t('此场景没有备份，无法恢复组件。','No backup is available for this scene.'))
 const a=await run<DashboardAssets>('dashboard',{...spec(f,'baseline'),sha:f.baseline})
 baselineStyles.value=a.styles
 return decodeMap({...a.components,...a.pictograms})
}
async function getBaseline(){
 if(!baseline.value.face)baseline.value=await readBaseline()
}
function restore(){
 const id=selected.value
 if(!mayRestore.value)return
 if(members.value.filter(f=>f.baseline).every(f=>f.baseline===f.sha256)){
   layers.value[id]=resetLayer()
   notify(t('已保护的场景与备份一致。已清除此组件的设计改动。','Backed-up scenes already match their copies. Cleared edits to this part.'))
   return
 }
 void execute(async()=>{await getBaseline();layers.value[id]={...resetLayer(),restore:true}})
}
async function readDesign(d:SavedDesign,initial=false){
 const newLayers=freshLayers(ids.value)
 const art:Images={}
 for(const [n,src] of Object.entries(d.design.sources)){
   art[n]=src.startsWith('art:')?(await originalImage({ref:src})).image:await decode(src)
 }
 const remap:Record<string,number>={}
 if(Object.values(d.design.layers).some(l=>l.restore))await getBaseline()
 for(const [n,src] of Object.entries(d.design.sources)){
    const id=++serial;remap[n]=id;sources[id]=src;pictures[id]=art[n];thumbs[id]=thumbnail(art[n])
 }
 for(const [id,l] of Object.entries(d.design.layers)){
   if(!newLayers[id])continue
   Object.assign(newLayers[id],l)
   if(l.source)newLayers[id].source=remap[l.source]
 }
 withStyles(newLayers,d.design.styles)
 if(initial)setState(newLayers,true)
 else layers.value=newLayers
 savedStamp.value=outdated.value?'':stamp.value
}
function openDesign(){
 const d=saved.value
 if(!d)return
 const doRead=()=>execute(()=>readDesign(d))
 if(outdated.value||dirty.value)confirmAction(t('打开已存设计？','Open saved design?'),
  outdated.value?t('游戏文件已有变化。设计将以当前组件为底重新合成，应用前请对比检查。','Game files changed. The design will be recomposed over current parts. Compare before applying.'):
   t('当前修改可在打开后撤销。','You can undo this to return to your changes.'),t('打开','Open'),doRead)
 else void doRead()
}
function save(){
 if(!data.value||busy.value||stale.value)return
 const doSave=()=>execute(async()=>{
   const design=serialize(layers.value,sources)
   if(JSON.stringify(design).length>4*1024*1024-512)throw new Error(t('设计超过 4 MB，请缩小图片后重试。','Design exceeds 4 MB. Use smaller images.'))
   const {sha,group}=data.value!
   const result=await run<{revision:string,updated:string}>('dashboard_save',{key:origin,sha,group,revision:saved.value?.revision??null,design})
   saved.value={sha,group,design,...result}
   savedStamp.value=stamp.value
   notify(t('设计草稿已保存，不影响游戏。','Design saved locally. No game files changed.'),'success')
 })
 if(outdated.value)confirmAction(t('覆盖之前的设计？','Replace previous design?'),
   t('之前的草稿对应另一版游戏文件。此操作只会更新设计草稿。','The previous design used different game files. Only the saved design will be replaced.'),t('保存','Save'),doSave)
 else void doSave()
}
function open(auto=true,keep=false){
 return execute(async()=>{
   const f=file.value
   problem.value=''
   if(!f?.sha256||f.error)throw new Error(f?.error||t('未找到可用的仪表盘，请扫描游戏目录。','Dashboard unavailable. Scan the game folder.'))
   const version=disk.value
   const recovery=keep?serialize(layers.value,sources):undefined
   const a=await run<DashboardAssets>('dashboard',{...spec(f),sha:f.sha256})
   const [images,clips,book]=await Promise.all([decodeMap({...a.components,...a.pictograms}),decodeMap(Object.fromEntries(
    Object.entries(a.metadata).filter(([,m])=>!!m.mask).map(([id,m])=>[id,m.mask!])
   )),decodeFonts(a)])
   if(!alive)return
   const originals=recovery&&Object.values(recovery.layers).some(l=>l.restore)?await readBaseline():{}
   if(!alive)return
   current.value=images;masks.value=clips;baseline.value=originals;cache.clear()
   fonts.value=book
   data.value=a;baseDisk.value=version;staged.value=undefined;chooseScope.value=false
   if(recovery){
     setState(withStyles(recovery.layers,recovery.styles),true)
     savedStamp.value=''
   }else setState(freshLayers(ids.value),true)
   trimSources()
   if(!layers.value[selected.value])selected.value=ids.value[0]
   remember(f)
   try{
    saved.value=await run<SavedDesign|null>('dashboard_load',{key:origin})
    if(auto&&alive&&requested&&requested===incomingHud.value&&requested.key===origin){
      incomingHud.value=null
      await readDesign({...saved.value,sha:a.sha,group:a.group,revision:'',updated:'',design:requested.design},true)
      savedStamp.value=''
      selected.value=changed.value.find(i=>i.startsWith('hud'))??changed.value[0]??selected.value
    }else if(auto&&saved.value&&!outdated.value&&alive)await readDesign(saved.value,true)
   }catch(e){fail(e)}
 },true)
}
function rebase(){
 confirmAction(t('保留修改并重新读取？','Keep edits and reload?'),
  t('将以新文件为底重新合成。如果新版本已包含同一张图片，可能重复叠加。请在生成前对比效果。','This recomposes your edits over the new files. The same artwork could appear twice. Compare before staging.'),
  t('保留修改','Keep edits'),()=>open(false,true))
}
function reload(){
 const act=()=>open(false)
 if(dirty.value)confirmAction(t('重新读取游戏？','Reload game files?'),t('放弃未保存的设计修改，保留已生成的待用版本。','Discard unsaved edits and keep staged versions.'),t('重新读取','Reload'),act)
 else void act()
}
function thumbnail(im:Surface){
 const c=document.createElement('canvas'),scale=Math.min(1,128/Math.max(im.width,im.height))
 c.width=Math.max(1,Math.round(im.width*scale));c.height=Math.max(1,Math.round(im.height*scale))
 c.getContext('2d')!.drawImage(im,0,0,c.width,c.height)
 return c.toDataURL()
}
async function originalImage(request:{ref:string}|{source:string}){
 const {ref,url}=await run<{ref:string,url:string}>('dashboard_art',request,{focus:true})
 try{return {ref,image:await decode(url)}}
 finally{void api('unpin',{url}).catch(()=>{})}
}
async function useArt(id:string,url:string,decoded?:HTMLImageElement){
 const image=decoded??await decode(url)
 if(!alive)return
 const num=++serial
 sources[num]=url;pictures[num]=image;thumbs[num]=thumbnail(image)
 const l=layers.value[id]
 removeImage(l)
 if(isWeaponArt(id)){markIcon();l.restore=false}
 l.source=num;l.hidden=false;
 if(data.value?.supportedStyles.includes(id)&&!isReadout(id)){l.hud={tint:'off'};l.restore=false}
 l.fit=(id==='face'||id==='hudWeapon')?'cover':'contain'
 if(id!=='face'){l.tint='';l.typeface='original';l.profile='original'}
 selected.value=id
}
function preset(id:Backdrop){
 void execute(()=>useArt('face',backdrop(id).toDataURL('image/png')))
}
function importArt(asScene=false,ev?:DragEvent){
 if(!asScene&&(isReadout(selected.value)||isText(selected.value)))return
 const id=selected.value
 void execute(async()=>{
   let path=''
   if(ev){
     const files=Array.from(ev.dataTransfer?.files||[])
     if(files.length!==1)throw new Error(t('请一次拖入一张图片。','Drop one image at a time.'))
     ;[path]=await choose({action:'drop',x:ev.clientX,y:ev.clientY},files)
   }else path=await pick(asScene?t('选择场景截图','Choose scene'):t('选择图片','Choose artwork'),imageFilter())
   if(!path)return
   const src=await run<Source>('import',{path,kind:'picture'},{focus:true})
   try{
    if(!alive)return
    if(asScene){scene.value=await decode(src.url);return}
    const art=await originalImage({source:src.id})
    await useArt(id,art.ref,art.image)
   }finally{void api('unpin',{url:src.url}).catch(()=>{})}
 })
}
function exportPart(){
 const id=selected.value
 void execute(async()=>{
    const image=currentIcon.value?.src??(parts.value[id] as HTMLCanvasElement).toDataURL('image/png')
    const result=await run<{manifest:string}>('dashboard_export',{component:id,image})
    notify(t('组件已导出。','Component exported.'),'success',t('打开目录','Show folder'),()=>reveal(result.manifest))
 })
}

// Scope chooses physical HUD scenes. The actual component mapping is verified
// a second time on the server before a single pending version is produced.
const chooseScope=ref(false),scope=ref<string[]>([])
const revisions=computed(()=>Object.fromEntries(members.value.map(f=>[f.key,f.draftRev??null])))
let scopeRevisions:Record<string,string|null>={}
const restoring=computed(()=>changed.value.some(id=>effective.value[id].restore))
const restoreTargets=computed(()=>members.value.filter(f=>f.baseline&&f.sha256&&f.baseline!==f.sha256))
const applicable=computed(()=>members.value.filter(f=>{
 const ids=(f.info as {components?:string[]}).components
 return !ids?.length||changed.value.some(id=>ids.includes(isReadout(id)?'needle':id))
}))
const available=computed(()=>restoring.value?applicable.value.filter(f=>!!f.baseline):applicable.value)
const targets=computed(()=>available.value.filter(f=>scope.value.includes(f.key)))
const missing=computed(()=>changed.value.filter(id=>!targets.value.some(f=>{
 const ids=(f.info as {components?:string[]}).components
 return !ids?.length||ids.includes(isReadout(id)?'needle':id)
})))
const sceneName=(f:FileItem)=>{
 const a=index.value.get(f.key)!
 return ((english.value&&a.name_en)||a.name).replace(/^(仪表盘|Dashboard)\s*·\s*/,'')
}
const staged=shallowRef<{stamp:string,revisions:Record<string,string>}>()
const ready=computed(()=>{
 const batch=staged.value
 if(!batch||stale.value||batch.stamp!==stamp.value)return []
 const items=members.value.filter(f=>f.draft&&f.draftRev&&batch.revisions[f.key]===f.draftRev)
 return items.length===Object.keys(batch.revisions).length?items:[]
})
const previousDrafts=computed(()=>targets.value.filter(f=>!!f.draft).length)
function showScope(){
 if(busy.value||!changed.value.length||stale.value||fontConflict.value)return
 scopeRevisions=revisions.value
 scope.value=requested?available.value.filter(f=>requested.keys.includes(f.key)).map(f=>f.key):specific?[origin]:available.value.map(f=>f.key)
 chooseScope.value=true
}
function stage(){
 if(busy.value||fontConflict.value||!targets.value.length||stale.value||missing.value.length||restoring.value&&backupBlock.value)return
 const doStage=()=>execute(async()=>{
   const d=data.value!
   const f=file.value!
   const keys=targets.value.map(v=>v.key)
   if(Object.entries(revisions.value).some(([id,rev])=>scopeRevisions[id]!==rev)){
     chooseScope.value=false
     throw new Error(t('待用版本有变化，请重新选择范围。','Staged versions changed. Select the scenes again.'))
   }
   const params={...asStage(effective.value,parts.value),group:d.group,revisions:scopeRevisions,keys}
   const {count,ids}=await run<{count:number,ids:string[]}>('stage',{items:[
    {key:f.key,variant:'file',baseSha:d.sha,draftRev:f.draftRev??null,params}
   ]},{focus:true,refresh:true})
   const files=members.value.filter(v=>ids.includes(v.key+'.file'))
   staged.value={stamp:stamp.value,revisions:Object.fromEntries(files.map(v=>[v.key,v.draftRev!]))}
   chooseScope.value=false
   notify(t('已生成 '+count+' 份待用版本。游戏文件未变动。','Staged '+count+' versions. Game files are unchanged.'),'success')
 })
 if(previousDrafts.value)confirmAction(t('替换已有待用版本？','Replace staged versions?'),
  t('选中范围内有 '+previousDrafts.value+' 份待用版本。将按游戏当前组件重新生成，不会叠加之前的修改。','The selection includes '+previousDrafts.value+' staged versions. New versions use the current game files, discarding previous pending edits for the affected scenes.'),t('重新生成','Replace'),doStage)
 else void doStage()
}
function restoreAll(){
 if(!restoreTargets.value.length||backupBlock.value)return
 void checkChanges(restoreTargets.value.map(f=>spec(f,'baseline')),t('恢复已备份的仪表盘','Restore backed-up dashboards'))
}
function selectPart(id:string){
 if(layers.value[id])selected.value=id
 else notify(t('此场景不含该组件。请从左侧“驾驶界面设计器”打开完整设计。','This part is absent here. Open HUD Designer from the sidebar.'))
}
function shortcut(e:KeyboardEvent){
 if(overlay.value||busy.value||!data.value)return
 if(e.key==='Escape'&&chooseScope.value){e.stopImmediatePropagation();chooseScope.value=false;return}
 if(!e.ctrlKey||e.altKey)return
 const key=e.key.toLowerCase()
 if(!['z','y','s','enter'].includes(key))return
 if((key==='z'||key==='y')&&(e.target as HTMLElement)?.matches('input:not([type=range])'))return
 e.preventDefault();e.stopImmediatePropagation()
 if(chooseScope.value){if(key==='enter')stage();return}
 if((key==='s'||key==='enter')&&e.target instanceof HTMLInputElement)e.target.blur()
 if(key==='s'){if(dirty.value)save()}
 else if(key==='enter')showScope()
 else step(key==='y'||e.shiftKey)
}
onMounted(()=>{window.addEventListener('keydown',shortcut,true);void open()})
onBeforeUnmount(()=>{alive=false;window.removeEventListener('keydown',shortcut,true);dashboardDirty.value=false})
</script>

<template>
 <div class="db-root stack grow" data-dashboard :data-db-origin="origin" @pointerdown.capture="gesture++" @dragover.prevent @drop.prevent.stop="!chooseScope&&!overlay&&data&&importArt(false,$event)">
  <div v-if="problem" class="empty grow center">
   <div class="stack"><b>{{t('未能载入仪表盘','Could not load dashboard')}}</b><span class="hint">{{problem}}</span>
    <div class="row">
     <button class="btn" @click="open()"><RefreshCw/>{{t('重试','Retry')}}</button>
     <button class="btn primary" @click="rescan()"><Scan/>{{t('重新扫描','Rescan')}}</button>
    </div>
   </div>
  </div>
  <div v-else-if="!data" class="grow center muted" role="status"><span class="spinner"/>{{t('正在读取游戏仪表盘…','Reading dashboard parts…')}}</div>
  <template v-else>
   <div class="db-top row gap6" :inert="busy||chooseScope">
    <h2>{{t('驾驶界面设计器','HUD Designer')}}</h2>
    <span class="small status" :class="dirty?'accent':'muted'">{{dirty?t('未保存','Unsaved'):saved&&!outdated&&changed.length?t('已保存','Saved'):''}}</span>
    <span class="grow"/>
    <button class="icon" :disabled="!past.length" :title="t('撤销','Undo')+' · Ctrl Z'" @click="step()" data-db-undo><Undo2/></button>
    <button class="icon" :disabled="!future.length" :title="t('重做','Redo')+' · Ctrl Y'" @click="step(true)" data-db-redo><Redo2/></button>
    <button class="icon" :disabled="!changed.length&&!dirty&&!Object.values(layers).some(l=>l.source)" :title="t('重置设计，可撤销','Reset design (can undo)')" @click="layers=freshLayers(ids)" data-db-reset><RotateCcw/></button>
    <span class="separator"/>
    <button class="icon" :title="t('重新读取游戏文件','Reload game files')" @click="reload" data-db-reload><RefreshCw/></button>
    <button v-if="saved" class="tool" :class="{on:outdated}" :title="outdated?t('草稿使用较早的游戏文件，请对比检查。','Design is based on earlier game files. Compare before use.'):t('打开已存设计','Open saved design')" @click="openDesign" data-db-open><FolderOpen/><span>{{t('打开草稿','Open design')}}</span></button>
    <button class="btn" :disabled="!dirty||stale" :title="t('保存可继续编辑的草稿','Save editable design')+' · Ctrl S'" @click="save" data-db-save><Save/>{{t('保存草稿','Save design')}}</button>
   </div>
   <div v-if="specific&&file" class="source row">
    <span class="accent ellipsis">{{sceneName(file)}}</span>
    <span class="muted ellipsis">{{ids.length===13?t('默认只生成此场景','Only this scene is selected by default'):t('仅列出此场景包含的组件，其他部件仅作参照','Only parts in this scene are editable. Other parts are shown for context.')}}</span>
   </div>
   <div v-if="stale" class="stale row">
    <span class="grow">{{t('游戏文件已变化。请重新读取后再生成。','Game files changed. Reload before staging.')}}</span>
    <button v-if="dirty" class="btn small" @click="rebase">{{t('保留修改并读取','Reload & keep edits')}}</button>
    <button class="btn small" @click="reload"><RefreshCw/>{{t('重新读取','Reload')}}</button>
   </div>
   <div class="db-main grow" :inert="busy">
    <div class="db-nav stack" :inert="chooseScope">
     <div class="scroll grow">
      <div v-if="ids.includes('outer')" class="palette">
       <div class="group spread"><span>{{t('整体配色','HUD palette')}}</span><Paintbrush/></div>
       <div class="themes">
        <button v-for="a in themes" :key="a.id" class="theme" :data-theme="a.id" :title="t(a.zh,a.en)" @click="theme(a)">
         <i :style="{background:'linear-gradient(115deg,'+a.colors[0]+' 50%,'+a.colors[1]+' 50%)'}"/>
         <span>{{t(a.zh,a.en)}}</span>
        </button>
       </div>
      </div>
      <div class="group">{{t('驾驶组件','HUD sections')}}</div>
      <div class="themes hud-tabs">
       <button class="theme" v-for="area in regions.filter(a=>sectionIds(a).length)" :key="area" :class="{on:area===activePart}" :data-hud-area="area" :title="sections[area]" :aria-pressed="area===activePart" @click="switchTab(area)">
        <component :is="sectionIcons[area]"/><span>{{sections[area]}}</span><i v-if="sectionIds(area).some(id=>changed.includes(id))" class="dot"/>
       </button>
      </div>
      <div class="layers" v-for="g in groups.filter(g=>g.ids.length)" :key="g.title">
       <div class="group">{{g.title}}</div>
       <div class="part row gap4" v-for="id in g.ids" :key="id" :class="{active:selected===id||id==='hudWeaponText'&&currentIcon,disabled:layers[id].hidden}">
        <button class="part-name grow" @click="selected=id" :title="label(id)" :data-db-part="id" :aria-pressed="selected===id">
         <component :is="icons[id]||(isText(id)?CaseSensitive:Image)"/><span class="ellipsis">{{english&&id==='panels'?'Frames':english&&id==='hudChase'?'Chase trim':english&&id==='hudWeapon'?'Backdrop':english&&id==='hudWeaponTrim'?'Trim':english&&id==='hudWeaponText'?'Labels':english&&id==='hudWeaponNumber'?'Counts':english&&id==='hudSpeedwall'?'Score panel':label(id)}}</span><i v-if="changed.includes(id)" class="marker"/>
        </button>
        <button v-if="!isReadout(id)&&!isText(id)" :title="layers[id].hidden?t('显示','Show'):t('隐藏','Hide')" :aria-label="label(id)+' · '+t('可见','Visible')" class="icon small" @click="layers[id].hidden=!layers[id].hidden" :aria-pressed="!layers[id].hidden">
         <EyeOff v-if="layers[id].hidden"/><Eye v-else/>
        </button>
       </div>
      </div>
     </div>
     <div class="utility">
      <button class="tool small" :title="t('将当前游戏中的驾驶界面保存为方案','Save in-game dashboards as a scheme')" @click="pinScheme(members,'current')" data-db-current-scheme><Layers3/><span>{{t('保存当前游戏方案','Save in-game set')}}</span></button>
      <button class="tool small" :disabled="!restoreTargets.length||!!backupBlock" :title="t('只恢复有备份且已修改的驾驶界面','Restore changed dashboards that have backups')" @click="restoreAll" data-db-restore-all><Clock3/><span>{{demandBackup?t('恢复已备份组件','Restore backups'):t('恢复全部组件','Restore all parts')}}</span></button>
     </div>
    </div>
    <DashboardStage @team="cop=>previewCop=cop" :styles="styleSet" :original-styles="data.styles" :cop="copScene(origin)" :inert="chooseScope" :parts="parts" :current="current" :masks="masks" :scene="scene" :selected="selected"
     :can-move="!!layer.source&&!layer.off&&!layer.hidden" :disabled="busy||chooseScope" @select="selectPart"
     @move="move" @zoom-image="zoomArtwork" @scene="!chooseScope&&importArt(true)"/>
    <aside class="db-right stack">
     <template v-if="chooseScope">
      <div class="scope stack grow scroll">
       <b>{{t('选择应用范围','Target scenes')}}</b>
       <span class="hint">{{t('选中多个场景会将同一份修改同步到各场景内对应的组件。未改动的部件和未选场景保持原样。','Checked scenes will share these edited parts wherever supported. Other parts and unchecked scenes stay untouched.')}}</span>
       <span v-if="restoring&&available.length!==applicable.length" class="hint accent" data-db-restore-filter>{{t('设计包含恢复操作，仅可选择已有备份的场景。','This design restores parts. Only scenes with backups can be selected.')}}</span>
       <span v-if="data.different.length" class="hint accent">{{t('部分场景已有不同的图像。请先保存当前游戏方案。','Some scenes have distinct art. Save the in-game set first.')}}</span>
       <label class="check all">
        <input type="checkbox" :checked="targets.length===available.length" :indeterminate="targets.length>0&&targets.length<available.length" @change="scope=targets.length===available.length?[]:available.map(f=>f.key)"/>
        {{t('全部适用场景','All applicable scenes')}} · {{targets.length}} / {{available.length}}
       </label>
       <label class="check" v-for="f in available" :key="f.key">
        <input type="checkbox" v-model="scope" :value="f.key" :data-db-scope="f.key"/>
        {{sceneName(f)}}<i v-if="data.different.includes(f.key)" class="marker"/>
       </label>
      </div>
      <div class="db-actions stack">
       <span v-if="missing.length&&targets.length" class="hint accent">{{t('未覆盖','Not included')}} · {{missing.map(label).join(' / ')}}</span>
       <div class="row gap8">
        <button class="btn" @click="chooseScope=false">{{t('返回','Back')}}</button>
        <button class="btn primary grow" :disabled="!targets.length||!!missing.length||stale||restoring&&!!backupBlock" @click="stage" data-db-stage><Check/>{{t('确认生成','Stage')}}</button>
       </div>
      </div>
     </template>
     <template v-else>
      <ReadoutControls v-if="isReadout(selected)||isText(selected)" :cop="previewCop" :key="selected" :id="selected" :label="label(selected)" :layer="layer" :style-value="styleSet[selected]" :can-restore="mayRestore" @reset="layers[selected]=resetLayer()" @restore="restore">
       <div v-if="selected==='hudWeaponText'" class="icon-library">
        <button type="button" v-for="cell in cells" :key="cell.id" :data-weapon-slot="cell.id" @click="selectPart(cell.id)" :title="cell.label">
         <img :src="cell.src" alt="" draggable="false"/>
         <span>{{cell.label}}</span><i v-if="cell.custom" class="marker"/>
        </button>
       </div>
      </ReadoutControls>
      <DashboardProperties v-else :supports-tint="data.supportedStyles.includes(selected)" :current-tint="styleSet[selected]?.tint" :key="selected" :layer="layer" :id="selected" :info="data.metadata[selected]"
       :digits="canBlend?layers.numbers:undefined" :src="currentIcon?.src??data.components[selected]" :custom-icon="currentIcon?.custom" @icon-list="selectPart('hudWeaponText')" @built-in="useBuiltIn" :art="layer.source?thumbs[layer.source]:undefined" :can-restore="mayRestore" :restore-hint="backupBlock||(stale?t('请刷新后重试。','Reload before restoring.'):demandBackup?t('此场景尚未保护。首次写入前会自动备份。如需恢复其他场景，请通过搜索打开相应仪表盘。','This scene will be backed up before its first write. Use search to open another dashboard to restore.'):undefined)"
       @import="importArt()" @backdrop="preset" @reset="layers[selected]=resetLayer()" @restore="restore" @export="exportPart" @unify="c=>palette(layers,[c,c,c])"/>
      <div class="db-actions stack gap8">
       <div v-if="fontConflict" role="alert" class="hint accent" data-db-incompatible>{{t('混用中文、日文和东欧字体可能导致游戏退出。请只固定其中一种，其余读数可选英文。','Mixing Chinese, Japanese and Eastern European fonts can crash the game. Keep one of those families and use English for the other readouts.')}}</div>
       <template v-if="ready.length">
        <div class="spread">
         <button class="tool small" @click="showScope">{{t('调整范围','Change scope')}}</button>
         <button class="tool small" @click="pinScheme(ready)" data-db-scheme><Layers3/>{{t('保存方案','Save set')}}</button>
        </div>
        <button class="btn primary large" @click="applyDrafts(ready)" data-db-apply>{{t('检查并应用','Review & apply')}} · {{ready.length}}<ArrowRight/></button>
       </template>
       <template v-else>
        <span class="small muted">{{changed.length?t('已改 '+changed.length+' 项 · 生成后可检查再应用',changed.length+' edited · Review before applying'):t('已载入游戏当前组件','Current game parts loaded')}}</span>
        <button class="btn primary large" :disabled="!changed.length||stale||fontConflict" @click="showScope" data-db-prepare>{{t('生成待用版本','Stage changes')}}<ArrowRight/></button>
       </template>
      </div>
     </template>
    </aside>
   </div>
   <div v-if="busy" class="db-working center"><span class="spinner"/>{{t('处理中…','Working…')}}</div>
  </template>
 </div>
</template>
<style scoped>
.icon-library{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.icon-library button{position:relative;display:grid;justify-items:center;align-content:center;min-height:66px;background:var(--panel,#191a1d);border:var(--rimline);border-radius:7px;padding:7px 2px;gap:4px;font-size:.8rem;line-height:1.16;overflow-wrap:anywhere}
.icon-library button:hover,.icon-library button:focus-visible{box-shadow:inset 0 0 0 1px var(--accent)}
.icon-library img{width:45px;height:30px;object-fit:contain}
.icon-library .marker{position:absolute;right:6px;top:6px}
.db-root{height:100%;position:relative;container:dashboard / inline-size;gap:0;overflow:hidden}
.db-main{display:grid;grid-template-columns:clamp(175px,17%,211px) minmax(0,1fr) clamp(265px,24%,320px);grid-template-rows:minmax(0,1fr)}
.db-top{padding:12px 18px;border-bottom:var(--line);flex:none}
h2{font-size:1.2rem;font-weight:640;letter-spacing:-.02em;white-space:nowrap;margin:0 6px 0 0}
.separator{height:17px;width:1px;background:#ffffff21;margin:0 4px}
.db-nav,.db-right{gap:0;background:var(--nav);border-right:var(--line);overflow:hidden;min-height:0}
.db-right{background:var(--panel);border-right:none;border-left:var(--line)}
.db-nav>.scroll{padding:15px 9px 12px;scrollbar-gutter:stable}
.group{margin:16px 7px 6px;color:var(--quiet);font-size:.85rem;font-weight:540}
.palette .group{margin-top:0}.palette .group svg{width:14px;height:14px}
.themes{display:grid;grid-template-columns:repeat(2,1fr);gap:5px;padding:0 4px}
.theme{padding:7px 3px;gap:6px;font-size:.86rem;color:var(--body);border-radius:5px;background:#ffffff06;border:var(--line)}
.hud-tabs .theme{flex-direction:column;gap:4px;position:relative;min-height:39px}
.hud-tabs .theme svg{width:16px;height:16px}
.hud-tabs .theme.on{color:var(--accent);border-color:var(--accent);background:var(--glow)}
.hud-tabs .theme .dot{height:4px;width:4px;position:absolute;right:4px;top:4px;background:var(--accent)}
.theme:hover{background:var(--hover2)}
.theme i{width:13px;height:13px;border-radius:50%;flex:none}
.part{color:var(--body);border-radius:6px;gap:2px;margin-top:2px}
.part:hover{background:var(--hover)}
.part.active{background:var(--glow);color:var(--accent)}
.part-name{height:33px;justify-content:start;font-size:.935rem;padding:0 0 0 8px;gap:9px}
.part-name svg{width:16px;height:16px;color:var(--muted)}
.active .part-name svg{color:var(--accent)}
.part.disabled .part-name{opacity:.5}
.part .icon{opacity:.38;margin-right:2px}
.part:hover .icon,.active .icon,.disabled .icon,.part .icon:focus{opacity:1}
.marker{border-radius:50%;background:var(--accent);width:5px;height:5px;flex:none}
.utility{padding:8px;border-top:var(--line)}
.utility button{width:100%;justify-content:start;margin:1px 0}
.scope{padding:16px}
.scope .check{min-height:22px;line-height:1.4}
.scope .all{padding:9px 0;border-block:var(--line)}
.hint{line-height:1.55}
.db-actions{padding:13px 15px;border-top:var(--line);flex:none}
.db-actions .spread{gap:4px}
.db-actions .tool{padding-inline:6px}
.db-actions>.small{text-align:center;font-size:.86rem}
.source{padding:6px 16px;background:var(--nav);font-size:.88rem;border-bottom:var(--line)}
.source>.accent{max-width:45%;flex:none}
.stale{padding:7px 14px;color:var(--accent);font-size:.92rem;background:var(--glow)}
.db-working{position:absolute;left:50%;top:65px;transform:translateX(-50%);font-size:.94rem;padding:10px 14px;border-radius:8px;background:var(--panel);box-shadow:0 4px 20px #0005;z-index:2}
.empty>.stack{max-width:430px;padding:20px}
@container dashboard (max-width:1000px){
 .db-main{grid-template-columns:165px minmax(0,1fr) 254px}
 .db-top{padding-inline:12px;gap:3px}
 .db-nav>.scroll{padding-inline:5px}
 .part-name{font-size:.87rem;padding-left:6px;gap:6px}
 .theme{font-size:.81rem;gap:4px}
}
@container dashboard (max-width:864px){
 .db-main{grid-template-columns:58px minmax(0,1fr) 238px}
 .db-top .tool span,.status,.part-name span,.group,.part .icon,.utility span,.theme span{display:none}
 .db-nav>.scroll{padding-inline:7px;scrollbar-gutter:auto}
 .part{margin:3px auto;max-width:40px}
 .part-name,.utility button{padding:0;justify-content:center;position:relative}
 .part-name svg{width:17px;height:17px}
 .part .marker{position:absolute;right:2px;top:4px}
 .themes{gap:4px;padding:0}.themes.hud-tabs{grid-template-columns:1fr;gap:1px}.hud-tabs .theme{min-height:32px}
 .theme{background:none;border:none}
 .layers{border-top:var(--line);margin-top:6px}
 .db-actions{padding:10px}
}
@media(max-height:800px){
 .part-name{height:29px}
 .group{margin-top:10px}
 .db-nav>.scroll{padding-block:9px}
 .db-top{padding-block:7px}
 .db-actions{padding-block:9px}
}
@media(max-height:590px){
 .db-actions .small:not(.tool){display:none}.utility{padding-block:2px}
 .part-name{height:26px}
}
</style>
