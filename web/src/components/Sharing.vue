<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,reactive,ref,shallowRef,watch} from 'vue'
import {AlertCircle,Check,ChevronRight,Download,FileBox,FolderOpen,Gauge,Layers3,
 LibraryBig,LoaderCircle,PackageOpen,PenLine,Plus,RectangleHorizontal,RefreshCw,Send,
 ShieldCheck,Sticker,Undo2,Upload,X} from 'lucide-vue-next'
import {api} from '../api'
import {text as t} from '../locale'
import {db,index,pick,reveal,notify,fail,run,navigate,edit,applyDrafts,confirmAction} from '../studio'
import {title,shortTime,prettyBytes,type FileItem} from '../model'
import {decode,resetLayer} from '../dashboard'
import {hudTransfer} from '../hudTransfer'
import {plateTransfer,plateScopes,type PlateDesign} from '../plate'
import {droppedPack,incomingHud,incomingPlate,type PackCatalog,type Inspection,type HudRecipe,
 type FileSource,type PackKind,type Selection,type SavedPack} from '../sharing'
import Choice from './Choice.vue'
import '../sharing.css'

const choices=shallowRef<PackCatalog>({hud:[],plate:null,decals:[],saved:[]})
const mode=ref<'receive'|'compose'>('receive')
const busy=ref(false),error=ref(''),rights=ref(false),replace=ref(false)
const inspecting=shallowRef<Inspection>(),source=shallowRef<FileSource>()
const shots=shallowRef<{part:'hud'|'plate'|'decal',key:string,url:string,label:string}[]>([])
const items=shallowRef<Record<string,unknown>[]>([])
const active=ref(0),exported=ref(''),staged=shallowRef<{key:string,revision:string}[]>([])
const draft=reactive({name:'',author:'',description:'',hud:'',all:true,scenes:[] as string[],plate:false,decals:[] as string[]})
const current=computed(()=>shots.value[active.value])
const manifest=computed(()=>inspecting.value?.manifest)
const designs=computed(()=>manifest.value?.designs)
const selection=computed(()=>source.value&&'selection' in source.value)
const selectedId=computed(()=>source.value&&'id' in source.value?source.value.id:'')
const selectedPack=computed(()=>choices.value.saved.find(p=>p.id===selectedId.value))
const undo=computed(()=>choices.value.undo?.id===selectedId.value?choices.value.undo:null)
const incoming=computed(()=>source.value&&'path' in source.value)
const readable=computed(()=>choices.value.hud.length+choices.value.decals.length+Number(!!choices.value.plate))
const count=computed(()=>draft.decals.length+Number(draft.plate)+Number(!!draft.hud))
const conflict=computed(()=>incoming.value?choices.value.saved.find(x=>x.name.toLowerCase()===manifest.value?.name.toLowerCase()):undefined)
const oldDrafts=computed(()=>Object.values(inspecting.value?.pins??{}).filter(x=>x.draft).length)
const targetFile=(key:string)=>index.value.get(key)?.files.file
const stale=computed(()=>Object.entries(inspecting.value?.pins??{}).some(([key,p])=>{
 const f=targetFile(key)
 return !f||f.sha256!==p.sha||(f.draftRev??null)!==p.draft
}))
const imgEntries=computed(()=>Object.entries(manifest.value?.images??{}))
const iconLabels=computed(()=>{
 const design=designs.value?.hud?.design
 const labels:Record<string,string[]>={}
 if(!design)return labels
 const names:Record<string,string>={hudTurbo:t('涡轮','Turbo'),hudEMP:'EMP',hudJammer:t('干扰器','Jammer'),
   hudSpike:t('钉刺带','Spike strip'),hudHeli:t('直升机','Helicopter'),hudBlock:t('路障','Roadblock')}
 for(const [key,name] of Object.entries(names)){
   const n=design.layers[key]?.source
   if(n)(labels[design.sources[n]]??=[]).push(name)
 }
 return labels
})
const plateTargets=computed(()=>plateScopes.filter(k=>designs.value?.plate?.targets[k]).map(k=>
 k==='racer'?t('车手','Racers'):k==='cop'?t('警察','Cops'):t('长牌','Wide')).join(' · '))
const wideTargets=computed(()=>Object.keys(inspecting.value?.pins??{}).filter(k=>k!=='p1'&&/^p\d+$/.test(k)).map(caption))
const scope=computed(()=>designs.value?.hud?.keys.map(caption)??[])
const enough=computed(()=>!inspecting.value||inspecting.value.bytes*2<inspecting.value.free)
const stageSpace=computed(()=>!inspecting.value||inspecting.value.estimate<inspecting.value.free)
const kindNames=computed<Record<PackKind,string>>(()=>({hud:t('驾驶界面','HUD'),plate:t('车牌','Plates'),
 decals:t('车贴素材','Decals'),collection:t('组合方案','Collection')}))
const icons={hud:Gauge,plate:RectangleHorizontal,decals:Sticker,collection:Layers3}
const scenes=computed(()=>[...index.value.values()].filter(a=>a.kind==='dashboard'&&a.files.file&&!a.files.file.error))
const options=computed(()=>choices.value.hud.map(f=>({value:f.key,label:caption(f.key)})))
function resetScope(value:string){
 draft.all=value==='h1'
 draft.scenes=value?[value]:[]
}
function caption(key:string){
 const a=index.value.get(key)
 return a?title(a):key
}
function origin(token:string){
 const id=token.split('.')[0]
 if(id==='current')return t('当前使用','In game')
 return id==='draft'?t('待应用','Staged'):db.value?.schemes.find(x=>x.id===id)?.name||t('自定义方案','Preset')
}
function selectedElsewhere(token:string){
 const key=token.split('.')[1]
 return draft.decals.some(x=>x!==token&&x.split('.')[1]===key)
}
let alive=true
async function execute(fn:()=>Promise<void>){
 if(busy.value)return
 busy.value=true
 error.value=''
 try{await fn()}
 catch(e){if(alive){error.value=e instanceof Error?e.message:String(e);if(!error.value)fail(e)}}
 finally{busy.value=false;if(alive&&droppedPack.value)void takeDrop()}
}
function closePreview(){
 const urls=Object.values(inspecting.value?.urls??{})
 for(const url of urls)void api('unpin',{url}).catch(()=>{})
 inspecting.value=undefined;source.value=undefined
 active.value=0;shots.value=[];items.value=[];error.value='';exported.value=''
 staged.value=[];rights.value=false;replace.value=false
}
function switchMode(next:'receive'|'compose'){
 if(busy.value)return
 closePreview();mode.value=next
}
async function refresh(){
 choices.value=await run<PackCatalog>('sharing',{op:'catalog'})
 if(!choices.value.hud.some(d=>d.key===draft.hud))draft.hud=''
 if(!choices.value.plate)draft.plate=false
 draft.decals=draft.decals.filter(k=>choices.value.decals.some(d=>d.token===k))
}
async function inspect(input:FileSource){
 closePreview()
 const result=await run<Inspection>('sharing',{op:'inspect',source:input})
 let keep=false
 try{
   if(!alive)return
   const art:Record<string,HTMLImageElement>={}
   const views:typeof shots.value=[],payload:Record<string,unknown>[]=[]
   const {hud,plate,decals}=result.manifest.designs
   const refs=new Set(Object.values(hud?.design.sources??{}))
   for(const option of Object.values(plate?.targets??{}))if(option?.source)refs.add(option.source)
   for(const ref of refs)art[ref]=await decode(result.urls[ref])
   if(hud){
    const {layers,styles}=hud.design
    const full={...layers}
    for(const key of Object.keys(styles??{}))if(!full[key])full[key]=resetLayer()
    const view=await hudTransfer(hud.key,{...hud.design,layers:full},art,hud.keys)
    views.push({key:hud.key,label:kindNames.value.hud,part:'hud',url:view.preview.toDataURL()})
    payload.push(...view.items)
   }
   if(plate){
    const view=await plateTransfer(plate,art)
    views.push({key:'p1',label:kindNames.value.plate,part:'plate',url:view.preview.toDataURL()})
    payload.push(...view.items)
   }
   for(const d of decals||[])views.push({key:d.key,label:caption(d.key),part:'decal',url:result.urls[d.source]})
   if(!alive)return
   inspecting.value=result;source.value=input;shots.value=views;items.value=payload;keep=true
 }finally{
   if(!keep)for(const url of Object.values(result.urls))void api('unpin',{url}).catch(()=>{})
 }
}
async function takeDrop(){
 if(!alive||busy.value||!droppedPack.value)return
 const path=droppedPack.value
 droppedPack.value=''
 mode.value='receive'
 await execute(()=>inspect({path}))
}
function open(){
 return execute(async()=>{
   const path=await pick(t('打开创意分享包','Open a shared design'),'HPR Studio|*.hprpack')
   if(path){mode.value='receive';await inspect({path})}
 })
}
function saved(pack:SavedPack){return execute(()=>inspect({id:pack.id}))}
function prepare(){
 const d=choices.value.hud.find(x=>x.key===draft.hud)
 const keys=d&&draft.all?scenes.value.map(a=>a.key):d?[...draft.scenes]:[]
 const sel:Selection={name:draft.name.trim(),author:draft.author.trim(),description:draft.description.trim(),
  hud:d?{key:d.key,revision:d.revision,keys}:null,
  plate:draft.plate?choices.value.plate!.revision:null,decals:[...draft.decals]}
 return execute(()=>inspect({selection:sel}))
}
function send(){
 if(!inspecting.value||!source.value||!rights.value)return
 const data={op:'export',source:source.value,sha:inspecting.value.sha,rights:true}
 return execute(async()=>{
   const r=await run<{path:string}>('sharing',data,{focus:true})
   exported.value=r.path
   notify(t('已导出分享包','Design package exported'),'success',t('打开目录','Show folder'),()=>reveal(r.path))
 })
}
function commit(stage:boolean){
 if(!inspecting.value||selection.value||!source.value||stale.value)return
 const pack=inspecting.value,src=source.value
 const replacePlan=replace.value&&conflict.value?{id:conflict.value.id,sha:conflict.value.sha}:null
 const data={op:stage?'stage':'save',source:src,sha:pack.sha,replace:replacePlan,
  ...(stage?{items:items.value,pins:pack.pins,replaceDrafts:oldDrafts.value>0}:{})}
 const apply=()=>execute(async()=>{
   const saved=await run<{id:string,name:string,ids?:string[]}>('sharing',data,{focus:true,refresh:true})
   if(!alive)return
   source.value={id:saved.id}
   rights.value=false;replace.value=false
   staged.value=(saved.ids||[]).map(id=>{
     const key=id.split('.')[0]
     return {key,revision:targetFile(key)?.draftRev??''}
   })
   await refresh()
   notify(stage?t('已生成待用版本，尚未改动游戏。','Staged. Game files are unchanged.'):
     t('已保存到创意库，可继续编辑。','Saved in your design library.'),'success')
 })
 if(stage&&oldDrafts.value)confirmAction(t('已有待用版本','Staged versions exist'),
  t('目标范围含 '+oldDrafts.value+' 份待用版本。被替换的版本会存入以 ↶ 开头的自定义方案。车手和警察短牌共用一份文件。',
   oldDrafts.value+' targets have staged edits. Replaced edits are kept in a preset starting with ↶. Both short plate groups share one file.'),
  t('保留副本并生成','Keep copy and stage'),apply)
 else void apply()
}
function revert(){
 const receipt=undo.value
 if(!receipt)return
 const label=receipt.added?t('撤销本次导入','Undo this import'):t('撤销生成','Undo staging')
 const prompt=receipt.count?t('移除这次生成的待用版本和方案，恢复原有待用内容。已应用的修改请从修改记录撤销。',
  'Remove this batch and its presets, restoring previous staged items. Use History for applied changes.'):
  t('从创意库移除本次导入的副本，源文件保持不变。','Remove this imported copy. Your original file stays in place.')
 confirmAction(label,prompt,t('撤销','Undo'),()=>execute(async()=>{
  await run('sharing',{op:'undo',ticket:receipt.ticket},{refresh:true})
  closePreview()
  await refresh()
  notify(t('已撤销，游戏文件未变动。','Undone. Game files are unchanged.'),'success')
 }))
}
function review(){
 const list:FileItem[]=[]
 for(const pin of staged.value){
  const file=targetFile(pin.key)
  if(!file?.draftRev||file.draftRev!==pin.revision){
    notify(t('待用版本已变，请重新核对。','Staged items changed. Review them again.'),'error');return
  }
  list.push(file)
 }
 return applyDrafts(list)
}
function editCurrent(){
 const part=current.value
 if(!part||!selectedPack.value)return
 const data={op:'edit',source:source.value,sha:inspecting.value!.sha,part:part.part,key:part.key}
 return execute(async()=>{
  if(part.part==='plate'){
    const result=await run<PlateDesign>('sharing',data)
    if(alive){incomingPlate.value=result;navigate('plate')}
  }else if(part.part==='hud'){
    const result=await run<HudRecipe>('sharing',data)
    if(alive){incomingHud.value=result;navigate('dashboard',result.key)}
  }else{
    const result=await run<{path:string}>('sharing',data)
    const f=targetFile(part.key)
    if(alive&&f)await edit(f,result.path,[f])
  }
 })
}
watch(droppedPack,()=>void takeDrop())
watch(db,()=>{
 if(staged.value.some(pin=>targetFile(pin.key)?.draftRev!==pin.revision)){
   staged.value=[]
   choices.value={...choices.value,undo:null}
 }
})
onMounted(()=>void execute(refresh))
onBeforeUnmount(()=>{alive=false;closePreview()})
</script>

<template>
 <section class="share-root grow">
  <header class="spread share-heading">
   <h1>{{t('创意分享','Creative sharing')}}</h1>
   <div class="segment">
    <button :disabled="busy" :class="{active:mode==='receive'}" @click="switchMode('receive')" data-share-library><LibraryBig/>{{t('创意库','Library')}}</button>
    <button :disabled="busy" :class="{active:mode==='compose'}" @click="switchMode('compose')" data-share-compose><Plus/>{{t('制作分享包','Create package')}}</button>
   </div>
   <button class="btn" :class="{primary:mode==='receive'}" :disabled="busy" @click="open" data-share-open><FolderOpen/>{{t('打开分享包','Open package')}}</button>
  </header>
  <div v-if="error" class="row share-error" role="alert"><AlertCircle/><span class="grow wrap">{{error}}</span>
   <button class="icon small" :title="t('关闭','Close')" @click="error=''"><X/></button>
  </div>
  <div class="share-layout grow" :class="{compose:mode==='compose'&&!inspecting}">
   <aside class="share-side stack">
    <div class="spread">
     <h3>{{mode==='receive'?t('收到的设计','Saved designs'):t('选择内容','Choose content')}}</h3>
     <button :title="t('刷新','Refresh')" class="icon small" :disabled="busy" @click="closePreview();execute(refresh)"><RefreshCw/></button>
    </div>
    <div v-if="mode==='receive'" class="scroll grow stack gap4">
     <p v-if="!choices.saved.length" class="small">{{t('导入的方案会保存在这里，原有编辑器草稿保持不变。','Imported designs appear here. Your editor drafts stay intact.')}}</p>
     <button v-for="row in choices.saved" :key="row.id" class="share-saved" :class="{on:selectedId===row.id}" :disabled="busy" @click="saved(row)" data-share-received>
      <component :is="icons[row.kind]"/>
      <span class="grow stack gap4"><b class="wrap" :title="row.name">{{row.name}}</b>
       <small class="muted ellipsis">{{kindNames[row.kind]}} · {{prettyBytes(row.bytes)}}</small></span>
      <ChevronRight/>
     </button>
    </div>
    <div v-else class="scroll grow stack gap16">
     <fieldset :disabled="busy||!!inspecting" class="stack gap16">
      <section class="stack">
       <label class="row"><input type="checkbox" :checked="!!draft.hud" :disabled="!choices.hud.length"
        @change="draft.hud=draft.hud?'':choices.hud[0].key;resetScope(draft.hud)" data-share-hud/>
        <Gauge/><b>{{t('驾驶界面','HUD')}}</b></label>
       <template v-if="draft.hud">
        <Choice v-model="draft.hud" :options="options" :label="t('已存草稿','Saved design')" @update:model-value="resetScope"/>
        <label class="row small"><input type="checkbox" v-model="draft.all" data-share-hud-all/>{{t('应用到全部适用场景','All applicable scenes')}}</label>
        <small v-if="!draft.all" class="muted">{{t('只分享所选场景使用的装备图标。','Only icons used in the selected scenes are included.')}}</small>
        <details v-if="!draft.all" class="share-scopes small" open>
         <summary>{{t('自选场景','Choose scenes')}} · {{draft.scenes.length}}</summary>
         <label v-for="a of scenes" :key="a.key" class="row"><input type="checkbox" :value="a.key" v-model="draft.scenes"/><span class="wrap">{{caption(a.key)}}</span></label>
        </details>
       </template>
       <button v-else-if="!choices.hud.length" class="link" @click="navigate('dashboard')">{{t('先保存驾驶界面草稿','Save a HUD first')}}<ChevronRight/></button>
      </section>
      <section class="stack">
       <label class="row"><input type="checkbox" v-model="draft.plate" :disabled="!choices.plate" data-share-plate/>
        <RectangleHorizontal/><b>{{t('车牌','License plates')}}</b></label>
       <small class="muted" v-if="choices.plate">{{shortTime(choices.plate.updated)}}</small>
       <button v-else class="link" @click="navigate('plate')">{{t('先保存车牌草稿','Save a plate first')}}<ChevronRight/></button>
      </section>
      <section class="stack">
       <div class="row"><Sticker/><b>{{t('车贴素材','Decals')}}</b><small class="muted">{{draft.decals.length}} / {{choices.decals.length}}</small></div>
       <p class="small">{{t('仅显示本工作室保留了画布的当前、待用和已存车贴。不含车身图层布局。','Current, staged and saved decals with artwork from this workspace. No vehicle layouts.')}}</p>
       <button v-if="!choices.decals.length" class="link" @click="navigate('decal')">{{t('从图片生成车贴','Create a decal')}}<ChevronRight/></button>
       <label v-for="d in choices.decals" :key="d.token" class="row small">
        <input type="checkbox" :value="d.token" v-model="draft.decals" :disabled="selectedElsewhere(d.token)" data-share-decal/>
        <span class="grow stack gap4"><b class="ellipsis" :title="caption(d.key)">{{caption(d.key)}}</b>
        <small class="muted ellipsis" :title="origin(d.token)">{{origin(d.token)}} · {{d.key.slice(1)}}</small></span>
       </label>
      </section>
     </fieldset>
    </div>
    <button v-if="mode==='compose'&&inspecting" class="btn" :disabled="busy" @click="closePreview"><PenLine/>{{t('调整内容','Edit selection')}}</button>
   </aside>
   <div class="grow share-main stack" v-if="inspecting&&manifest">
    <div class="spread share-title">
      <div class="grow stack gap4">
       <span class="eyebrow">HPRPACK · {{kindNames[manifest.kind]}}</span>
       <h2 class="ellipsis" :title="selectedPack?.name||manifest.name">{{selectedPack?.name||manifest.name}}</h2>
      </div>
      <button v-if="selectedPack" class="btn small" :disabled="busy" @click="editCurrent" data-share-edit><PenLine/>{{t('继续编辑','Edit design')}}</button>
      <button class="icon small" :disabled="busy" :title="t('取消','Cancel')" @click="closePreview"><X/></button>
    </div>
    <div class="share-screen grow" :class="{alpha:current?.part==='decal'}">
     <img v-if="current" :src="current.url" :alt="current.label" data-share-preview/>
    </div>
    <div class="share-tabs" v-if="shots.length>1">
     <button v-for="(s,i) in shots" :key="s.key" :class="{on:active===i}" :title="s.label" @click="active=i">
      <img :src="s.url" alt=""/><span class="ellipsis">{{s.label}}</span>
     </button>
    </div>
    <div class="share-context small">
     <span>{{t('本机合成预览','Local preview')}}</span>
     <span v-if="manifest.author">{{t('署名','By')}} · {{manifest.author}}</span>
     <span>{{prettyBytes(inspecting.bytes,2)}}</span>
    </div>
   </div>
   <div v-else-if="mode==='compose'" class="share-compose scroll grow">
    <div class="stack gap20">
     <div class="stack gap6">
      <span class="eyebrow">HPRPACK</span>
      <h2>{{t('给作品命名','Name your design')}}</h2>
      <p>{{t('一份文件可以组合驾驶界面、车牌和多张车贴。','Combine HUD, plates and decals in a single file.')}}</p>
     </div>
     <label class="stack gap6">{{t('方案名称','Design name')}}
      <input v-model="draft.name" class="text" maxlength="72" :placeholder="t('例如，山海公路','For example, Coast Highway')" data-share-name/></label>
     <label class="stack gap6">{{t('作者昵称 · 可选','Display name · optional')}}
      <input v-model="draft.author" class="text" maxlength="48" autocomplete="off" data-share-author/></label>
     <label class="stack gap6">{{t('一句介绍 · 可选','Short description · optional')}}
      <input v-model="draft.description" class="text" maxlength="320" data-share-description/></label>
     <div class="spread">
      <span class="muted small">{{count}} {{t('项已选','selected')}}</span>
      <button class="btn primary" @click="prepare" :disabled="busy||!draft.name.trim()||!count||!readable||!!draft.hud&&!draft.all&&!draft.scenes.length" data-share-prepare>
       {{t('预览分享内容','Review package')}}<ChevronRight/></button>
     </div>
    </div>
   </div>
   <div v-else class="empty grow share-empty">
    <div class="share-drop-art"><FileBox/></div>
    <h2>{{t('打开一份新设计','Open a shared design')}}</h2>
    <p>{{t('拖入 .hprpack 文件，先查看在本机的效果。导入和生成待用版本都不会写入游戏。','Drop a .hprpack file to preview it locally. Importing and staging leave the game unchanged.')}}</p>
    <div class="row"><button class="btn" @click="open" :disabled="busy"><Download/>{{t('选择文件','Select file')}}</button>
     <button class="tool" @click="switchMode('compose')" :disabled="busy"><Send/>{{t('分享我的设计','Share my design')}}</button></div>
   </div>
   <aside v-if="inspecting&&manifest" class="share-detail stack">
    <div class="scroll stack grow gap16">
     <div class="stack gap6">
      <h3>{{t('分享内容','Contents')}}</h3>
      <p v-if="manifest.description" class="small">{{manifest.description}}</p>
      <details v-if="scope.length">
       <summary><Gauge/> {{t('驾驶界面','HUD')}} · {{scope.length}} {{t('个场景','scenes')}}</summary>
       <small v-for="v in scope" :key="v" class="muted">{{v}}</small>
      </details>
      <p v-if="designs?.hud?.design.styles?.hudWeaponText?.icons==='stock'" class="small accent">{{t('所选场景将使用装备名称，替换现有装备图标。','Equipment names replace any existing custom icons in the selected scenes.')}}</p>
      <div v-if="plateTargets" class="row small"><RectangleHorizontal/>{{plateTargets}} · {{t('共享车牌','Shared plates')}}</div>
      <details v-if="wideTargets.length">
       <summary>{{t('长车牌适用范围','Wide plate scope')}} · {{wideTargets.length}}</summary>
       <small v-for="v in wideTargets" :key="v" class="muted">{{v}}</small>
      </details>
      <details v-if="designs?.decals?.length">
       <summary><Sticker/> {{t('车贴','Decals')}} · {{designs.decals.length}}</summary>
       <small v-for="d in designs.decals" :key="d.key" class="muted">{{caption(d.key)}} · {{d.key.slice(1)}} {{d.picker?t('含选择页图标','+ picker icon'):''}}</small>
      </details>
      <p v-if="designs?.decals?.length" class="small">{{t('会影响使用同一图案的涂装。车身图层布局未包含。','Affects wraps using these decals. Body layer placement is excluded.')}}</p>
      <p class="small">{{t('未修改的组件沿用接收者的当前资源。','Untouched parts keep the recipient’s current artwork.')}}</p>
     </div>
     <section v-if="imgEntries.length" class="stack">
      <h4>{{t('随包原图','Included images')}} · {{imgEntries.length}}</h4>
      <div class="share-art" v-for="[h,m] of imgEntries" :key="h">
       <img :src="inspecting.urls['art:'+h]" alt="" loading="lazy"/>
       <span class="small muted wrap">
        <b v-if="iconLabels['art:'+h]">{{iconLabels['art:'+h].join(' · ')}}<br></b>
        {{m.width}} × {{m.height}}<br>{{prettyBytes(m.bytes)}}
       </span>
      </div>
     </section>
     <section class="stack gap6" v-if="!selection">
      <div class="row positive small"><ShieldCheck/>{{t('格式和文件校验通过','Format & integrity checked')}}</div>
      <p class="small">{{t('校验无法确认作者身份。请核对作品内容和适用范围。','Checks cannot verify authorship. Check the preview and affected targets.')}}</p>
      <details class="small"><summary>SHA-256</summary><code>{{inspecting.sha}}</code></details>
     </section>
     <div v-if="conflict" class="stack gap8 share-conflict" data-share-conflict>
      <b>{{t('库中已有同名设计','Name already in use')}}</b>
      <label class="row small"><input type="radio" :value="false" v-model="replace"/>{{t('添加副本并编号','Add a numbered copy')}}</label>
      <label class="row small"><input type="radio" :value="true" v-model="replace"/>{{t('沿用名称，旧版另存','Keep name, move old version')}}</label>
     </div>
     <p v-if="oldDrafts&&!selection&&!staged.length" class="small accent">{{t('范围内已有待用版本','Already staged in scope')}} · {{oldDrafts}}</p>
     <div v-if="selection" class="stack gap8">
      <p class="small">{{t('背景和装备图标会保留整张原图，包括裁切区外的内容。请确认不含隐私。','Backgrounds and equipment icons include the entire image. Check for private content outside the crop.')}}</p>
      <label class="check small"><input type="checkbox" v-model="rights" data-share-rights/>{{t('我有权分享以上设计和图片','I have permission to share these designs and images')}}</label>
     </div>
    </div>
    <div class="share-actions stack gap8">
     <button v-if="undo" class="tool small" :disabled="busy" @click="revert" data-share-undo><Undo2/>{{undo.added?t('撤销本次导入','Undo import'):t('撤销生成','Undo staging')}}</button>
     <template v-if="exported">
      <div class="positive row small"><Check/>{{t('已导出分享文件','Package exported')}}</div>
      <span class="mono selectable small">{{exported}}</span>
      <button class="btn" @click="reveal(exported)"><FolderOpen/>{{t('打开目录','Show folder')}}</button>
     </template>
     <template v-else-if="staged.length">
      <span class="positive small">{{t('已保存方案并生成待用版本','Preset saved and staged')}} · {{staged.length}}</span>
      <button class="btn primary" @click="review" data-share-review><Check/>{{t('检查并应用','Review & apply')}}</button>
      <button class="btn" @click="navigate('pending')">{{t('查看待应用','View pending')}}</button>
     </template>
     <template v-else>
      <span v-if="!enough||(!stageSpace&&!selection)" class="danger small">{{t('工作区空间不足','Insufficient workspace space')}}</span>
      <span v-else-if="!selection" class="muted small">{{t('预计生成需','Est. staging space')}} ≈ {{prettyBytes(inspecting.estimate)}}</span>
      <button v-if="selection" class="btn primary" :disabled="busy||!rights||!enough" @click="send" data-share-export><Upload/>{{t('导出分享包','Export package')}}</button>
      <template v-else>
       <button v-if="stale" class="btn" :disabled="busy" @click="execute(()=>inspect(source!))"><RefreshCw/>{{t('重新核对变动','Refresh changed targets')}}</button>
       <button v-if="incoming" class="btn" :disabled="busy||!enough||stale" @click="commit(false)" data-share-save><LibraryBig/>{{t('仅导入创意库','Save to library only')}}</button>
       <button class="btn primary" :disabled="busy||!stageSpace||stale" @click="commit(true)" data-share-stage>
        <PackageOpen/>{{incoming?t('导入并生成待用版本','Import & stage'):t('生成待用版本','Stage design')}}</button>
      </template>
     </template>
    </div>
   </aside>
   <div v-if="busy" class="share-wait row" role="status"><LoaderCircle class="spinner"/>{{t('正在核对设计…','Checking design…')}}</div>
  </div>
 </section>
</template>
