import {english,tr,text} from './locale'
import type {QualityChoice} from './quality'
export type GuideArea={name:string,points:[number,number][],optional:boolean}
export type GuideLayout={name:string,top:number,bottom:number,areas:GuideArea[],speedwall?:GuideArea[]}
export type Guides={schema:number,layouts:Record<string,GuideLayout>,events:Record<string,string>}
export type Kind='plate'|'dashboard'|'loading'|'decal'|'video'|'extra'
export type Variant='file'|'std'|'4k'
export type Origin='current'|'draft'|'history'|'baseline'|'scheme'|'stock'|'input'|'icons'|'palette'
export type RefSpec={key:string,variant:Variant,from:Origin,id?:string,sha?:string,draftRev?:string}
export type Info={
  width:number,height:number,format:string,codec?:string,fps?:number,duration?:number,frames?:number,
  audio?:number,audio_rates?:number[],levels?:number,mips?:number,internal_ids?:Record<string,string>,
  resource_ids?:Record<string,number>,internal_id?:string,stem?:string,capacity?:number,pixel_aspect?:number,switchable?:boolean
}
export type Candidate={
  key:string,variant:Variant,sha256:string,size:number,info:Info,rel:string,
  expected:string,baseline:string,name:string,updated:string,params:Record<string,any>,origin:string,category?:string,categorySha?:string,categoryFingerprint?:string,categoryBaseline?:string,iconId?:number
}
export type Source={id:string, name:string,kind:'picture'|'decal'|'loading'|'video',info:Info,bytes:number,url:string}
export type FileItem={
  key:string,variant:Variant,sha256:string,size:number,info:Info,rel:string,baseline:string,error:string,
  draft?:Candidate,draftRev?:string,modified:boolean,external:boolean,previous:string,hot:string|null,
  instruction:string,stock:boolean|null,stockCopy:boolean,categoryFingerprint?:string,categoryModified?:boolean,categoryIssue?:string
}
export type Annotation={
  name?:string,name_en?:string,note?:string,scenes?:string[],favorite?:boolean,tags?:string[],confirmed?:boolean,
  events?:string[]|null
}
export type Observation={level:string,verifiedVariants?:Variant[],hot?:string,summary:string,confirmedEvents?:string[],evidence:string[]}
export type Asset={
  key:string,ref:string,name:string,name_en:string,kind:Kind,basis:string,category:string,
  scenes:string[],events:string[],evidence:string[],notes:string[],screens?:string[],
  files:Partial<Record<Variant,FileItem>>,note:Annotation,meta:Record<string,any>,
  observation?:Observation,historicalObservation?:Observation
}
export type Race={
  key:string,id:string,name_en:string,name_zh:string,faction:string,scene:string,mode:string,mode_en:string,
  region:string,track:string,roads:string[],tier:string,position:number,
  map_x:number,map_z:number,loading_ids:string[],status:string,evidence:string,road_ids:number[],weather:string[],
  hours?:number,tier_zh:string,anchors:{id:number,x:number,z:number}[]
}
export type Reference={backupCount?:number,backupBytes?:number,recovery?:string,draftRevisions?:Record<string,string>,id:string,label:string,when:string,items:ReviewItem[],skipped:number,running:boolean,canHot:boolean,external:boolean,dependencies?:Record<string,string>,state?:string,error?:string}
export type ReviewItem=RefSpec & {
  name:string,rel:string,before:string,after:string,beforeSize:number,afterSize:number,texture?:Info,
  external:boolean,instruction:string,hot:string|null,iconIds?:number[],colours?:string[],owners?:string[]
}
export type Scheme={id:string,name:string,description:string,items:Record<string,Candidate>,updated:string,hidden?:boolean}
export type Transaction={id:string,seal:string,label:string,state:string,started_at:string,finished_at:string,hot:boolean,error?:string,errors?:string[],
  items:{rel:string,before:string,after:string,size_before:number,size_after:number,icon_ids?:number[]}[],context:{mode?:string,sources?:(RefSpec&{owners?:string[]})[]}}
export type FrameBox=[number,number,number,number]
export type Framing={width:number,height:number,screen:[number,number],visible:FrameBox,aperture:FrameBox,description:string}
export type Library={
  framing?:Record<string,Framing>,
  revision:number,assets:Asset[],events:Race[],rad:string,schemes:Scheme[],queue:Reference[],
  details:{
    blockReason?:string,incompleteCount?:number,
    game:string,data:string,build:{buildid:string,ea_version:string,platform:string},backup:any,otherBackups:any[],
    history:Transaction[],versionChanged:boolean,profilesChanged?:boolean,missingProfiles?:string[],profileBackups?:any[],matchingBackup?:{path:string,count:number,started_at:string,mode?:'full'|'demand'}|null,interrupted:string[],verified:any,problems:string[],scan:any,free:number,gameFree:number
  },stock:{available:boolean,reason:string,total?:number,matched?:number,when?:string},sources:Record<string,string>,
  startup:any,guides:Guides|null,imports:{id:string,when:string,count:number}[],preferences?:Record<string,any>
}
export type Job={id:string,title:string,detail:string,action:string,created:number,finished:number,canCancel:boolean,
  recovery?:string,status:'waiting'|'working'|'failed'|'cancelled'|'conflict'|'done',progress:number,error:string,result?:any}
export type State={ready:boolean,revision:number,problem:string,paused:boolean,gameOn:boolean,jobs:Job[],options:string[]}
export type Page=Kind|'sharing'|'home'|'favorites'|'map'|'startup'|'schemes'|'history'|'backup'|'research'|'settings'|'pending'
export interface RenderParams{
  quality?:QualityChoice
  x:number;y:number;zoom:number;angle:number;fit:'cover'|'stretch'|'contain';matte:string;compensate:boolean;icon:boolean;
  start:number;end:number;fps:number;volume:number;audio:boolean;size:string;passthrough:boolean;frameGame?:boolean
}
export function buildLabel(v?:{platform?:string,buildid?:string|null,ea_version?:string|null}|null){
 if(!v)return ''
 const source=(!v.platform||v.platform==='unknown')?tr('未识别安装来源'):v.platform
 return [source,v.buildid&&('Build '+v.buildid),v.ea_version].filter(Boolean).join(' · ')
}
export const kindName={get plate(){return text('车牌','Plate')},get dashboard(){return tr('仪表盘')}, get loading(){return tr('赛事加载图')},get decal(){return tr('车辆贴图')},get video(){return tr('背景视频')},get extra(){return tr('辅助图标')}}
export const kindOne={get plate(){return text('车牌','Plate')},get dashboard(){return tr('仪表盘')}, get loading(){return tr('加载图')},get decal(){return tr('图案')},get video(){return tr('视频')},get extra(){return tr('图标')}}
export const versionName:Record<Variant,string>={get file(){return tr('文件')},get std(){return tr('普通')}, '4k':'4K'}
export const originName:Record<Origin,string>={get palette(){return text('同步独立色表','Sync alert palette')},get current(){return tr('当前使用')},get baseline(){return tr('接管前版本')},get history(){return tr('历史版本')},get draft(){return tr('待应用')},get stock(){return tr('清单对应版本')},get scheme(){return tr('方案版本')},get input(){return tr('导入素材')},get icons(){return tr('同步图标')}}
export const basisName:Record<string,string>={get game(){return tr('游戏内实测')},get structure(){return tr('文件引用')},get tutorial(){return tr('教程记录')},get visual(){return tr('画面识别')},get grid(){return tr('菜单定位')},get unidentified(){return tr('未识别')},get takeover(){return tr('接管时映射')}}
// A slot keeps its ID across replacements, folders, drafts and restores.
// Only the user's own annotation can give its current artwork a name.
export const numbered=(a:Asset)=>a.kind==='loading'||a.kind==='video'
export function title(a:Asset,_variant?:Variant){
 const personal=(english.value&&a.note.name_en)||a.note.name
 if(numbered(a))return personal||a.note.name_en||a.ref
 return personal||(english.value&&a.name_en)||a.name
}
export function subtitle(a:Asset){
 const value=a.note.name_en||(numbered(a)?'':a.name_en)
 return (english.value||numbered(a))&&value===title(a)?'':value
}
// Include a secondary ID only if the primary caption does not already show it.
export const secondaryRef=(a:Asset)=>numbered(a)&&title(a)===a.ref?'':a.ref
export const details=(...fields:string[])=>fields.filter(Boolean).join(' · ')
export const scenes=(a:Asset)=>a.note.scenes||a.scenes
export const files=(a:Asset)=>Object.values(a.files) as FileItem[]
export const fileOf=(a:Asset,variant?:Variant)=>(variant&&a.files[variant])||a.files.file||a.files['4k']||a.files.std!
export const spec=(f:Pick<FileItem,'key'|'variant'|'draft'|'draftRev'>,from:Origin='current',id?:string):RefSpec=>({
 key:f.key,variant:f.variant,from,id,
 ...(from==='draft'?{sha:f.draft?.sha256,draftRev:f.draftRev}:{})
})
export const schemeSpec=(f:FileItem,from:Origin):RefSpec=>({...spec(f,from),sha:from==='draft'?f.draft?.sha256:f.sha256})
export const prettyBytes=(num:number,digits=1)=>{
  if(!Number.isFinite(num))return '—'
  const level=Math.min(4,Math.floor(Math.log(Math.max(num,1))/Math.log(1024)))
  return (num/Math.pow(1024,level)).toFixed(Math.max(0,level?digits:0))+' '+['B','KB','MB','GB','TB'][level]
}
export const shortTime=(when:string)=>when?when.slice(0,16).replace('T',' '):'—'
export const clock=(seconds?:number,fraction=false)=>{
  const s=Math.max(0,Number(seconds)||0)
  return [Math.floor(s/60),Math.floor(s)%60].map(t=>String(t).padStart(2,'0')).join(':')+(fraction?'.'+String(Math.floor(s*10)%10):'')
}
export const videoSize=(v?:number)=>Math.round(v||0).toLocaleString('en-US')
export const dimensions=(i:Info)=>i.width?i.width+' × '+i.height:tr('未读出尺寸')
export const activeChange=(f:FileItem)=>f.error?tr('读取异常'):f.categoryIssue?tr('图标不可用'):f.external?tr('外部改动'):f.modified?tr('已修改'):f.categoryModified?tr('图标已修改'):f.baseline?tr('与接管前一致'):tr('尚未备份')
export const hasDraft=(a:Asset)=>files(a).some(f=>!!f.draft)
export const sameDraft=(f:FileItem)=>!!(f.draft&&f.draft.sha256===f.sha256&&(!f.draft.category||!!f.categoryFingerprint&&f.draft.categoryFingerprint===f.categoryFingerprint))
export const hasChange=(f:FileItem)=>!!(f.modified||f.categoryModified)
export const modified=(a:Asset)=>files(a).some(hasChange)
export const ownsSlot=(t:Transaction,key:string)=>!!t.context?.sources?.some(s=>s.from==='icons'&&s.owners?.includes(key))
export const onlyIcon=(t:Transaction,f:FileItem)=>ownsSlot(t,f.key)&&!t.items.some(x=>x.rel===f.rel)
export const fileLabel=(f:FileItem)=>f.variant==='file'?f.info.format||tr('文件'):versionName[f.variant]+tr(' 目录')
export const capitalize=(name:string)=>name?.toLowerCase().replace(/(^|\s)([a-z])/g,(_,a,b)=>a+b.toUpperCase())||'—'
