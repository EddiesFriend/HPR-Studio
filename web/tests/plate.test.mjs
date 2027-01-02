import assert from 'node:assert/strict'
import {test} from 'node:test'
import {templates,plateDefault,expandPlate,randomNumber,plateText,wideKeys,wideModels} from '../src/plateTemplates.ts'

test('original plate library, edit ranges and serializable text',()=>{
 assert.deepEqual(Object.fromEntries(['US','CN','JP','NFS','Studio'].map(section=>
  [section,templates.filter(t=>t.section===section).length])),{US:10,CN:5,JP:11,NFS:11,Studio:7})
 assert.equal(new Set(templates.map(t=>t.id)).size,44)
 for(const template of templates){
  const a=plateDefault(template.id)
  assert.deepEqual(expandPlate({template:template.id,number:a.number,...(a.mount?{mount:a.mount}:{})}),a)
  assert(a.number.length<=14&&a.number.length>0)
  for(const value of [a.number,a.kana,a.series,a.header,a.footer]){
   assert(plateText.test(value),template.id+' / '+value)
  }
  assert(a.header.length<=28&&a.footer.length<=28)
  for(const k of ['ink','accent','trim','strokeInk','paper'])assert.match(a[k],/^#[0-9A-Fa-f]{6}$/)
  a.number='TEST'
  assert.notEqual(plateDefault(template.id).number,'TEST')
 }
 assert.throws(()=>plateDefault('../../x'))
 assert(!plateText.test('file:///unknown'))
})

test('regional random formats stay editable and honour local patterns',()=>{
 for(let i=0;i<20;i++){
  for(const t of templates){
   const o=plateDefault(t.id),n=randomNumber(o)
   assert(plateText.test(n))
   assert(n.length<=14&&n.length>0)
   if(t.section==='JP')assert.match(n,/^[0-9]{2}-[0-9]{2}$/)
   if(t.section==='CN')assert.equal(n[0],o.number[0])
   if(t.id==='cn-green')assert.match(n,/^[\u4e00-\u9fff][A-Z]·[DF][0-9]{5}$/)
   if(t.id==='cn-heavy')assert.match(n,/^[\u4e00-\u9fff][A-Z]·[0-9]{5}[DF]$/)
  }
 }
})

test('model aliases are stable keys, separate from the two shared plates',()=>{
 assert.deepEqual(wideKeys,Array.from({length:16},(_,i)=>'p'+(i+2)))
 assert.equal(new Set(wideModels.map(m=>m.id)).size,16)
 assert.equal(wideModels.find(m=>m.key==='p6').id,'1111341')
 assert.equal(wideModels.find(m=>m.key==='p10').id,'1111618')
})

import {platePlacement,modelRatio,plateSize} from '../src/plateFit.ts'

test('the original 1.3.2 recipe still resolves to the original typography',()=>{
 assert(!templates.some(t=>t.id==='cn-night'))
 const night=expandPlate({template:'cn-night',number:'京A·F0236'})
 assert.equal(night.face,'race')
 assert.equal(night.mount,undefined)
 const old=expandPlate({template:'cn-blue',number:'京A·F0236'})
 assert.equal(old.paper,'#1547AB')
 assert.equal(old.gap,6)
 assert.equal(old.face,'road')
 assert.equal(plateDefault('cn-blue').face,'regional')
 assert.equal(plateDefault('studio-solid').mount,undefined)
 assert.equal(expandPlate({template:'us-ca',number:'7SUN452'}).footer,'GOLDEN COAST')
})

test('whole-plate fit after mesh projection, including rear and dual plate models',()=>{
 for(const template of templates){
  const o=plateDefault(template.id)
  if(!o.mount){assert(['Studio','NFS'].includes(template.section));continue}
  assert.equal(o.mount,'actual')
  const [sw,sh]=plateSize(o.template)
  for(const key of ['p1',...wideKeys]){
   const width=key==='p1'?512:1024
   const {x,y,w,h}=platePlacement(o,key)
   assert(x>=0&&y>=0)
   assert(Math.abs(w+x*2-width)<.001&&Math.abs(h+y*2-256)<.001)
   assert(Math.abs(w/h*modelRatio(key)*256/width-sw/sh)<.001)
   const custom=platePlacement({...o,mount:'custom',mountZoom:50,mountX:10},key)
   assert(Math.abs(custom.w-w*.5)<.001&&custom.x>x)
   const fill=platePlacement({...o,mount:'fill'},key)
   assert(fill.w>=w-.001&&fill.h>=h-.001)
  }
 }
 assert.deepEqual(plateSize('cn-blue'),[440,140])
 for(const id of ['cn-blue','cn-green','cn-heavy','cn-yellow']){
  assert.equal(platePlacement(plateDefault(id),'p1').x,4)
 }
 assert.deepEqual(plateSize('cn-heavy'),[480,140])
 assert.deepEqual(plateSize('cn-yellow-double'),[440,220])
 assert.equal(modelRatio('p6'),modelRatio('p10'))
 assert.notEqual(modelRatio('p5'),modelRatio('p6'))
})
