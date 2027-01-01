import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {test} from 'node:test'
import 'vue'

// Use the same TypeScript modules as the WebView, with no server or game.
registerHooks({resolve(specifier,context,next){
 if(context.parentURL?.endsWith('.ts')&&specifier.startsWith('./')&&!specifier.endsWith('.ts')){
  return next(specifier+'.ts',context)
 }
 return next(specifier,context)
}})
globalThis.window={location:{hash:'#ui=zh'}}
globalThis.document={documentElement:{}}
const {title,subtitle,secondaryRef}=await import('../src/model.ts')
const {displayLibrary,localizeResponse}=await import('../src/display.ts')
const {language}=await import('../src/locale.ts')
const studio=await import('../src/studio.ts')
const {currentQuality,outputQuality,summary,proofWidth,surfaces}=await import('../src/quality.ts')

test('image quality keeps mixed target formats unless explicitly changed',()=>{
 const targets=Object.values(surfaces).map((info,i)=>({key:'l'+i,info}))
 const [stock,qhd,uhd]=targets
 assert.deepEqual(targets.map(f=>currentQuality(f.info)),['standard','qhd','hd'])
 assert.deepEqual(targets.map(f=>proofWidth(f.info)),[2048,2560,3840])
 assert.equal(summary([qhd]).active,'qhd')
 assert.equal(summary([stock,uhd]).active,undefined)
 assert.equal(summary([stock,uhd]).bytes,2097152+33177600)
 assert.equal(summary(targets,'qhd').bytes,3*14745600)
 assert.equal(outputQuality(stock,'hd'),'hd')
 assert.equal(outputQuality(uhd,'standard'),'standard')
 assert.equal(outputQuality(qhd),undefined)
 assert.equal(outputQuality(uhd,'standard',true),undefined)
 assert.equal(outputQuality({key:'v1',info:stock.info},'hd'),undefined)
 const other={key:'l3',info:{...stock.info,width:1024}}
 assert.equal(outputQuality(other,'hd'),undefined)
 assert.equal(summary([qhd,other],'hd').fixed,1)
})

const base={note:{},meta:{},evidence:[],notes:[],events:[],scenes:[]}
const loading={...base,key:'l1259204',kind:'loading',ref:'1259204',category:'赛事加载图',
 name:'海岸弯道',name_en:'ROADSTERS REBORN',events:['race'],files:{
  file:{variant:'file',rel:'UI/LOADING/1259204.BNDL',info:{},instruction:''}}}
const clip={...base,key:'v1254887',kind:'video',ref:'1254887',category:'线上多人',
 name:'线上多人背景 · 1254887',name_en:'Online multiplayer · 1254887',
 notes:['参考样本 · 旧画面'],scenes:['线上多人菜单'],meta:{variant_names:{
  '4k':{sha256:'sample',name:'橙色跑车前灯',name_en:'Orange supercar headlights',aliases:['橙色车头']}
 }},files:{
  std:{variant:'std',rel:'UI/MOVIES/1254887.BIK',sha256:'new',info:{},instruction:''},
  '4k':{variant:'4k',rel:'UI/MOVIES_4K/1254887.BIK',sha256:'sample',info:{},instruction:''}}}
const wrap={...base,kind:'decal',key:'d1286748',ref:'1286748',name:'数字 5',name_en:'Digit 5',category:'数字',files:{}}
const item={key:clip.key,rel:clip.files['4k'].rel,name:clip.name,instruction:''}
const raw={assets:[loading,clip,wrap],events:[{key:'race',scene:'生涯',mode:'竞速',name_en:'ROADSTERS REBORN'}],
 queue:[{label:'应用 · 橙色跑车前灯',items:[item]}],schemes:[],
 details:{problems:[],interrupted:[],history:[
  {label:'恢复接管前版本 · 海岸弯道',items:[loading.files.file]},
  {label:'Restore previous version · Apply · Coastal bend',items:[loading.files.file]},
  {label:'切换方案 · 海岸弯道',items:[loading.files.file]}
 ]}}
const original=structuredClone(raw)

for(const locale of ['zh','en'])test(locale+' displays one numeric slot ID and keeps user naming',async()=>{
 language.value=locale
 const lib=displayLibrary(raw)
 for(const a of lib.assets.slice(0,2)){
  for(const f of Object.values(a.files))assert.equal(title(a,f.variant),a.ref)
  assert.equal(subtitle(a),'')
  assert.equal(secondaryRef(a),'')
  assert.equal(a.name,a.ref)
  assert.equal(a.name_en,'')
  const custom={...a,note:{name:'个人收藏',name_en:'My pick',tags:['sample']}}
  assert.equal(title(custom),locale==='en'?'My pick':'个人收藏')
  assert.equal(secondaryRef(custom),a.ref)
  assert.equal(subtitle(custom),locale==='en'?'':'My pick')
 }
 assert.equal(title(lib.assets[2]),locale==='en'?'Digit 5':'数字 5')
 assert.equal(secondaryRef(wrap),'1286748')
 assert.deepEqual(lib.assets[1].notes,[])
 assert.equal(lib.queue[0].items[0].name,clip.ref)
 assert.ok(lib.queue[0].label.endsWith(' · 1254887'))
 assert.ok(lib.details.history[0].label.endsWith(' · 1259204'))
 assert.ok(lib.details.history[1].label.endsWith(' · 1259204'))
 assert.ok(lib.details.history[2].label.endsWith(' · 海岸弯道'))
 const job={title:'退出后应用 · 应用 · 橙色跑车前灯',detail:'复核确认过的目标 · 1254887'}
 localizeResponse('job',job)
 assert.ok(job.title.endsWith(' · 1254887'))
 assert.deepEqual(raw,original)
})

test('real event names, annotations, IDs and folder-specific lookups survive a language change',async()=>{
 const lib=structuredClone(raw)
 lib.assets[0].note={name:'我的图',name_en:'Custom Art',tags:['tag42']}
 lib.preferences={recent:['v1254887.std','v1254887.4k']}
 globalThis.fetch=async()=>({json:async()=>({ok:true,value:lib})})
 await studio.reload()
 for(const locale of ['zh','en','zh']){
  language.value=locale
  const [image,movie]=studio.assets.value
  for(const query of ['ROADSTERS REBORN','我的图','Custom Art','tag42','1259204'])assert.ok(studio.matches(image,query))
  for(const query of ['海岸弯道','Coastal bend'])assert.ok(!studio.matches(image,query))
  for(const query of ['橙色车头','橙色跑车前灯','Orange supercar headlights'])assert.ok(!studio.matches(movie,query))
  assert.ok(studio.matches(movie,movie.category))
  for(const f of Object.values(movie.files))assert.equal(studio.searchFile(movie,studio.searchTerms(f.rel),'std').variant,f.variant)
  assert.deepEqual(studio.recentFiles.value.map(({a,file})=>[title(a),file.variant]),[['1254887','std'],['1254887','4k']])
 }
})
