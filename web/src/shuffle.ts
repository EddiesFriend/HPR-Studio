// Shuffle whole rounds. Every photo is used once before reuse, and a short
// last round samples without replacement. Never draw again on UI re-renders.
export function distribute(inputs:number,targets:number,random= Math.random):number[]{
 if(!Number.isSafeInteger(inputs)||!Number.isSafeInteger(targets)||inputs<=0||targets<=0)return []
 const result:number[]=[]
 while(result.length<targets){
  const order=Array.from({length:inputs},(_,i)=>i)
  for(let n=0;n<inputs&&result.length<targets;n++){
   const k=n+Math.floor(random()*(inputs-n))
   ;[order[n],order[k]]=[order[k],order[n]]
   result.push(order[n])
  }
 }
 return result
}

type Criteria={scene:string,mode:string,faction:string,region:string}
export function inScope(e:Criteria,f:Criteria){
 return (!f.faction||e.faction.includes(f.faction))&&(!f.region||e.region===f.region)&&(!f.mode||e.mode===f.mode)&&(!f.scene||e.scene===f.scene)
}

// One physical loading image may serve several races, including races outside
// the requested scope. Count each entrance only once, even across shared files.
export function footprint<A,E extends {key:string}>(assets:A[],events:(a:A)=>E[],accept:(a:A,e:E)=>boolean,unlinked:(a:A)=>boolean){
 const included=new Set<string>(),affected=new Set<string>()
 const targets=assets.filter(a=>{
  const links=events(a)
  if(!links.length)return unlinked(a)
  const used=links.filter(e=>accept(a,e))
  if(!used.length)return false
  for(const e of used)included.add(e.key)
  for(const e of links)affected.add(e.key)
  return true
 })
 return {targets,matched:included.size,shared:affected.size-included.size}
}
