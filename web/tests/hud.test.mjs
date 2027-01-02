import test from 'node:test'
import assert from 'node:assert/strict'
import {boxes,hitHud,regionOf,isolated,hudSize,isText} from '../src/hudScene.ts'

test('scene anchors scale with the game viewport instead of the editor',()=>{
 for(const [w,h] of [[1280,720],[2560,1440],[3440,1440],[1024,768]]){
   const l={scene:[81,44,w,h]},k=h/720
   const hit=(x,y,cop=false,mode='pursuit')=>hitHud(l,81+x*k,44+y*k,{cop},mode)
   assert.equal(hit(w/k/2,65),'hudChase')
   assert.equal(hit(w/k/2,65,false,'time'),'hudMirror')
   assert.equal(hit(120,51),'hudBountyText')
   assert.equal(hit(w/k-85,166),'hudSpeedwall')
   assert.equal(hit(154,490,true),'hudCopArrow')
   assert.equal(hit(160,490),'hudArrow')
   assert.equal(hit(152,584),'hudWeaponText')
   assert.equal(hit(152,602),'hudWeaponNumber')
   assert.equal(hit(152,602,false,'race'),undefined)
   assert.equal(hit(127,622),'hudWeapon')
   assert.equal(hit(w/k/2,350),undefined)
 }
})

test('isolated component and full HUD use one coordinate system',()=>{
 for(const region of ['weapon','map','left','right','mirror']){
   const l=isolated(400,300,region,1.5,11,17)
   const [x,y,w,h]=boxes(1280)[region]
   assert.ok(Math.abs(l.x+(x+w/2)*l.scale-211)<1e-8)
   assert.ok(Math.abs(l.y+(y+h/2)*l.scale-167)<1e-8)
   const selected=hitHud(l,211,167,{cop:false},'pursuit',region)
   assert.equal(regionOf(selected),region)
 }
 assert.equal(isText('hudWeaponNumber'),true)
 assert.equal(isText('hudWeaponTrim'),false)
 assert.equal(regionOf('speed'),'dial')
 assert.deepEqual(hudSize('hudWeapon'),[175,92])
})


import {weaponSlots,isWeaponArt,iconsEnabled} from '../src/hudScene.ts'
import {freshLayers,serialize,withStyles,resolvedStyles} from '../src/dashboard.ts'

test('equipment click targets, display size and shared icons',()=>{
 const scene={scene:[0,0,1280,720]}
 for(const cop of [false,true]){
   const keys=weaponSlots(cop)
   assert.deepEqual(keys,cop?['hudHeli','hudEMP','hudSpike','hudBlock']:['hudTurbo','hudEMP','hudSpike','hudJammer'])
   for(const [i,[x,y]] of [[152,584],[96,608],[152,651],[210,608]].entries()){
     assert.equal(hitHud(scene,x,y,{cop},'pursuit',undefined,true),keys[i])
     assert.equal(hitHud(scene,x,y,{cop},'pursuit'), 'hudWeaponText')
     assert.equal(regionOf(keys[i]),'weapon')
     assert.equal(isWeaponArt(keys[i]),true)
     assert.deepEqual(hudSize(keys[i]),[27,18])
   }
 }
 assert.equal(iconsEnabled('stock'),false)
 assert.equal(iconsEnabled(undefined),false)
 assert.equal(iconsEnabled('#000000'),true)
})

test('icon settings and original custom artwork survive an editable round trip',()=>{
 const layers=freshLayers(['hudWeaponText','hudEMP'])
 layers.hudWeaponText.hud={icons:'#32E9D1',color:'#FFFFFF'}
 layers.hudEMP.source=9
 layers.hudEMP.angle=8
 const d=serialize(layers,{9:'art:example',10:'unused'})
 assert.deepEqual(d.sources,{9:'art:example'})
 const replay=withStyles(d.layers,d.styles)
 assert.equal(replay.hudEMP.angle,8)
 assert.equal(resolvedStyles({hudWeaponText:{icons:'stock'}},{},replay).hudWeaponText.icons,'#32E9D1')
})
