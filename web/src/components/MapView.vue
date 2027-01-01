<script setup lang="ts">
import {tr} from '../locale'
import {computed,onMounted,ref,shallowRef,nextTick,watch} from 'vue'
import {Search,X,MapPinned,ArrowUpRight,Route,Plus,Minus,LocateFixed,TriangleAlert,ArrowRight} from 'lucide-vue-next'
import {db,mapping,assets,index,openAsset,selectedRace,eventMatches,searchTerms,see,fail,races,filteredPage} from '../studio'
import {api} from '../api'
import {type Race,type Asset,title,fileOf,capitalize,secondaryRef} from '../model'
import {clip} from '../compose'
import Choice from './Choice.vue'
import Shot from './Shot.vue'
type Atlas={viewBox:number[],roads:{id:number,name:string,kind:string,d:string}[],counts:Record<string,number>}
const map=shallowRef<Atlas>(),scene=ref(''),mode=ref(''),faction=ref(''),region=ref(''),q=ref('')
const current=ref(selectedRace.value)
const events=computed(()=>db.value!.events)
const terms=computed(()=>searchTerms(q.value))
const where=(k:'region'|'scene'|'mode')=>[...new Set(events.value.map(e=>e[k]).filter(Boolean))]
const subset=computed(()=>events.value.filter(e=>(!scene.value||e.scene===scene.value)&&(!mode.value||e.mode===mode.value)&&
 (!faction.value||e.faction.includes(faction.value))&&eventMatches(e,terms.value)))
const available=computed(()=>subset.value.filter(e=>!region.value||e.region===region.value))
const active=computed(()=>available.value.find(e=>e.key===current.value)||available.value[0])
const byEvent=computed(()=>{
 const out=new Map<string,Asset[]>()
 for(const a of assets.value.filter(a=>a.kind==='loading'))for(const e of races(a)){
  if(!out.has(e.key))out.set(e.key,[])
  out.get(e.key)!.push(a)
 }
 return out
})
const related=computed(()=>active.value?byEvent.value.get(active.value.key)||[]:[])
const official=computed(()=>active.value?.loading_ids.map(k=>index.value.get('l'+k)).filter(Boolean) as Asset[]||[])
const shown=computed(()=>[...new Set([...official.value,...related.value])])
const overrides=computed(()=>related.value.map(a=>a.key).sort().join()!==official.value.map(a=>a.key).sort().join())
const highlighted=computed(()=>map.value?.roads.filter(r=>active.value?.road_ids.includes(r.id))||[])
const zoom=ref(1),x=ref(0),y=ref(0),list=ref<HTMLDivElement>(),canvas=ref<SVGSVGElement>()
const view=computed(()=>{
 const [l,t,w,h]=map.value!.viewBox
 return [l+w*(1-1/zoom.value)/2+x.value,t+h*(1-1/zoom.value)/2+y.value,w/zoom.value,h/zoom.value].join(' ')
})
function place(e:Race){return e.map_x+'/'+e.map_z}
const locations=computed(()=>{
 const result=new Map<string,Race[]>()
 for(const e of subset.value){
  if(e.map_x==null||e.map_z==null)continue
  const id=place(e)
  if(!result.has(id))result.set(id,[])
  result.get(id)!.push(e)
 }
 return [...result.entries()].map(([key,rows])=>{
  const selected=rows.find(e=>e.key===active.value?.key)
  const groups=[...new Set(rows.map(e=>e.faction))]
  const tint=groups.length>1?'var(--mixed)':color(rows[0])
  const summary=groups.map(name=>{
   const n=rows.filter(e=>e.faction===name).length
   return (name===tr('车手 / 警察')?tr('双阵营'):name)+' '+n+tr(' 个',n)
  }).join(tr('、'))
  const label=capitalize(rows[0].region)+' · '+rows.length+tr(' 个入口 · ',rows.length)+summary+
   (selected?tr(' · 当前 ')+selected.name_en+' · '+selected.faction:'')
  return {key,rows,selected,tint,label}
 }).sort((a,b)=>Number(!!a.selected)-Number(!!b.selected))
})
function color(e:Race){return e.faction===tr('车手')?'var(--brand)':e.faction===tr('警察')?'var(--sky)':'var(--shared)'}
function choose(e:Race){
 current.value=e.key
 selectedRace.value=e.key
}
function focus(listCenter=false){
 nextTick(()=>list.value?.querySelector('.picked')?.scrollIntoView({block:listCenter?'center':'nearest'}))
}
function pickPlace(rows:Race[]){
 const e=rows.find(r=>r.key===active.value?.key)||rows[0]
 region.value=e.region;choose(e);focus(true)
}
function all(){region.value=scene.value=mode.value=q.value=faction.value='';reset();focus()}
function reset(){zoom.value=1;x.value=y.value=0}
function inc(d:number,anchor?:WheelEvent){
 let cx=x.value,cy=y.value
 const before=zoom.value
 zoom.value=clip(zoom.value*d,1,5)
 if(zoom.value===1){reset();return}
 if(anchor&&canvas.value&&map.value){
  const r=canvas.value.getBoundingClientRect()
  const v=map.value.viewBox[2]/Math.min(r.width,r.height)*(1/before-1/zoom.value)
  cx+=(anchor.clientX-r.left-r.width/2)*v;cy+=(anchor.clientY-r.top-r.height/2)*v
 }
 pan(cx,cy)
}
function pan(nx:number,ny:number){
 const high=(map.value?.viewBox[2]||0)/2*(1-1/zoom.value)
 x.value=clip(nx,-high,high);y.value=clip(ny,-high,high)
}
function drag(e:PointerEvent){
 if(e.button!==0||zoom.value<=1)return
 const el=e.currentTarget as SVGSVGElement
 el.setPointerCapture(e.pointerId)
 const beforeX=x.value,beforeY=y.value
 const unit=map.value!.viewBox[2]/Math.min(el.clientWidth,el.clientHeight)/zoom.value
 el.onpointermove=m=>pan(beforeX+(e.clientX-m.clientX)*unit,beforeY+(e.clientY-m.clientY)*unit)
 el.onlostpointercapture=()=>el.onpointermove=null
}
function step(direction:number){
 const rows=available.value
 const e=rows[rows.findIndex(e=>e.key===active.value?.key)+direction]
 if(e){choose(e);focus()}
}
watch([q,mode,scene,faction,region],()=>focus())
let mapRequest=0
watch(()=>db.value?.details.scan.completed,async()=>{
 const id=++mapRequest
 try{
  const value=await api<Atlas>('roads')
  if(id===mapRequest){map.value=value;reset();focus(true)}
 }catch(e){if(id===mapRequest){map.value=undefined;fail(e)}}
},{immediate:true})
</script>
<template>
 <section class="atlas grow">
  <header class="head">
   <div class="titleline"><h1>{{tr("赛事地图")}}</h1><span>{{available.length}} {{tr("个入口",available.length)}}</span></div>
   <button class="btn" @click="filteredPage('loading',{region,scene,mode,faction,query:q})">{{tr("查看对应加载图")}}<ArrowRight/></button>
  </header>
  <div class="bar row gap8">
   <label class="input grow"><Search/><input v-model="q" :placeholder="tr('搜索赛事或道路')"/><button v-if="q" @click="q=''"><X/></button></label>
   <Choice v-model="scene" :label="tr('场景')" :placeholder="tr('全部场景')" :options="where('scene')"/>
   <Choice v-model="faction" :label="tr('阵营')" :placeholder="tr('全部阵营')" :options="[tr('车手'),tr('警察')]"/>
   <Choice v-model="mode" :label="tr('模式')" :placeholder="tr('全部模式')" :options="where('mode')"/>
   <Choice v-model="region" class="region-choice" :label="tr('区域')" :placeholder="tr('全部区域')" :options="where('region').map(v=>({value:v,label:capitalize(v)}))"/>
   <button class="tool" @click="all">{{tr("重置")}}</button>
  </div>
  <div v-if="mapping.notice" class="callout" data-map-warning><TriangleAlert/>{{mapping.notice}}</div>
  <div class="atlas-main grow">
   <div class="event-list scroll" tabindex="0" ref="list" @keydown.up.prevent="step(-1)" @keydown.down.prevent="step(1)">
    <button v-for="e of available" :key="e.key" class="item" :class="{picked:active?.key===e.key}" @click="choose(e)" :title="e.name_en+' · '+e.key">
     <i class="dot" :style="{color:color(e)}"/>
     <div class="grow stack gap4"><b class="ellipsis">{{e.name_en}}</b>
      <small class="ellipsis muted">{{e.scene}} · {{e.mode}}　/　{{capitalize(e.region)}}</small>
     </div>
    </button>
    <div class="empty" v-if="!available.length"><MapPinned/><h3>{{tr("没有匹配的赛事")}}</h3><button @click="all" class="link">{{tr("清空筛选")}}</button></div>
   </div>
   <div class="zone grow">
    <div class="network grow">
     <svg v-if="map?.viewBox" :viewBox="view" ref="canvas" class="gridmap" :class="{grab:zoom>1}" @pointerdown="drag" @wheel.prevent="inc($event.deltaY>0?.85:1.17,$event)">
      <g class="roads">
       <path v-for="r of map.roads" :key="r.id" :d="r.d" :class="r.kind"><title>{{r.name}}</title></path>
      </g>
      <g class="highlight">
       <path v-for="r of highlighted" :key="r.id" :d="r.d"><title>{{r.name}}</title></path>
      </g>
      <g v-for="{key,rows,selected,tint,label} of locations" :key="key" class="marker" :style="{color:tint,opacity:region&&rows[0].region!==region?.44:1}"
       :transform="'translate('+key.replace('/',' ')+') scale('+(1/zoom)+')'" @pointerdown.stop @click="pickPlace(rows)" @keydown.enter="pickPlace(rows)"
       tabindex="0" role="button" :aria-label="label" :aria-pressed="!!selected" @keydown.space.prevent="pickPlace(rows)">
       <title>{{label}}</title>
       <circle v-if="selected" r="525" fill="none" :stroke="color(selected)" stroke-width="56"/>
       <circle r="248" class="pin" fill="currentColor" stroke="#131619" stroke-width="79"/>
       <circle r="65" fill="#141517"/>
       <circle r="400" fill="transparent"/>
      </g>
     </svg>
     <div class="legend">
      <div class="eyebrow">SEACREST COUNTY</div>
      <span class="row gap6"><i class="dot" style="color:var(--brand)"/>{{tr("车手")}}<i class="dot sky"/>{{tr("警察")}}<i class="dot" style="color:var(--shared)"/>{{tr("双阵营")}}<i class="dot" style="color:var(--mixed)"/>{{tr("同点多类")}}</span>
     </div>
     <div class="zoom">
      <button class="icon" @click="inc(1.35)" :disabled="zoom>=5" :title="tr('放大')"><Plus/></button>
      <button class="icon" @click="inc(.75)" :disabled="zoom<=1" :title="tr('缩小')"><Minus/></button>
      <button class="icon" @click="reset" :title="tr('复位')"><LocateFixed/></button>
     </div>
     <div class="map-note">{{map?.counts?.roads||0}} {{tr("条道路　·　亮线表示关联道路全段")}}</div>
    </div>
    <div class="info scroll stack gap16" v-if="active">
     <div class="stack gap6">
      <span class="eyebrow">{{active.region}}</span>
      <h2 class="race wrap">{{active.name_en}}</h2>
      <div class="cluster"><span class="badge" :style="{color:color(active)}">{{active.faction}}</span><span class="badge">{{active.scene}}</span><span class="badge">{{active.mode}}</span><span v-if="active.tier" class="badge">{{active.tier}}</span></div>
     </div>
     <div class="stack gap12" v-if="shown.length">
      <div class="stack gap6" v-for="a in shown" :key="a.key">
       <button @click="see(fileOf(a))"><Shot :f="fileOf(a)" :width="560"/></button>
       <div class="spread"><b class="ellipsis">{{title(a)}}</b><span v-if="secondaryRef(a)" class="race quiet">{{a.ref}}</span></div>
       <small class="muted map-evidence"><span>{{official.includes(a)?mapping.label+' · '+a.events.length+tr(' 个入口',a.events.length):tr('仅个人映射')}}</span><span class="positive" v-if="a.observation?.confirmedEvents?.includes(active.key)">{{tr("游戏内实测")}}</span><span v-if="overrides&&official.includes(a)&&!related.includes(a)">{{tr("个人已移除")}}</span></small>
       <button class="btn" @click="openAsset(a.key)">{{tr("打开加载图")}}<ArrowUpRight/></button>
      </div>
     </div>
     <p v-else>{{tr("未找到该入口在当前素材库中的加载图。")}}</p>
     <div class="stack gap6">
      <div class="row gap6"><Route class="accent"/><h4>{{tr("关联道路")}}</h4></div>
      <p>{{capitalize(active.track)}}</p>
      <small class="muted" v-if="active.hours!=null">{{active.hours}} {{tr("时 ·")}} {{active.weather?.join(' / ')}}</small>
     </div>
     <div class="stack gap8"><h4>{{overrides?tr('个人映射与')+mapping.label+tr('不同'):tr('引用信息')}}</h4>
      <code class="quiet wrap">{{active.evidence}}</code>
      <button v-if="overrides" v-for="a of official" :key="a.key" class="link" @click="openAsset(a.key)">{{mapping.label}} {{a.ref}}<ArrowUpRight/></button>
     </div>
    </div>
   </div>
  </div>
 </section>
</template>

<style scoped>
.map-evidence{display:flex;flex-wrap:wrap;gap:3px 10px}.map-evidence span{white-space:nowrap}
.atlas{--mixed:#c4a4ff;--shared:#dfdbe3}
.atlas{display:flex;flex-direction:column;overflow:hidden;container-type:inline-size}
.head{padding:22px var(--pad) 14px}
.bar{padding:0 var(--pad) 15px;border-bottom:var(--line)}
.bar .input{max-width:400px;min-width:128px}.bar .choice{width:clamp(94px,13cqw,172px)}.bar .region-choice{width:clamp(130px,17cqw,235px)}
.atlas-main,.zone{display:flex;overflow:hidden}
.event-list{width:clamp(232px,22cqw,325px);border-right:var(--line);padding:7px;flex:none;scroll-padding-block:12px}
.item{width:100%;text-align:left;padding:11px 10px;justify-content:flex-start;gap:11px;border-radius:5px}
.item .dot{align-self:flex-start;margin-top:6px}.item b{font-family:var(--race);font-weight:490}
.item:hover{background:var(--hover)}.item.picked{background:var(--glow);color:var(--ink)}
.item.picked b{color:var(--brand)}
.network{position:relative;min-width:0;background-color:#111619;background-image:linear-gradient(#b4d8e705 1px,transparent 1px),linear-gradient(90deg,#b4d8e705 1px,transparent 1px),radial-gradient(ellipse at 50% 46%,#1c262a,#111417 82%);background-size:38px 38px,38px 38px,cover;isolation:isolate}
.gridmap{position:absolute;width:100%;height:100%;inset:0;touch-action:none;overflow:hidden}
.gridmap.grab{cursor:grab}.gridmap.grab:active{cursor:grabbing}
.gridmap path{fill:none;stroke-linejoin:round;stroke-linecap:round}
.roads path{stroke:#74838b;stroke-width:62px}.roads .shortcut{stroke:#59646a;stroke-width:36px}.roads .junction{stroke:#74858c;stroke-width:48px}
.highlight path{stroke:var(--brand);stroke-width:96px}
.marker{cursor:pointer;transition:opacity var(--time)}.marker:hover,.marker:focus{opacity:1!important}
.marker:hover .pin,.marker:focus .pin{stroke:#fff;stroke-width:48px}
.legend,.zoom,.map-note{position:absolute;font-size:.82rem;color:var(--muted);text-shadow:0 1px 4px #000}
.legend,.map-note{pointer-events:none}
.legend{top:17px;left:17px;display:grid;gap:7px}
.legend .eyebrow{color:#acbabf}.legend i:not(:first-child){margin-left:6px}
.map-note{bottom:12px;left:12px;max-width:calc(100% - 72px);color:#bcc8cd;background:#101619e8;border-radius:4px;padding:4px 7px;line-height:1.45}
@container(max-width:1120px){
 .gridmap{height:calc(100% - 68px);top:37px}
 .legend{background:#111619d4;padding:3px 5px;border-radius:4px}
}
.zoom{display:flex;flex-direction:column;right:14px;bottom:14px;background:#20262aee;border:var(--rimline);border-radius:6px;padding:2px}
.info{width:clamp(252px,23cqw,372px);flex:none;border-left:var(--line);padding:var(--pad);background:var(--panel)}
.info>*{flex-shrink:0}.info .eyebrow{color:var(--brand)}
.info h2{font-size:1.5rem}.info button:has(.shot){display:block}
.info .stack:has(h4){border-top:var(--line);padding-top:14px}
.info .stack p{font-size:.94rem;color:var(--body)}
@container(max-width:920px){
 .event-list{width:213px;padding:4px}.item{padding:9px 8px;gap:7px}.info{width:216px;padding:14px}.bar{gap:5px}.bar .choice{width:93px}.bar .region-choice{width:132px}.info h2{font-size:1.32rem}
 .map-note{font-size:10px;left:10px}.legend{left:10px;top:10px}.zoom{bottom:8px;right:8px}
}
@media(max-height:620px){.head{padding:10px var(--pad)}.bar{padding-bottom:9px}.map-note{bottom:8px}.legend{top:8px;gap:3px}.zoom button{height:25px;width:26px}}
</style>
