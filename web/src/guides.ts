import {tr} from './locale'
import {computed,ref,type Ref} from 'vue'
import {db,allRaces} from './studio'
import type {Asset,GuideLayout} from './model'

// These paths only feed the vector overlay. They never enter the render request.
export function useGuides(target:Readonly<Ref<Asset>>){
 const pick=ref('')
 const choices=computed(()=>{
  const spec=db.value?.guides
  if(!spec||spec.schema!==1||!spec.events||!spec.layouts||target.value?.kind!=='loading')return []
  const keys=new Set(allRaces(target.value).map(e=>spec.events[e.key]))
  return [...keys].filter(id=>id&&Array.isArray(spec.layouts[id]?.areas))
   .sort((a,b)=>Number(b==='1244670')-Number(a==='1244670')||a.localeCompare(b))
   .flatMap(value=>{
    const row=spec.layouts[value]
    const items=[{value,label:row.name}]
    if(row.speedwall?.length)items.push({value:value+'-wall',label:tr('生涯 · Speedwall')})
    return items
   })
 })
 const id=computed({
  get(){return choices.value.find(x=>x.value===pick.value)?.value||choices.value[0]?.value||''},
  set(value:string){pick.value=value}
 })
 const layout=computed<GuideLayout|undefined>(()=>{
  const [key,suffix]=id.value.split('-')
  const row=db.value?.guides?.layouts?.[key]
  return suffix==='wall'&&row?.speedwall?{...row,name:tr('生涯 · Speedwall'),areas:row.speedwall}:row
 })
 return {layout,choices,id}
}
