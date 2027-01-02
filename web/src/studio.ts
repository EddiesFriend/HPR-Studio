import {displayLibrary} from './display'
import {english,language,type Language,tr,text} from './locale'
import {ref,shallowRef,computed,reactive,nextTick} from 'vue'
import {api,delay,poster} from './api'
import {chooseFile} from './variants'
import {type State,type Kind,type Race,type Job,type Page,type Library,type Asset,type FileItem,type Variant,
 type Source,type Transaction,type Reference,type RefSpec,type Annotation,type Origin,files,fileOf,title,numbered,kindName,spec,schemeSpec} from './model'

const rawLibrary=shallowRef<Library>()
export const db=computed(()=>rawLibrary.value&&displayLibrary(rawLibrary.value))
export const session=shallowRef<State>({ready:false,revision:0,problem:'',paused:false,gameOn:false,jobs:[],options:[]})
export const activeJobs=computed(()=>session.value.jobs.filter(j=>!j.finished))
export const bootError=ref('')
export const nowPage=ref<Page>('home')
export const dashboardDirty=ref(false)
export const current=ref('')
export const variant=ref<Variant>('file')
export const assets=computed(()=>db.value?.assets||[])
export const index=computed(()=>new Map(assets.value.map(a=>[a.key,a])))
export const byPath=computed(()=>new Map(assets.value.flatMap(a=>files(a).map(f=>[f.rel,f] as const))))
export const item=computed(()=>index.value.get(current.value))
export const file=computed(()=>item.value?fileOf(item.value,variant.value):undefined)
export const raceIndex=computed(()=>new Map((db.value?.events||[]).map(r=>[r.key,r])))
const resolveRaces=(keys:string[])=>keys.map(id=>raceIndex.value.get(id)).filter(Boolean) as Race[]
// Personal mappings guide discovery, never remove file evidence from a preflight or overlay.
export const races=(a:Asset)=>resolveRaces(a.note.events??a.events)
export const fileRaces=(a:Asset)=>resolveRaces(a.events)
export const allRaces=(a:Asset)=>resolveRaces([...new Set([...a.events,...(a.note.events||[])])])
export const mapping=computed(()=>{
 const scan=db.value?.details.scan
 const m=scan?.mapping,o=scan?.overrides
 const fallback=m?.state==='fallback',shadow=!!o?.event_map
 const label=fallback?tr('接管时参考'):shadow?tr('基础文件引用'):tr('文件引用')
 const caution=fallback?tr('当前赛事资料未核对，以下为接管时的映射。实际影响范围待核对。'):
  shadow?tr('update 中有同名赛事资料。此处仅显示基础文件引用，游戏读取顺序待核对。'):
  o?.uncertain?tr('未能完整核对 update 目录，实际影响范围待核对。'):''
 const updated=m?.state==='refreshed'&&(m.changed_events||m.changed_loadings)?(m.changed_loadings?tr('重新核对后，')+m.changed_loadings+tr(' 个入口的加载图关联与接管时不同。',m.changed_loadings):tr('已根据本机文件更新赛事映射。')):''
 return {label,caution,updated,notice:caution||updated,
  guide:o?.layouts?tr('update 中有同名界面布局，遮挡区按接管时的布局估算。'):caution?tr('遮挡区按接管时的布局估算。'):''}
})
export const drafts=computed(()=>assets.value.flatMap(a=>files(a)).filter(f=>f.draft)
 .sort((a,b)=>(b.draft?.updated||'').localeCompare(a.draft?.updated||'')))
export const showInspector=ref(true),inspectorPage=ref<'main'|'links'|'evidence'|'versions'>('main')
export const preview=shallowRef<RefSpec>()
export const editor=shallowRef<{source:Source,targets:FileItem[]}>()
export type ImportGroup = {kind:'decal'|'loading'|'video',paths:string[],random?:boolean}
export const importGroup=shallowRef<ImportGroup>()
export const review=shallowRef<Reference>()
export const pendingReview=ref(false)
export const demandBackup=computed(()=>db.value?.details.backup?.mode==='demand')
export const backupBlock=computed(()=>{
 const d=db.value?.details
 if(!d)return ''
 if(d.blockReason)return d.blockReason
 if(d.interrupted.length)return tr('发现中断的写入，请先恢复')
 if(d.versionChanged||d.profilesChanged)return d.problems[0]||tr('备份或游戏版本需要检查')
 return ''
})
export const backupChoice=ref<'demand'|'full'>('demand')
export const backupPrompt=shallowRef<{game:string,label:string,items:RefSpec[]}>()
export const pendingBatch=shallowRef<string[]>()
export const annotated=ref('')
export const schemeItems=shallowRef<RefSpec[]>()
export const exportItems=shallowRef<RefSpec[]>()
export function startExport(items:RefSpec[]){
 if(!items.length||items.some(x=>!index.value.has(x.key)||x.key.startsWith('a')))return
 exportItems.value=items.map(x=>{
  const f=index.value.get(x.key)!.files[x.variant]
  const sha=x.sha||(x.from==='current'?f?.sha256:x.from==='draft'?f?.draft?.sha256:x.from==='baseline'?f?.baseline:undefined)
  return {...x,sha}
 })
}
export function exportFiles(files:FileItem[],from:Origin='current'){
 startExport(files.map(f=>spec(f,from)))
}
export function pageOwners(j:Transaction,rel:string){
 const page=byPath.value.get(rel)
 return (j.context?.sources?.find(x=>x.from==='icons'&&x.key===page?.key)?.owners||[])
  .map(k=>index.value.get(k)?.files.file).filter(Boolean) as FileItem[]
}
export function versionTargets(j:Transaction){
 const targets=new Map<string,FileItem>()
 for(const row of j.items){
  if(row.rel==='UI/UICONFIG.BNDL')continue
  const file=byPath.value.get(row.rel)
  if(!file)return []
  const group=file.key.startsWith('a')?pageOwners(j,row.rel):[file]
  if(!group.length)return []
  for(const f of group)targets.set(f.rel,f)
 }
 return [...targets.values()]
}
export const checked=ref<string[]>([])
export const editingBusy=ref(false),searchVisible=ref(false),tasksVisible=ref(false),jobFocus=ref('')
const defaultPreferences={compact:false,scale:1,mode:'grid',checker:'pattern',motion:true,
 theme:'amber',defaultMovie:'4k',qualityDisplay:'',recent:[] as string[]}
export const prefs=reactive({...defaultPreferences})
export const selectedRace=ref('')
export const notice=shallowRef<{message:string,level:'error'|'success'|'info',action?:string,click?:()=>void}>()
export const ask=shallowRef<{title:string,body:string,confirm:string,run:()=>void}>()
export const overlay=computed(()=>!!(radWelcome.value||backupPrompt.value||review.value||importGroup.value||schemeItems.value||exportItems.value||preview.value||annotated.value||ask.value||searchVisible.value))
let noticeId=0
export function notify(message:string,level:'error'|'success'|'info'='info',action?:string,click?:()=>void){
 const seq=++noticeId
 notice.value={message,level,action,click}
 window.setTimeout(()=>{if(noticeId===seq)notice.value=undefined},level==='error'||click?8400:4300)
}
export function fail(e:unknown){
 if((e as any)?.handled)return
 notify(e instanceof Error?e.message:String(e),'error')
}
export function confirmAction(name:string,body:string,confirm:string,run:()=>any){
 ask.value={title:name,body,confirm,run:()=>{ask.value=undefined;Promise.resolve().then(run).catch(fail)}}
}

let inRefresh:Promise<void>|undefined
let opened=false
export async function reload(){
 if(inRefresh)await inRefresh
 inRefresh=(async()=>{
   const lib=await api<Library>('library')
   const visible=preview.value
   if(visible){
    const f=lib.assets.find(a=>a.key===visible.key)?.files[visible.variant]
    const previous=index.value.get(visible.key)?.files[visible.variant]
    if(!f||visible.from==='draft'&&(!f.draft||f.draftRev!==visible.draftRev)
       ||visible.from==='current'&&f.sha256!==previous?.sha256
       ||visible.from==='baseline'&&f.baseline!==previous?.baseline){
     preview.value=undefined
     notify(tr('预览的版本已变化，请重新选择。'))
    }
   }
   rawLibrary.value=lib
   if(!opened){
    opened=true
    Object.assign(prefs,{...defaultPreferences,...lib.preferences})
    if(lib.details.interrupted.length)nowPage.value='backup'
   }
   bootError.value=''
 })()
 try {await inRefresh}finally{inRefresh=undefined}
}
const signals=new Set<string>()
let disconnected=false
export async function sync(){
 try{
  const state=await api<State>('state')
  session.value=state
  disconnected=false
  const bad=state.jobs.find(j=>j.action==='open'&&j.error)
  if(!state.ready)bootError.value=state.problem||bad?.error||''
  if(state.ready&&db.value?.revision!==state.revision&&!inRefresh)await reload()
  for(const j of state.jobs)if(j.action==='queue_apply'&&j.finished&&!signals.has(j.id)){
   signals.add(j.id)
   if(j.error&&j.recovery==='backup')notify(j.error,'error',tr('备份管理'),()=>navigate('backup'))
   else if(j.error)notify(j.error,'error',tr('检查队列'),()=>navigate('pending'))
   else notify(tr('退出后应用任务已结束'),'success',tr('查看记录'),()=>navigate('history'))
  }
 }catch(e){
  if(!db.value)bootError.value=tr('无法加载本地素材库 · ')+String(e)
  else if(!disconnected){notify(tr('本地服务连接中断，正在重试'),'error');disconnected=true}
 }finally{window.setTimeout(sync,activeJobs.value.length?370:1450)}
}
export async function cancelJob(id:string,quiet=false){
 if(!await api('cancel',{id})&&!quiet)notify(tr('该任务已完成或进入写入阶段，请稍候。'))
}
export async function run<T=any>(action:string,data:object={},opts:{focus?:boolean,refresh?:boolean,onId?:(s:string)=>void,onProgress?:(j:Job)=>void}={}):Promise<T>{
 const {job}=await api<{job:string}>(action,data)
 opts.onId?.(job)
 if(opts.focus)jobFocus.value=job
 let wait=70
 try{
  while(true){
   await delay(wait)
   const t=await api<Job>('job',{id:job})
   if(t.status==='cancelled')throw Object.assign(new Error(tr('已取消')),{handled:true})
   if(t.finished){
    if(t.error){
     const backup=t.recovery==='backup'||['backup','verify','recover'].includes(action)
     if(opts.refresh||backup)await reload()
     const needsBackup=backup||(['review','apply'].includes(action)&&(!db.value?.details.backup||!!backupBlock.value))
     // Inline errors in review and setup own their recovery controls.
     const inline=!!(review.value||backupPrompt.value)||(['backup','verify','recover'].includes(action)&&nowPage.value==='backup')
     if(!inline){
       if(needsBackup)notify(t.error,'error',tr('备份管理'),()=>navigate('backup'))
       else if(t.status==='conflict')notify(t.error,'error',tr('重新扫描'),()=>rescan())
     }
     throw Object.assign(new Error(t.error),{handled:needsBackup||t.status==='conflict',recovery:needsBackup?'backup':t.recovery,status:t.status})
    }
    if(opts.refresh)await reload()
    return t.result as T
   }
   opts.onProgress?.(t)
   wait=Math.min(wait+80,520)
  }
 }finally{if(jobFocus.value===job)jobFocus.value=''}
}
export async function rescan(deep=false){
 try{
   const r=await run('scan',{deep},{focus:true,refresh:true})
   const files=Number(r.files).toLocaleString()
   const checked=text('已检查 '+files+' 个文件，','Checked '+files+(r.files===1?' file. ':' files. '))
   const result=r.changed?text('发现 '+r.changed+' 个变动文件',r.changed+(r.changed===1?' file changed':' files changed')):text('未发现变动','No changes found')
   const errors=r.errors?text('，有 '+r.errors+' 个异常',' · '+r.errors+(r.errors===1?' error':' errors')):''
   notify(checked+result+errors,r.errors?'error':'success')
 }
 catch(e){fail(e)}
}
let prefTimer=0
export function preferences(patch:Partial<typeof prefs>){
 Object.assign(prefs,patch)
 clearTimeout(prefTimer)
 prefTimer=window.setTimeout(()=>api('pref',{...prefs}).catch(fail),185)
}
// Keep the directory, because two BIK files with the same number can have different subjects.
export const recentFiles=computed(()=>prefs.recent.flatMap(token=>{
 const [k,v]=token.split('.'),a=index.value.get(k)
 if(!a||(!v&&prefs.recent.some(x=>x.startsWith(k+'.'))))return []
 const file=v==='std'||v==='4k'?a.files[v]:fileOf(a,prefs.defaultMovie as Variant)
 return file?[{a,file}]:[]
}))
export function remember(f:Pick<FileItem,'key'|'variant'>){
 const token=f.variant==='file'?f.key:f.key+'.'+f.variant
 if(prefs.recent[0]===token)return
 preferences({recent:[token,...prefs.recent.filter(x=>x!==token&&x!==f.key)].slice(0,22)})
}
export async function saveNote(key:string,patch:Annotation){
 const note=await api<Annotation>('annotate',{key,patch})
 if(rawLibrary.value)rawLibrary.value={...rawLibrary.value,assets:rawLibrary.value.assets.map(a=>a.key===key?{...a,note}:a)}
}
export function favorite(a:Asset){saveNote(a.key,{favorite:!a.note.favorite}).catch(fail)}
export const resetFilters=ref(0)
export const focusTick=ref(0)
export const previousPage=ref<Page>('home')
export function selectAsset(a:Asset,v?:Variant,show=true){
 if(current.value!==a.key){inspectorPage.value='main';selectedRace.value=''}
 current.value=a.key
 variant.value=fileOf(a,v||(a.kind==='video'?prefs.defaultMovie as Variant:'file')).variant
 if(show)showInspector.value=true
}
export function navigate(page:Page,key?:string,v?:Variant,force=false){
 if(page==='dashboard'&&nowPage.value===page&&(key||'')===current.value){searchVisible.value=false;return}
 const go=()=>{
  if(nowPage.value!==page){previousPage.value=nowPage.value;clearFilters()}
  if(key)clearFilters()
  nowPage.value=page
  checked.value=[]
  editor.value=undefined;searchVisible.value=false;tasksVisible.value=false;preview.value=undefined
  if(key){
    const a=index.value.get(key)
    if(a){selectAsset(a,v);resetFilters.value++;focusTick.value++;remember(fileOf(a,variant.value))}
   }else if(page==='dashboard'||page==='plate'){
    current.value='';focusTick.value++
  }else if(['loading','video','decal','extra'].includes(page) && item.value?.kind!==page){
    current.value=''
  }
 }
 if((editor.value||dashboardDirty.value)&&!force)confirmAction(tr('离开编辑器？'),tr('当前构图尚未保存。已生成的待应用版本会保留。'),tr('离开'),go)
 else go()
}
export function openAsset(key:string,v?:Variant){
 const a=index.value.get(key)
 if(a)navigate(a.kind,key,v)
}
export function img(f:FileItem,width=480,from:Origin='current',extra:Record<string,string>={}){
 const sha=from==='draft'?f.draft?.sha256:from==='baseline'?f.baseline:from==='current'?f.sha256:undefined
 return poster(f.key,f.variant,sha||'',width,from,extra)
}
export function see(f:FileItem,from:Origin='current',id?:string){
 preview.value=spec(f,from,id);remember(f)
}
// A pasted inspector position must keep its number attached to the column,
// row or tab. A free-standing digit can match an unrelated file ID.
const compactPosition=(s:string)=>s.replace(/第\s*(\d{1,3})\s*(列|行|个标签)/g,'第$1$2')
export function searchTerms(q:string){
 return compactPosition(q.trim().toLowerCase().replaceAll('\\','/'))
  .replace(/^(?:[a-z]:|\/).*\/(?=(?:ui\/(?:movies(?:_4k)?|loading)|decallibrary)\/)/,'')
  .replace(/\b(column|row|tab)\s+(\d{1,3})\b/g,'$1$2').split(/\s+/).filter(Boolean)
}
const eventIndex=computed(()=>new Map((db.value?.events||[]).map(e=>[e.key,
 [e.name_en,e.name_zh,e.id,e.key,e.region,e.mode,e.mode_en,e.faction,e.scene,e.track,e.tier,e.tier_zh,...(e.weather||[]),...(e.road_ids||[])].join(' ').toLowerCase()])))
export function eventMatches(e:Race,terms:string[]){
 const text=eventIndex.value.get(e.key)||''
 return terms.every(t=>text.includes(t))
}
function resourceNumbers(f:FileItem){
 const {internal_ids,internal_id,resource_ids}=f.info
 const hex=internal_id?[internal_id]:Object.values(internal_ids||{})
 // Read-only CAT/ICO files enumerate a whole page. Index the specific
 // decimal D/M/I IDs on their editable TEX owner, not the aggregate list.
 const ids=resource_ids&&!Array.isArray(resource_ids)?Object.values(resource_ids):[]
 // The decal inspector prints little-endian bytes (57_2C_4D_49). Research
 // tables also use the integer (0x494D2C57). Loading IDs already use integers.
 const aliases=hex.filter(h=>typeof h==='string').flatMap(h=>h.includes('_')?
  ['0x'+h.replaceAll('_',''),'0x'+h.split('_').reverse().join('')]:['0x'+h])
 return [...ids,...aliases].join(' ')
}
// Search real events at entry level. A description of an old reference
// frame is not an alias for the current contents of the same slot.
const lookup=computed(()=>new Map(assets.value.map(a=>{
 const loading=a.kind==='loading'
 const scenes=loading?(a.note.scenes||[]).filter(s=>!a.scenes.includes(s)):(a.note.scenes??a.scenes)
 const m=a.meta
 const physical=files(a)
 const movies=a.kind==='video'?physical.map(f=>({variant:f.variant,text:f.rel.toLowerCase()})):undefined
 const names=numbered(a)?[a.note.name,a.note.name_en]:[title(a),a.name,a.name_en,a.note.name_en]
 const text=[...names,a.note.note,a.category,a.ref,...scenes,...(a.note.tags||[]),
  m.stem,m.tab_hint,m.category_en,m.folder,kindName[a.kind],...(movies?[]:physical.map(f=>f.rel+' '+JSON.stringify(f.info.internal_ids||f.info.internal_id||'')))].join(' ').toLowerCase()
 const resources=[m.cat_file&&'DECALLIBRARY/'+m.cat_file,m.column&&'第'+m.column+'列',m.row&&'第'+m.row+'行',
  m.column&&'column'+m.column,m.row&&'row'+m.row,m.category_id!=null&&'tab'+(m.category_id+1),
  ...physical.map(resourceNumbers)].join(' ').toLowerCase()
 return [a.key,{text:compactPosition(text),resources,movies}]
})))
export function matches(a:Asset,q:string|string[],accept?:(e:Race)=>boolean,v?:Variant,linked?:Race[]){
 const terms=typeof q==='string'?searchTerms(q):q
 const fields=lookup.value.get(a.key)
 // Do not let a one- or two-digit name fragment pick up every matching
 // character in the added icon numbers, positions and CAT archive names.
 const remaining=terms.filter(t=>!fields?.text.includes(t)&&!(t.length>=3&&fields?.resources.includes(t)))
 if(fields?.movies)return !accept&&fields.movies.some(r=>(!v||r.variant===v)&&remaining.every(t=>r.text.includes(t)))
 if(!remaining.length&&!accept)return true
 return a.kind==='loading'&&(linked??races(a)).some(e=>(!accept||accept(e))&&eventMatches(e,remaining))
}
export function searchFile(a:Asset,terms:string[],preferred:Variant,folder?:Variant,state='',edition=''){
 return chooseFile(a,state,edition,preferred,folder,terms.length?r=>matches(a,terms,undefined,r.variant):undefined)
}

type PickReply={action:string,id:string,path:string,paths:string[],cancelled:boolean,error:string}
const bridge=(window as any).chrome?.webview
const dialogs=new Map<string,(value:PickReply)=>void>()
export const maximized=ref(false),systemDpi=ref(96)
export const host=(action:string)=>bridge?.postMessage({action})
let serial=0
export function initHost(){
 bridge?.addEventListener('message',({data}:any)=>{
  if(data.action==='state'){maximized.value=data.maximized;systemDpi.value=data.dpi;return}
  if(data.id&&dialogs.has(data.id)){dialogs.get(data.id)!(data);dialogs.delete(data.id)}
 })
 host('state')
}
export async function choose(options:Record<string,any>,objects?:File[]){
 if(!bridge)throw new Error(tr('请用 HPR Studio 桌面程序选择文件。'))
 const id=String(++serial)
 return new Promise<string[]>((resolve,reject)=>{
   dialogs.set(id,res=>{if(res.error)reject(new Error(res.error));else resolve(res.cancelled?[]:res.paths||[res.path])})
   try{
    if(objects)bridge.postMessageWithAdditionalObjects({...options,id},objects)
    else bridge.postMessage({...options,id})
   }catch(e){dialogs.delete(id);reject(e)}
 })
}
export const changingLanguage=ref(false)
export async function setLanguage(value:Language){
 if(changingLanguage.value||language.value===value)return
 changingLanguage.value=true
 try{
  const [saved]=await choose({action:'language',title:value})
  if(saved!==value)throw new Error(english.value?'Could not save the language.':'未能保存语言设置。')
  language.value=value
  clearFilters()
  notice.value=undefined
 }catch(e){fail(e)}finally{changingLanguage.value=false}
}
export async function pick(label:string,filter:string){
 const paths=await choose({action:'pick',title:label,filter})
 return paths[0]||''
}
export async function folder(label:string){
 const paths=await choose({action:'folder',title:label})
 return paths[0]||''
}
export function reveal(path:string){return choose({action:'reveal',path}).catch(fail)}
export function connect(path=''){
 return (async()=>{
   if(!path)path=await folder(tr('选择含有 NFS11Remastered.exe 的游戏安装目录'))
   if(!path)return
   clearTimeout(prefTimer)
   opened=false
   await run('connect',{path},{refresh:true,focus:true})
   checked.value=[];current.value='';navigate('home',undefined,undefined,true)
   if(db.value?.details.interrupted.length)navigate('backup')
 })().catch(fail)
}
export const imageFilter=()=>tr('图片|*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tif;*.tiff;*.tga;*.gif;*.dds')
const movieFilter=()=>tr('视频|*.mp4;*.mov;*.mkv;*.avi;*.webm;*.m4v;*.wmv;*.mpg;*.mpeg;*.mts;*.ts;*.bik;*.bk2')
export async function importMany(kind:Kind,selected?:string[],random=false){
 if(editingBusy.value||kind==='extra'||kind==='plate'||kind==='dashboard')return
 editingBusy.value=true
 try{
  const paths=selected||await choose({action:'pick',multiple:true,title:tr('批量导入 · ')+kindName[kind],
   filter:kind==='video'?movieFilter():random?imageFilter():imageFilter().replace(tr('图片|'),tr('图片和资源包|'))+(kind==='decal'?';*.bin':';*.bndl')})
  if(!paths.length)return
  if(paths.length>128){notify(tr('一次可配对最多 128 份素材，请分批导入。'),'error');return}
  if(kind==='video'&&!await videoReady())return
  importGroup.value={kind,paths,random}
 }catch(e){fail(e)}finally{editingBusy.value=false}
}
export async function dropped(event:DragEvent){
 const dropped=Array.from(event.dataTransfer?.files||[])
 if(!dropped.length)return
 if(dropped.length>128){notify(tr('一次最多可拖入 128 份素材，请分批选择。'));return}
 if(!file.value||!['decal','loading','video','favorites'].includes(nowPage.value)){notify(tr('请先在素材库中选中一个可编辑的位置。'));return}
 const kind=item.value?.kind,f=file.value
 const paths=await choose({action:'drop',x:event.clientX,y:event.clientY},dropped)
 if(paths.length!==dropped.length){notify(tr('部分文件无法读取。请使用本地图片、资源包或视频文件。'),'error');return}
 if(paths.length>1&&kind){await importMany(kind,paths);return}
 if(paths[0])await edit(f,paths[0])
}
export async function edit(f:FileItem,path='',targets?:FileItem[]){
 if(editingBusy.value)return
 const a=index.value.get(f.key)!
 if(a.kind==='dashboard'||a.kind==='plate'){openAsset(a.key);return}
 if(a.kind==='extra'||f.error){notify(tr('当前资源仅可查看，请检查文件状态。'));return}
 const selection=checked.value.map(k=>index.value.get(k)).filter(Boolean) as Asset[]
 if(!targets)targets=checked.value.includes(f.key)?selection.map(x=>fileOf(x,x.key===f.key?f.variant:undefined)):[f]
 if(!targets.length||targets.some(v=>v.error||v.key[0]!==a.key[0])){notify(tr('请仅选择同一类型的可编辑素材。'));return}
 if(targets.length>1&&a.kind==='video'){notify(tr('每次编辑一个视频编号，可同步转换普通和 4K 两版。'));return}
 editingBusy.value=true
 try{
  if(!path)path=await pick(tr('导入到「')+title(a,f.variant)+tr('」'),a.kind==='video'?movieFilter():imageFilter()+(a.kind==='decal'?tr('|已有贴图包|*.bin'):tr('|已有加载图包|*.bndl')))
  if(!path)return
  const kind=a.kind==='video'?'video':/\.bin$/i.test(path)?'decal':/\.bndl$/i.test(path)?'loading':'picture'
  if(kind==='video'&&!await videoReady())return
  const source=await run<Source>('import',{path,kind},{focus:true})
  editor.value={source,targets:[f,...targets.filter(v=>v.rel!==f.rel)]}
  preview.value=undefined;remember(f)
 }catch(e){fail(e)}finally{editingBusy.value=false}
}
export async function checkChanges(items:RefSpec[],label:string){
 if(pendingReview.value||backupPrompt.value||review.value||!items.length||!db.value)return
 const game=db.value.details.game
 if(!db.value.details.backup||backupBlock.value){
  // Freeze exactly what the user selected, including every draft revision.
  // Setup only returns to review. Writing still requires a separate approval.
  backupPrompt.value={items:items.map(item=>({...item})),label,game}
  return
 }
 pendingReview.value=true
 try{
  review.value=await run<Reference>('review',{items,label},{focus:true})
 }catch(e){fail(e)}finally{pendingReview.value=false}
}
export function regenerate(targets:FileItem[]){
 const items=targets.map(f=>({key:f.key,variant:f.variant,sha:f.sha256,draftRev:f.draftRev??null,rebuild:true}))
 const pending=targets.filter(f=>f.draft).length
 confirmAction(tr('更新 ')+targets.length+tr(' 个图案的图标？',targets.length),tr('根据当前游戏里的颜色和控制图，重新生成 128 × 128 缩略图，并同步到选择页。保留原颜色和遮罩数据。')+(pending?tr('\n这会替换 ')+pending+tr(' 个尚未应用的草稿。',pending):'')+tr('\n先生成待用版本，核对后再应用。'),tr('生成图标'),async()=>{
  try{
   await run('stage',{items},{focus:true,refresh:true})
   notify(tr('图标已准备好。应用前请核对变化。'),'success',tr('查看待应用'),()=>navigate('pending'))
  }catch(e){fail(e)}
 })
}
export function applyDrafts(targets:FileItem[]){
 return checkChanges(targets.map(f=>spec(f,'draft')),targets.length===1?tr('应用 · ')+title(index.value.get(targets[0].key)!,targets[0].variant):tr('批量应用 ')+targets.length+tr(' 份素材',targets.length))
}
export function hideDraft(targets:FileItem[]){
 confirmAction(tr('移出待应用列表？'),tr('移出的素材将不再待用。当前游戏、已有方案和历史记录不受影响。'),tr('移出'),async()=>{
  await api('discard',{items:targets.map(f=>({...spec(f,'draft'),sha:f.draft?.sha256}))});await reload()
 })
}
export function pinScheme(items:FileItem[],from:Origin='draft'){
 schemeItems.value=items.map(f=>schemeSpec(f,from))
}


export const galleryKeys=shallowRef<string[]>([])
export const galleryVersions=shallowRef(new Map<string,Variant>())
export const filters=reactive({query:'',category:'',state:'',faction:'',mode:'',region:'',scene:'',sort:'default',edition:'',kind:''})
export function clearFilters(){
 Object.assign(filters,{query:'',category:'',state:'',faction:'',mode:'',region:'',scene:'',sort:'default',edition:'',kind:''})
 checked.value=[]
}
export function filteredPage(page:Page,settings:Partial<typeof filters>){
 clearFilters()
 navigate(page)
 Object.assign(filters,settings)
}
export function advance(step:number){
 const keys=galleryKeys.value
 const a=index.value.get(keys[(keys.indexOf(current.value)+step+keys.length)%keys.length])
 if(a){selectAsset(a,galleryVersions.value.get(a.key),showInspector.value);focusTick.value++}
}


export function videoSettings(){
 navigate('settings')
 nextTick(()=>document.querySelector<HTMLElement>('[data-video-tools]')?.scrollIntoView({block:'center'}))
}
export const configuring=ref(false)
export const radWelcome=shallowRef<{finish:(ok:boolean)=>void}>()
export const radProblem=ref('')
export const radJob=ref('')
export const radProgress=computed(()=>session.value.jobs.find(j=>j.id===radJob.value&&!j.finished))

async function introduceRad(){
 if(radWelcome.value||configuring.value)return false
 radProblem.value=''
 return new Promise<boolean>(finish=>{radWelcome.value={finish}})
}
export function dismissRad(ready=false){
 if(configuring.value)return
 const pending=radWelcome.value
 radWelcome.value=undefined
 pending?.finish(ready)
}

// Only an explicit video import consumes the one-time prompt. Browsing the
// library, thumbnail generation and cancelled file pickers never request it.
async function videoReady(){
 if(db.value?.rad)return true
 if(await api<boolean>('rad_intro'))return introduceRad()
 if(db.value?.rad)return true
 notify(text('视频转换尚未启用。可在设置中配置 RAD Video Tools。','Video conversion is off. Set up RAD Video Tools in Settings.'),'info',tr('去配置'),videoSettings)
 return false
}

export async function radSetup(automatic=true){
 if(configuring.value)return
 const welcome=radWelcome.value
 let ready=false
 configuring.value=true
 radProblem.value=''
 try{
  const path=automatic?'':await pick(text('选择 radvideo64.exe 或官方 RADTools.exe','Choose radvideo64.exe or the official RADTools.exe'),'RAD Video Tools|radvideo64.exe;RADTools.exe')
  if(!automatic&&!path)return
  await run('rad',{path,configure:automatic},{focus:true,refresh:true,onId:id=>radJob.value=id})
  ready=!!db.value?.rad
  if(ready)notify(tr('本地 RAD Video Tools 已通过核对'),'success')
 }catch(e){
  if(welcome)radProblem.value=e instanceof Error?e.message:String(e)
  else fail(e)
 }finally{
  configuring.value=false
  radJob.value=''
  if(ready&&welcome)dismissRad(true)
 }
}
