<script setup lang="ts">
import {computed,inject,onBeforeUnmount,onMounted,ref,reactive,watch} from 'vue'
import {Play,Pause,Split,Sun,Moon,ImagePlus,Scan,ZoomIn,ZoomOut,Crosshair,Wrench,Gauge,Eye,Move,Info,SlidersHorizontal,CarFront,ShieldCheck} from 'lucide-vue-next'
import {text as t} from '../locale'
import {clamp,ctx,acceleration,startState,type Images,type Surface,type HudStyles} from '../dashboard'
import {artMovement,dimensions,drawGauge,road,selection,partAt,type View,type Layout} from '../dashboardScene'
import {drawHud,regionOf,isolated,hitHud,hudSize,weaponSlots,isWeaponArt,iconsEnabled,type Race} from '../hudScene'
import {visual} from '../dashboardPaint'
import {fontKey} from '../dashboardFonts'
import Choice from './Choice.vue'
import Dial from './Dial.vue'
const p=defineProps<{styles:HudStyles,originalStyles:HudStyles,parts:Images,current:Images,masks:Images,selected:string,scene?:Surface,canMove:boolean,disabled:boolean,cop:boolean}>()
const emit=defineEmits<{team:[cop:boolean],select:[id:string],move:[x:number,y:number],scene:[],zoomImage:[factor:number]}>()
const screen=ref<HTMLCanvasElement>()
const fonts=inject(fontKey)!
const settings=ref(false),compact=ref(false),showControls=ref(true)
const simulation=reactive(startState(p.cop)),playing=ref(false)
watch(()=>simulation.cop,cop=>{
 emit('team',cop)
 if(isWeaponArt(p.selected)&&!weaponSlots(cop).includes(p.selected))emit('select','hudWeaponText')
})
const area=computed(()=>regionOf(p.selected))
const race=ref<Race>('pursuit')
const view=ref<View>('night'),aspect=ref('16:9'),zoom=ref(1),pan=reactive({x:0,y:0})
const compare=ref(false),cut=ref(.5),before=ref(false),highlight=ref(false),focus=ref(false)
const sceneRatio=computed(()=>{const [a,b]=aspect.value.split(':').map(Number);return a/b})
const choices=computed(()=>[
 {value:'studio',label:t('独立预览','Isolated')},
 {value:'day',label:t('日间道路','Daylight')},
 {value:'night',label:t('夜间道路','Night')},
 ...(p.scene?[{value:'custom',label:t('我的截图','My screenshot')}]:[])
])
const bg=computed(()=>view.value==='studio'?undefined:view.value==='custom'?p.scene:road(view.value,sceneRatio.value))
const hints=computed(()=>t('挡位 −1 为倒挡，0 为空挡。读数为模拟值，字距和位置可能与游戏略有不同。极速提示、红区和弧条由车辆及游戏状态决定。','Gear −1 is reverse, 0 is neutral. Simulated text spacing and placement may differ slightly in game. Alerts, redline and bars depend on the game and car.'))
const sliders=computed(()=>[
 {key:'speed' as const,label:t('车速','Speed'),min:0,max:400,step:1,unit:'km/h'},
 {key:'rpm' as const,label:t('转速','Rev speed'),min:0,max:9500,step:50,unit:'rpm'},
 {key:'gear' as const,label:t('挡位','Gear'),min:-1,max:7,step:1,unit:simulation.gear<0?'R':!simulation.gear?'N':''},
 {key:'nos' as const,label:t('氮气','Nitrous'),min:0,max:100,step:1,unit:'%'}
])
const size=reactive({w:0,h:0})
const solo=computed(()=>view.value==='studio'&&area.value!=='dial')
const layout=computed(()=>solo.value?isolated(size.w,size.h,area.value,zoom.value,pan.x,pan.y):dimensions(size.w,size.h,view.value==='studio'?0:sceneRatio.value,zoom.value,pan.x,pan.y))
let frame=0,flash=0,start=0,seconds=0
function fit(){zoom.value=1;pan.x=0;pan.y=0}
function zoomPreview(value:number){
 const z=clamp(value,.5,5)/zoom.value
 zoom.value=clamp(value,.5,5)
 pan.x*=z;pan.y*=z
 if(value<=1){pan.x=0;pan.y=0}
}
function wheel(e:WheelEvent){
 const factor=Math.exp(-Math.sign(e.deltaY)*.10)
 if(e.ctrlKey&&p.canMove&&!p.disabled&&!before.value&&view.value==='studio'&&!compare.value)emit('zoomImage',factor)
 else zoomPreview(zoom.value*factor)
}
function togglePlay(){
 playing.value=!playing.value
 if(playing.value){start=performance.now();request()}
}
function adjust(key:'speed'|'rpm'|'gear'|'nos',v:number){
 playing.value=false
 simulation[key]=v
}
function paint(context:CanvasRenderingContext2D,frame:Layout,art:Images,selected=false){
 const style=art===p.current?p.originalStyles:p.styles
 const content=simulation.cop&&art.hudCopArrow?{...art,hudCopArrow:visual('hudCopArrow',art.hudCopArrow,seconds%1<.5?'#FF0000':'#0000FF')}:art
 if(frame.scene||solo.value)drawHud(context,frame,content,simulation,style,race.value,solo.value?area.value:undefined,
  selected&&(highlight.value||focus.value)?p.selected:'',seconds)
 if(solo.value)return
 context.save()
 context.translate(frame.x,frame.y);context.scale(frame.scale,frame.scale)
 drawGauge(context,art,simulation,art===p.current?p.originalStyles:p.styles,fonts.value)
 if(selected&&view.value==='studio'&&(highlight.value||focus.value))selection(context,p.selected,simulation,frame.scale)
 context.restore()
}
function draw(now:number){
 frame=0
 if(!screen.value||!size.w||!size.h)return
 if(playing.value){
   seconds=(now-start)/1000
   Object.assign(simulation,acceleration(seconds),{cop:simulation.cop,top:simulation.top,maxRpm:simulation.maxRpm})
   request()
 }
 const c=screen.value,dpr=window.devicePixelRatio||1,w=size.w,h=size.h
 const W=Math.round(w*dpr),H=Math.round(h*dpr)
 if(c.width!==W||c.height!==H){c.width=W;c.height=H}
 const g=ctx(c)
 g.setTransform(dpr,0,0,dpr,0,0);g.clearRect(0,0,w,h)
 const l=layout.value
 g.save()
 if(l.scene&&bg.value){
    const [x,y,width,height]=l.scene
    g.beginPath();g.rect(x,y,width,height);g.clip()
    const ratio=Math.max(width/bg.value.width,height/bg.value.height)
    const bw=ratio*bg.value.width,bh=ratio*bg.value.height
    g.drawImage(bg.value,x+(width-bw)/2,y+(height-bh)/2,bw,bh)
 }
 if(compare.value&&!before.value){
   g.save();g.beginPath();g.rect(0,0,cut.value*w,h);g.clip()
   paint(g,l,p.current);g.restore()
   g.beginPath();g.rect(cut.value*w,0,(1-cut.value)*w,h);g.clip()
   paint(g,l,p.parts)
 }else paint(g,l,before.value?p.current:p.parts,!before.value)
 g.restore()
}
function request(){if(!frame)frame=requestAnimationFrame(draw)}
let observer:ResizeObserver|undefined
function resize(){
 if(!screen.value)return
 const r=screen.value.getBoundingClientRect()
 const small=window.innerHeight<596
 if(compact.value!==small){compact.value=small;showControls.value=!small}
 size.w=r.width;size.h=r.height;request()
}
watch(()=>p.parts,()=>{before.value=false})
watch([layout,race,fonts,()=>p.styles,()=>p.originalStyles,()=>p.parts,()=>p.current,bg,simulation,compare,cut,before,highlight,focus],request)
watch(()=>p.selected,()=>{
 if(isWeaponArt(p.selected)&&!weaponSlots(simulation.cop).includes(p.selected))simulation.cop=!simulation.cop
 if(p.selected==='hudCopArrow'||p.selected==='hudArrow')simulation.cop=p.selected==='hudCopArrow'
 if(area.value==='weapon'||p.selected==='hudChase')race.value='pursuit'
 if(p.selected==='hudMirror'||p.selected==='hudPenalty')race.value='time'
 highlight.value=true
 window.clearTimeout(flash);flash=window.setTimeout(()=>highlight.value=false,900)
 request()
})
watch(()=>p.scene,scene=>{if(scene){view.value='custom';fit()}})
watch([view,aspect,area],fit)
onMounted(()=>{
 observer=new ResizeObserver(resize);observer.observe(screen.value!)
 window.addEventListener('resize',resize)
 resize()
})
onBeforeUnmount(()=>{observer?.disconnect();cancelAnimationFrame(frame);clearTimeout(flash);window.removeEventListener('resize',resize)})
function split(e:PointerEvent){
 const t=e.currentTarget as HTMLElement
 const r=screen.value!.getBoundingClientRect()
 t.setPointerCapture(e.pointerId)
 t.onpointermove=ev=>cut.value=clamp((ev.clientX-r.left)/r.width,.02,.98)
 t.onlostpointercapture=()=>t.onpointermove=null
}
function grab(e:PointerEvent){
 if(p.disabled||before.value||![0,1].includes(e.button))return
 const c=screen.value!,l=layout.value,r=c.getBoundingClientRect()
 const id=(l.scene||solo.value?hitHud(l,e.clientX-r.left,e.clientY-r.top,simulation,race.value,solo.value?area.value:undefined,iconsEnabled(p.styles.hudWeaponText?.icons)):undefined)??(solo.value?undefined:partAt((e.clientX-r.left-l.x)/l.scale,(e.clientY-r.top-l.y)/l.scale,simulation.rpm,p.masks,!!p.styles.speed))
 const image=p.canMove&&e.button===0&&!e.shiftKey&&view.value==='studio'&&!compare.value
 if(image&&p.selected==='needle')playing.value=false
 const ox=pan.x,oy=pan.y
 let moved=false,prevX=0,prevY=0
 c.setPointerCapture(e.pointerId)
 c.onpointermove=event=>{
   const dx=event.clientX-e.clientX,dy=event.clientY-e.clientY
   if(!moved&&Math.hypot(dx,dy)<3)return
   moved=true
   if(image){
      if(solo.value){
        const [w,h]=hudSize(p.selected)
        const flipped=(area.value==='mirror'&&e.clientX-r.left<r.width/2)||p.selected==='hudBounty'
        emit('move',(flipped?-1:1)*(dx-prevX)*100/l.scale/w,(dy-prevY)*100/l.scale/h)
      }else emit('move',...artMovement(p.selected,simulation.rpm,(dx-prevX)/l.scale,(dy-prevY)/l.scale))
      prevX=dx;prevY=dy
   }else{
      pan.x=clamp(ox+dx,-size.w*zoom.value/2,size.w*zoom.value/2)
      pan.y=clamp(oy+dy,-size.h*zoom.value/2,size.h*zoom.value/2)
   }
 }
 c.onpointerup=()=>{
   if(!moved&&e.button===0&&id&&(p.parts[id]||p.styles[id]))emit('select',id)
 }
 c.onlostpointercapture=()=>{c.onpointermove=null;c.onpointerup=null}
}
</script>
<template>
 <section class="db-stage stack grow">
  <div class="previewbar row gap6">
   <Choice v-model="view" :label="t('预览场景','Preview mode')" :options="choices" data-db-scene>
    <Sun v-if="view==='day'"/><Moon v-else-if="view==='night'"/><Gauge v-else/>
   </Choice>
   <Choice v-if="view!=='studio'" v-model="aspect" :label="t('宽高比','Aspect ratio')" :options="['16:9','16:10','21:9','4:3']"/>
   <button class="icon small" :title="t('载入场景截图，仅供预览','Load a screenshot for preview only')" :disabled="disabled" @click="emit('scene')" data-db-scene-pick><ImagePlus/></button>
   <span class="grow"/>
   <button v-if="view==='studio'" class="icon" :class="{on:focus}" :aria-pressed="focus" :title="t('标记选中组件','Mark selection')" @click="focus=!focus"><Crosshair/></button>
   <button class="tool team" data-db-cop :class="{cop:simulation.cop}" :aria-pressed="simulation.cop" @click="simulation.cop=!simulation.cop" :title="simulation.cop?t('警察预览 · 切换到车手','Cop preview · Switch to racer'):t('车手预览 · 切换到警察','Racer preview · Switch to cop')">
    <ShieldCheck v-if="simulation.cop"/><CarFront v-else/><span>{{simulation.cop?t('警察','Cop'):t('车手','Racer')}}</span>
   </button>
   <button class="icon" :class="{on:before}" :title="t('查看当前驾驶界面','Show current game HUD')" :aria-pressed="before" @click="before=!before" data-db-before><Eye/></button>
   <button class="tool" :class="{on:compare}" :title="t('拖动分隔线比较前后效果','Compare by dragging the divider')" :aria-pressed="compare" @click="before=false;compare=!compare" data-db-compare><Split/><span>{{t('对比','Compare')}}</span></button>
  </div>
  <div class="stage-box grow" :class="{studio:view==='studio'}">
   <canvas ref="screen" :class="{move:canMove&&!before&&view==='studio'}" @pointerdown="grab" @wheel.prevent="wheel" :aria-label="t('模拟驾驶界面','Simulated dashboard')" data-db-canvas/>
   <span v-if="before||compare" class="caption left">{{t('游戏当前','In game')}}</span>
   <span v-if="compare&&!before" class="caption right">{{t('设计','Design')}}</span>
   <button v-if="compare&&!before" :style="{left:(cut*100)+'%'}" class="split-line" :title="t('拖动比较','Drag to compare')" @pointerdown="split" @keydown.left.prevent="cut=clamp(cut-.02,.02,.98)" @keydown.right.prevent="cut=clamp(cut+.02,.02,.98)"><Split/></button>
  </div>
  <div class="zoom row gap4">
   <span v-if="canMove&&view==='studio'&&!before&&!compare" class="row gap6 small muted ellipsis" :title="t('拖动图片，Ctrl + 滚轮缩放图片，Shift + 拖动平移视图','Drag artwork, Ctrl + wheel to resize, Shift + drag to pan')"><Move/><span class="ellipsis">{{t('拖动图片 · Ctrl + 滚轮缩放','Drag art · Ctrl + scroll to size')}}</span></span>
   <span v-else class="row gap6 small muted" :title="hints"><Info/><span class="ellipsis">{{Object.keys(fonts.faces).length===5?t('模拟预览 · 游戏字形','Simulation · Game glyphs'):t('模拟预览 · 部分字形为估计','Simulation · Estimated glyphs')}}</span></span>
   <span class="grow"/>
   <button class="icon small" :title="t('缩小预览','Zoom out')" @click="zoomPreview(zoom/1.25)" :disabled="zoom<=.5"><ZoomOut/></button>
   <button class="tool small race" @click="fit" :title="t('重置视图','Reset view')">{{Math.round(zoom*100)}}%</button>
   <button class="icon small" :title="t('放大预览','Zoom in')" @click="zoomPreview(zoom*1.25)" :disabled="zoom>=5"><ZoomIn/></button>
   <button class="icon small" :title="t('适应窗口','Fit to window')" @click="fit"><Scan/></button>
  </div>
  <section class="simulation">
   <div class="row gap8">
    <button :class="['btn','small',{on:playing}]" @click="togglePlay" data-db-play :aria-pressed="playing"><Pause v-if="playing"/><Play v-else/>{{playing?t('暂停','Pause'):t('模拟加速','Accelerate')}}</button>
    <span class="grow"/>
    <Choice v-if="view!=='studio'||area==='right'" v-model="race" :label="t('模拟模式','Simulation')" :options="[{value:'pursuit',label:t('追逐','Pursuit')},{value:'time',label:t('计时','Time')},{value:'race',label:t('竞速','Race')}]" data-db-mode/>
    <button v-if="compact" class="tool small" :class="{on:showControls}" @click="showControls=!showControls;settings=false" :aria-expanded="showControls">{{showControls?t('收起','Hide'):t('参数','Sliders')}}</button>
    <button v-if="!compact||showControls" class="icon small" :class="{on:settings}" :title="t('模拟车辆参数','Simulated car settings')" @click="settings=!settings" :aria-expanded="settings"><SlidersHorizontal/></button>
    <button :class="['tool','small',{on:simulation.speed>=simulation.top}]" :aria-pressed="simulation.speed>=simulation.top" @click="adjust('speed',simulation.speed>=simulation.top?simulation.top-20:simulation.top+10)" data-db-overspeed><Gauge/>{{t('超速','Overspeed')}}</button>
    <button :class="['tool','small',{on:simulation.damage}]" :aria-pressed="simulation.damage" @click="playing=false;simulation.damage=!simulation.damage" data-db-damage><Wrench/>{{t('损伤','Damage')}}</button>
   </div>
   <div v-if="showControls&&!settings" class="sliders">
    <Dial v-for="s in sliders" :key="s.key" :data-sim="s.key" :label="s.label" :unit="s.unit" :min="s.min" :max="s.max" :step="s.step" :model-value="simulation[s.key]" @update:model-value="v=>adjust(s.key,v)"/>
   </div>
   <div v-else-if="settings" class="sliders setup">
    <Dial v-model="simulation.top" :label="t('平跑极速','Top speed')" unit="km/h" :min="100" :max="390" :default="300"/>
    <Dial v-model="simulation.maxRpm" :label="t('红线起点','Redline')" unit="rpm" :min="4500" :max="9000" :step="50" :default="7400"/>
    <button class="tool small" @click="settings=false">{{t('返回驾驶模拟','Back to simulation')}}</button>
   </div>
  </section>
 </section>
</template>
<style scoped>
.simulation>.row:first-child{flex-wrap:wrap}
.simulation .row :deep(.choice){max-width:104px}
@container dashboard (max-width:1120px){.simulation .row{gap:3px}.simulation .row>.tool{padding-inline:4px}}
.db-stage{gap:0;container:preview / inline-size;overflow:hidden;background:var(--bg)}
.previewbar{padding:10px 16px;flex:none}
.previewbar .choice:first-child{min-width:92px}
.team svg{color:#ff8463}.team.cop svg{color:#58c8ff}
@container preview (max-width:556px){.previewbar .team span{display:none}.previewbar .team{width:28px}}
.previewbar :deep(.choice>svg.lucide:first-child){position:static;transform:none;color:var(--muted);margin-left:9px}
.previewbar :deep(.choice:first-child select){padding-left:3px}
.stage-box{position:relative;overflow:hidden;background:#0b0c0f}
.stage-box.studio{background:radial-gradient(ellipse at center,#292e36,#181b20 53%,var(--bg) 83%)}
.stage-box.studio:before{content:'';position:absolute;inset:0;background-image:radial-gradient(#f2f5fa20 .85px,transparent .9px);background-size:20px 20px;mask-image:radial-gradient(ellipse,#0005,#000 57%,transparent 88%)}
canvas{position:absolute;inset:0;width:100%;height:100%;cursor:grab;touch-action:none}
canvas.move{cursor:move}canvas:active{cursor:grabbing}
.caption{position:absolute;top:12px;padding:4px 8px;background:#0a0b0dda;border-radius:4px;font-size:.86rem;pointer-events:none}
.left{left:15px}.right{right:15px}
.split-line{width:24px;height:100%;position:absolute;inset-block:0;transform:translateX(-50%);cursor:ew-resize;touch-action:none}
.split-line:before{content:'';position:absolute;inset-block:0;width:1.5px;background:white;box-shadow:0 0 5px #000b}
.split-line svg{position:absolute;top:18%;left:0;z-index:1;width:25px;height:28px;color:#111317;background:white;border-radius:5px;padding:5px}
.zoom{height:42px;padding:0 14px;flex:none}
.zoom .tool{width:45px;font-variant-numeric:tabular-nums}
.zoom>span:first-child{white-space:nowrap;overflow:hidden}
.simulation{padding:13px 18px 15px;background:var(--nav);border-top:var(--line);flex:none}
.simulation .tool.on{color:var(--danger);background:var(--danger-glow)}
.sliders{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px 24px;margin-top:14px}
.sliders.setup{grid-template-columns:repeat(2,minmax(0,1fr))}.sliders.setup button{grid-column:1/-1}
.sliders :deep(.dial .spread){gap:2px}
.sliders :deep(.dial label){padding:0 4px}
.sliders :deep(.dial input[type=number]){width:37px}
.sliders :deep(.dial label small){font-size:10px}
@container preview (min-width:720px){
 .sliders{grid-template-columns:1.2fr 1.25fr .78fr 1fr}
}
@container preview (max-width:470px){
 .simulation{padding-inline:10px}.sliders{column-gap:14px}
 .previewbar{padding-inline:10px;gap:3px}.previewbar .tool{width:27px}.previewbar .tool span{display:none}
 .previewbar .icon{width:26px}
 .previewbar :deep(.choice>svg.lucide:first-child){display:none}.previewbar :deep(.choice:first-child select){padding-left:7px}
 .simulation button{gap:4px;padding-inline:5px}.simulation .row{gap:4px}
 .zoom{padding-inline:8px}
}
@container preview (max-width:415px){
 .simulation .tool svg{display:none}
 .simulation .row{gap:3px}.simulation .tool,.simulation .btn{padding-inline:4px}.simulation .btn svg{display:none}
 .sliders :deep(.dial label small){display:none}
 .previewbar .choice:first-child{min-width:0}
}
@media(max-height:730px){
 .previewbar{padding-block:5px}.zoom{height:34px}
 .simulation{padding-block:8px}.sliders{margin-top:7px;row-gap:4px}
 .sliders :deep(.dial){gap:0}
}
</style>
