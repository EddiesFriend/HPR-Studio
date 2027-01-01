import assert from 'node:assert/strict'
import {test} from 'node:test'
import {distribute,footprint,inScope} from '../src/shuffle.ts'

test('empty scopes never produce an assignment',()=>{
 assert.deepEqual(distribute(0,111),[])
 assert.deepEqual(distribute(5,0),[])
})
test('balanced reuse, exact fits and subsets without duplicate picks',()=>{
 let seed=19
 const random=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296)
 for(let photos=1;photos<=128;photos++)for(let n=1;n<=111;n++){
  const plan=distribute(photos,n,random)
  const counts=new Array(photos).fill(0)
  assert.equal(plan.length,n)
  for(const id of plan){assert.ok(id>=0&&id<photos);counts[id]++}
  assert.ok(Math.max(...counts)-Math.min(...counts)<=1)
  for(let k=0;k<n;k+=photos)assert.equal(new Set(plan.slice(k,k+photos)).size,Math.min(n-k,photos))
 }
 assert.deepEqual(distribute(5,2,()=>0.999),[4,0])
})
test('one event must satisfy all criteria, including shared factions',()=>{
 const scope={scene:'MP',mode:'MW',faction:'Cop',region:''}
 const event=(key,scene='MP',mode='MW',faction='Racer / Cop')=>({key,scene,mode,faction,region:'A'})
 const one=event('a'),two=event('b'),other=event('c','Career'),another=event('d','MP','Race')
 const files=[[one,two,other],[other,another],[event('e','MP','MW','Racer')],[two,other,another],[]]
 const impact=footprint(files,a=>a,(_,e)=>inScope(e,scope),()=>false)
 assert.deepEqual(impact,{targets:[files[0],files[3]],matched:2,shared:2})
 assert.equal(footprint(files,a=>a,()=>true,()=>true).targets.length,files.length)
 assert.equal(inScope(one,{...scope,region:'B'}),false)
})

