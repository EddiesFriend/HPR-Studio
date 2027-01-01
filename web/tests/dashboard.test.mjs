import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {test} from 'node:test'

registerHooks({resolve(specifier,ctx,next){
 if(ctx.parentURL?.endsWith('.ts')&&specifier.startsWith('./')&&!specifier.endsWith('.ts')){
   return next(specifier+'.ts',ctx)
 }
 return next(specifier,ctx)
}})
const {acceleration,copScene,freshLayers,hasEffect,hex,hexInput,imageBox,resetLayer,removeImage,rgb,serialize,snapshot}=await import('../src/dashboard.ts')
const {asStage,dials,palette,separateInk,themes}=await import('../src/dashboardPaint.ts')
const {artMovement,barAngle,degree,dimensions,partAt,redlineAngle,tachAngle}=await import('../src/dashboardScene.ts')

test('per-component recovery is separate from edited pixels and inactive images',()=>{
 const layers=freshLayers(['face','needle','bottle','numbers'])
 layers.face.source=1
 layers.face.off=true
 layers.needle.restore=true
 layers.bottle.restore=true
 layers.bottle.opacity=67
 layers.numbers.typeface='technical'
 const parts={bottle:{toDataURL:()=> 'B'},numbers:{toDataURL:()=> 'N'}}
 assert.deepEqual(asStage(layers,parts),{images:{bottle:'B',numbers:'N'},restore:['needle']})
 assert.equal(hasEffect(layers.face),false)
 assert.equal(hasEffect(layers.needle),false)
})
test('history snapshots and design saves do not retain unused artwork or paths',()=>{
 const layers=freshLayers(dials)
 Object.assign(layers.face,{source:3,zoom:154,angle:76,flipX:true})
 const past=snapshot(layers)
 const saved=serialize(layers,{3:'active',4:'old'})
 removeImage(layers.face)
 assert.deepEqual(layers.face,resetLayer())
 assert.equal(past.face.zoom,154)
 assert.deepEqual(saved,{version:1,layers:past,sources:{3:'active'}})
 assert.throws(()=>serialize(past,{}))
})
test('recolouring keeps the dark matte separate and preserves original stroke coverage',()=>{
 const lines=new Uint8ClampedArray([0,0,0,110, 12,7,11,91, 215,210,205,197, 1,17,101,76, 0,0,0,0])
 const backing=new Uint8ClampedArray(lines.length)
 separateInk(lines,backing,'#E83260',false)
 assert.deepEqual([...backing.slice(0,8)],[0,0,0,110,12,7,11,91])
 assert.deepEqual([...lines.slice(8,16)],[232,50,96,197,232,50,96,76])
 assert.ok(lines[3]===0&&lines[7]===0&&lines[19]===0)
 assert.ok(backing[11]===0&&backing[15]===0&&backing[19]===0)
 separateInk(lines,backing,'',true)
 assert.ok(lines[11]===0&&lines[15]===0)
 assert.ok(backing[11]===110&&backing[15]===110)
})
test('themes preserve custom images, placement, needle, and independent tints',()=>{
 const layers=freshLayers([...dials,'needle'])
 layers.face.source=22
 layers.face.angle=-75
 layers.needle.tint='#C0394A'
 const before=snapshot(layers)
 for(const theme of themes){
   palette(layers,theme.colors)
   assert.deepEqual(layers.face,before.face)
   assert.deepEqual(layers.needle,before.needle)
   assert.equal(layers.outer.tint,theme.colors[0])
   assert.equal(layers.numbers.tint,theme.colors[2])
 }
})
test('image placement preserves aspect unless stretch was explicitly chosen',()=>{
 const l=resetLayer()
 assert.deepEqual(imageBox(l,600,400,1000,500),{x:300,y:200,width:800,height:400})
 l.fit='contain'
 assert.deepEqual(imageBox(l,600,400,1000,500),{x:300,y:200,width:600,height:300})
 Object.assign(l,{fit:'stretch',zoom:125,x:-5,y:25})
 assert.deepEqual(imageBox(l,600,400,1000,500),{x:270,y:300,width:750,height:500})
})
test('RGB and HEX controls roundtrip, clamp channels and reject malformed edits',()=>{
 assert.equal(hexInput('#af0'),'#AAFF00')
 assert.equal(hexInput('aaff00'),'#AAFF00')
 assert.equal(hexInput('#afg'),'')
 assert.equal(hex(rgb('#2EBA77')),'#2EBA77')
 assert.equal(hex([-5,30,300]),'#001EFF')
})
test('role-specific previews default to their own observed team colour',()=>{
 assert.deepEqual(Array.from({length:15},(_,i)=>'h'+(i+1)).filter(copScene),['h2','h4','h6','h13','h15'])
})
test('runtime transfer curves use the measured endpoints, clamping out of range',()=>{
 const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-9)
 near(tachAngle(-50),degree(-112.3))
 near(tachAngle(9500),degree(124.8))
 near(tachAngle(11500),degree(124.8))
 near(redlineAngle(4500),0)
 near(redlineAngle(9000),degree(112.3))
 near(barAngle(0),degree(66.1))
 near(barAngle(1),degree(145.2))
})
test('acceleration simulation exercises shifts, boost, overspeed and damage',()=>{
 const samples=Array.from({length:1800},(_,i)=>acceleration(i/100))
 assert.ok(samples.every(s=>s.rpm>=0&&s.rpm<=9500&&s.speed>=0&&s.speed<=400&&s.nos>=0&&s.nos<=100))
 assert.equal(new Set(samples.map(s=>s.gear)).size,7)
 assert.ok(samples.some(s=>s.speed>=s.top))
 assert.ok(samples.some(s=>s.rpm>s.maxRpm))
 assert.ok(samples.some(s=>s.damage))
 assert.deepEqual(acceleration(0),acceleration(18))
})
test('scene anchor uses the driving HUD, independent preview fits and pan follows zoom',()=>{
 const l=dimensions(1280,720,16/9,1,0,0)
 assert.equal(l.x+324*l.scale,1123)
 assert.equal(l.y,513)
 for(const [w,h] of [[320,240],[1024,700],[1920,1080]]){
   const d=dimensions(w,h,0,1,0,0)
   assert.ok(d.x>=0&&d.y>=0&&d.x+648*d.scale<=w&&d.y+528*d.scale<=h)
   const p=dimensions(w,h,0,2,10,5)
   assert.equal(p.scale,d.scale*2)
 }
})
test('drag offsets track scaled and rotated artwork in its own texture space',()=>{
 assert.deepEqual(artMovement('numbers',0,306,232),[50,50])
 const angle=tachAngle(7900),dx=-Math.sin(angle)*80*468/140,dy=Math.cos(angle)*80*468/140
 const [x,y]=artMovement('needle',7900,dx,dy)
 assert.ok(Math.abs(x)<1e-9&&Math.abs(y-100)<1e-9)
})
test('point selection identifies small parts and rejects empty space',()=>{
 assert.equal(partAt(121,369,4200,{}),'numbers')
 assert.equal(partAt(543,275,4200,{}),'numbers')
 assert.equal(partAt(321,180,4200,{}),'panels')
 assert.equal(partAt(102,471,4200,{}),'bottle')
 assert.equal(partAt(522,471,4200,{}),'wrench')
 assert.equal(partAt(-900,560,4200,{}),'')
})

test('measured team tint, direct artwork and legacy saved needle colours remain distinct',async()=>{
 const {multiplyTint}=await import('../src/dashboardPaint.ts')
 const {resolvedStyles,withStyles}=await import('../src/dashboard.ts')
 for(const [ink,racer,cop] of [['#32E9D1','#2E2D17','#0AABD1'],['#2CFF29','#293104','#09BB29']]){
  const layer=freshLayers(['needle','speed','gear','odo'])
  layer.needle.tint=ink
  const current={needle:{tint:'stock'}}
  assert.equal(resolvedStyles(current,{},layer).needle.tint,'stock')
  for(const [mask,expected] of [['#ED311C',racer],['#33BBFF',cop],['#FFFFFF',ink]]){
   const pixels=new Uint8ClampedArray([...rgb(ink),207])
   multiplyTint(pixels,mask)
   rgb(expected).forEach((v,i)=>assert.ok(Math.abs(pixels[i]-v)<=1))
   assert.equal(pixels[3],207)
  }
  layer.needle.hud={tint:'off'}
  layer.speed.hud={color:ink,x:-1,opacity:68}
  layer.gear.hud={palette:'#FC8539'}
  layer.odo.restore=true
  const saved=serialize(layer,{})
  const prior=snapshot(layer)
  layer.speed.hud.x=2
  assert.equal(prior.speed.hud.x,-1)
  assert.equal(saved.styles.speed.x,-1)
  assert.equal(saved.layers.speed.hud,undefined)
  const open=withStyles(saved.layers,saved.styles)
  assert.equal(resolvedStyles(current,{},open).needle.tint,'off')
  const part={needle:{toDataURL:()=>ink}}
  assert.deepEqual(asStage(open,part),{images:{needle:ink},restore:['odo'],styles:saved.styles})
 }
 assert.equal(partAt(321,180,4200,{},true),'gear')
 assert.equal(partAt(321,275,4200,{},true),'speed')
 assert.equal(partAt(321,384,4200,{},true),'odo')
})

test('top-speed palette only affects active warnings, including legacy team defaults',async()=>{
 const {withStyles}=await import('../src/dashboard.ts')
 const {speedColour}=await import('../src/dashboardScene.ts')
 const style={color:'#32E9D1',overspeed:'#00CC00'}
 assert.equal(speedColour(289,290,'#ED311C',style),'#32E9D1')
 assert.equal(speedColour(304,290,'#ED311C',style),'#00CC00')
 assert.equal(speedColour(286,290,'#ED311C',style),'#32E9D1')
 for(const team of ['#ED311C','#33BBFF']){
  assert.equal(speedColour(290,290,team),team)
  assert.equal(speedColour(290,290,team,{...style,overspeed:'stock'}),team)
 }
 const layers=freshLayers(['speed'])
 layers.speed.hud=style
 const data=serialize(layers,{})
 assert.deepEqual(withStyles(data.layers,data.styles).speed.hud,style)
})

test('local HUD typefaces follow locale until explicitly forced, including legacy drafts',async()=>{
 const {faceFor,pointSize,gearText,odometerText,glyphRun,paintReadout}=await import('../src/dashboardFonts.ts')
 assert.deepEqual([odometerText('ru'),odometerText('ru',true)],['985,2','456,7'])
 assert.deepEqual([odometerText('pl'),odometerText('pl',true)],['985,2','456,7'])
 assert.deepEqual([odometerText('en'),odometerText('zh',true)],['11,985.2','123,456.7'])
 const {resolvedStyles,withStyles}=await import('../src/dashboard.ts')
 for(const key of ['speed','gear','odo']){
   assert.equal(faceFor(key,'stock','en'),key==='gear'?'gear':'speed')
   assert.equal(faceFor(key,'alternate','de'),key==='gear'?'speed':'gear')
   for(const locale of ['zh','ja','ru','pl','cs','hu']){
     const expected=['zh','ja'].includes(locale)?locale:'east'
     assert.equal(faceFor(key,'stock',locale),expected)
     assert.equal(faceFor(key,'alternate',locale),expected)
     for(const choice of ['speed','gear','zh','ja','east']){
       assert.equal(faceFor(key,choice,locale),choice)
     }
   }
 }
 for(const [locale,s,g,o] of [['en',32,16,12],['ja',36,18,12],['pl',36,18,14]]){
   assert.deepEqual(['speed','gear','odo'].map(part=>pointSize(part,locale)),[s,g,o])
 }
 const layers=freshLayers(['speed','gear','odo'])
 layers.speed.hud={font:'zh',x:2,size:91,color:'#32E9D1'}
 layers.gear.hud={font:'ja',palette:'#FFFFFF'}
 layers.odo.hud={font:'east'}
 const data=serialize(layers,{})
 const resumed=withStyles(data.layers,data.styles)
 const after=resolvedStyles({speed:{},gear:{},odo:{}},{},resumed)
 assert.deepEqual(after,{speed:layers.speed.hud,gear:layers.gear.hud,odo:layers.odo.hud})
 assert.deepEqual([gearText(0,4),gearText(15,-1),gearText(25,0),gearText(160,7)],['N','R','N','7'])
 const face={strip:{},em:128,glyphs:{'1':[3,5,12,2,-1,9],',':[12,2,6,1,10,4]}}
 assert.equal(glyphRun(face,'1,1').width,22)
 assert.equal(glyphRun(face,'N'),undefined)
 const ops=[],ctx={save(){},restore(){},scale(...args){ops.push(args)},drawImage(...args){ops.push(args)}}
 assert.equal(paintReadout(ctx,{faces:{},locale:''},'odo','stock','1,1','#FFFFFF',1),false)
 assert.equal(paintReadout(ctx,{faces:{zh:face},locale:'en'},'odo','zh','1,1','#FFFFFF',1),true)
 assert.deepEqual(ops,[[12/128,12/128],[face.strip,3,0,5,12,-52.5,-1,5,12],
                        [face.strip,12,0,2,6,-44.5,10,2,6],[face.strip,3,0,5,12,4,-1,5,12]])
 // Synthetic 0.5-em digits. In HUD coordinates the slot pitch is 23 and
 // the natural advance is 16. The same layout also handles a single digit.
 const compact={faces:{zh:{strip:{},em:32,glyphs:{'1':[0,14,17,0,1,16]}}},locale:'en'}
 for(const [text,expected] of [['1',[-8]],['11',[-19.5,0]],['111',[-31,-11.5,11.5]]]){
   ops.length=0
   assert.equal(paintReadout(ctx,compact,'speed','zh',text,'#FFFFFF',1),true)
   assert.deepEqual(ops.slice(1).map(op=>op[5]),expected)
 }
})

const {closestAlert,alertColours,rememberColour}=await import('../src/readoutColour.ts')
test('named alert targets and custom gear history keep their actual colours',()=>{
 assert.equal(new Set(alertColours).size,alertColours.length)
 for(const c of alertColours)assert.equal(closestAlert(c.toLowerCase()),c)
 for(const c of ['stock','#FFF','transparent','#00000000','TO,POSITIVE'])assert.equal(closestAlert(c),'')
 assert.equal(closestAlert('#2CFF29'),'#00CC00')
 let recent=['#FFFFFF','#32E9D1']
 assert.deepEqual(rememberColour(recent,'#32E9D1'),['#32E9D1','#FFFFFF'])
 assert.deepEqual(rememberColour(recent,'stock'),recent)
 for(const c of [...alertColours,'#A855F7'])recent=rememberColour(recent,c)
 assert.equal(recent.length,6)
 assert.equal(recent[0],'#A855F7')
})

test('mixed readout families guard distinguishes localised and base faces',async()=>{
 const {conflictingFaces}=await import('../src/dashboardFonts.ts')
 for(const font of ['zh','east','ja']){
   assert.equal(conflictingFaces({speed:{font},gear:{font:'speed'},odo:{font:'gear'}}),false)
   assert.equal(conflictingFaces({speed:{font},gear:{font},odo:{font:'stock'}}),false)
   for(const other of ['zh','east','ja'])assert.equal(conflictingFaces({speed:{font},odo:{font:other}}),font!==other)
 }
})
