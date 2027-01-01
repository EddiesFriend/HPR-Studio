import {engineEnglish} from './engineEnglish'
import {resourceEnglish} from './resourceEnglish'
import {uiEnglish} from './uiEnglish'
import {english} from './locale'
import {numbered,type Asset,type Job,type Reference,type Library,type State} from './model'

export function message(s:string):string{
 return english.value&&s?engineEnglish(s):s
}
const captions:Record<string,string>={...uiEnglish,...resourceEnglish,'分类图标':'Picker icons','编辑器控件':'Editor controls'}
const caption=(s:string):string=>Object.hasOwn(captions,s)?captions[s]:s
// Old single-target actions included the sample's visual description.
// Match it to the exact file. Never rewrite a preset title or user note.
const targetActions=new Set(['应用','恢复已损坏的素材','恢复接管前版本','恢复清单对应版本','恢复历史版本']
 .flatMap(s=>[s+' · ',caption(s)+' · ',engineEnglish(s+' · ')]))
function actionLabel(label:string,items:{rel:string}[],byPath:Map<string,Asset>){
 if(items.length!==1)return label
 const a=byPath.get(items[0].rel)
 if(!a)return label
 const candidates=[a.name,a.name_en,caption(a.name)]
 for(const variant of Object.values(a.meta.variant_names||{}) as {name:string,name_en:string}[]){
  candidates.push(variant.name,variant.name_en)
 }
 for(const old of candidates){
  if(!old||old===a.note.name||old===a.note.name_en||!label.endsWith(' · '+old))continue
  const prefix=label.slice(0,-old.length)
  const action=prefix.replace(/^(?:(?:恢复修改前版本|Restore previous version|Undo changes) · )+/,'')
  if(targetActions.has(action))return prefix+a.ref
 }
 return label
}
const queueTitles=new Map<string,string>()

function localizePlan(plan:Reference){
 plan.label=message(plan.label)
 if(plan.error)plan.error=message(plan.error)
 for(const row of plan.items){
  row.instruction=message(row.instruction)
  if(row.from==='icons')row.name=message(row.name)
 }
}
// Called on fresh network responses only. Restrict translation to program messages.
// User text, hashes, paths, identity fields and the persisted index are never rewritten.
export function localizeResponse(action:string,data:any){
 if(!data)return
 if(action==='state'){
  const state=data as State
  state.problem=message(state.problem)
  state.jobs.forEach(localizeJob)
 }else if(action==='job')localizeJob(data)
 else if(english.value&&action==='support'){
  for(const row of Object.values(data) as any[]){
   if(row.name)row.name=caption(row.name)
   if(row.pool)row.pool=caption(row.pool)
  }
 }
}
let builtInNames=new Map<string,string>()
function localizeJob(job:Job){
 job.title=message(queueTitles.get(job.title)||job.title)
 if(!english.value)return
 const prefix='复核确认过的目标 · '
 const target=job.detail?.startsWith(prefix)&&builtInNames.get(job.detail.slice(prefix.length))
 job.detail=target?'Rechecking approved target · '+target:message(job.detail)
 job.error=message(job.error)
 const v=job.result
 if(!v)return
 if(job.action==='review')localizePlan(v)
 if(job.action==='gather')for(const row of v)if(row.error)row.error=message(row.error)
 if(job.action==='apply'&&v.instructions)v.instructions=v.instructions.map(message)
 if(job.action==='export'&&v.notes)v.notes=v.notes.map(message)
}

// Rebuild the display copy on an explicit language change or a new library revision.
// The original data remains available when switching back, without rescanning the disk.
export function displayLibrary(raw:Library):Library{
 const lib=english.value?structuredClone(raw):{
  ...raw,assets:raw.assets.map(a=>numbered(a)?{...a}:a),queue:structuredClone(raw.queue),
  details:{...raw.details,history:raw.details.history.map(t=>({...t}))}
 }
 const byPath=new Map<string,Asset>()
 for(const a of raw.assets)if(numbered(a)){
  for(const f of Object.values(a.files))if(f)byPath.set(f.rel,a)
 }
 for(const a of lib.assets)if(numbered(a)){
  a.name=a.ref
  a.name_en=''
  a.notes=a.notes.filter(n=>!n.startsWith('参考样本 · '))
 }
 queueTitles.clear()
 for(const plan of lib.queue){
  const label=actionLabel(plan.label,plan.items,byPath)
  if(plan.label!==label)queueTitles.set('退出后应用 · '+plan.label,'退出后应用 · '+label)
  plan.label=label
  for(const row of plan.items)row.name=byPath.get(row.rel)?.ref||row.name
 }
 for(const txn of lib.details.history)txn.label=actionLabel(txn.label,txn.items,byPath)
 if(!english.value)return lib
 builtInNames=new Map(raw.assets.filter(a=>!numbered(a)).map(a=>[a.name,a.name_en||caption(a.name)]))
 for(const a of lib.assets){
  a.category=a.meta.category_en||caption(a.category)
  if(a.meta.tab_hint)a.meta.tab_hint=caption(a.meta.tab_hint)
  if(a.kind==='extra')a.name=caption(a.name)
  a.scenes=a.scenes.map(caption)
  a.evidence=a.evidence.map(caption)
  a.notes=a.notes.map(caption)
  for(const o of [a.observation,a.historicalObservation])if(o?.summary)o.summary=caption(o.summary)
  for(const file of Object.values(a.files)){
   if(!file)continue
   file.instruction=message(file.instruction)
   if(file.error)file.error=message(file.error)
   if(file.categoryIssue)file.categoryIssue=message(file.categoryIssue)
   if(file.draft?.origin==='rebuild')file.draft.name=message(file.draft.name)
  }
 }
 for(const e of lib.events){
  for(const k of ['scene','mode','faction'] as const)e[k]=caption(e[k])
  e.tier_zh=e.tier
  if(e.weather)e.weather=e.weather.map(caption)
 }
 for(const g of Object.values(lib.guides?.layouts||{})){
  g.name=caption(g.name)
  for(const area of [...g.areas,...(g.speedwall||[])])area.name=caption(area.name)
 }
 for(const f of Object.values(lib.framing||{}))f.description=caption(f.description)
 if(lib.startup?.notes)lib.startup.notes=lib.startup.notes.map(caption)
 lib.queue.forEach(localizePlan)
 for(const preset of lib.schemes)for(const draft of Object.values(preset.items)){
  if(draft.origin==='rebuild')draft.name=message(draft.name)
 }
 if(lib.stock?.reason)lib.stock.reason=message(lib.stock.reason)
 const d=lib.details
 d.problems=d.problems.map(message)
 if(d.blockReason)d.blockReason=message(d.blockReason)
 if(Array.isArray(d.verified?.errors))d.verified.errors=d.verified.errors.map(message)
 for(const txn of d.history){
  txn.label=message(txn.label)
  if(txn.error)txn.error=message(txn.error)
  if(txn.errors)txn.errors=txn.errors.map(message)
 }
 const scan=d.scan
 if(scan?.mapping?.summary)scan.mapping.summary=message(scan.mapping.summary)
 if(scan?.mapping?.error)scan.mapping.error=message(scan.mapping.error)
 if(scan?.overrides?.warnings)scan.overrides.warnings=scan.overrides.warnings.map(message)
 return lib
}
