<script setup lang="ts">
import {tr} from '../locale'
import {computed,ref,watch,onMounted,onBeforeUnmount,type CSSProperties} from 'vue'
import {ImageOff,ChevronsLeftRight} from 'lucide-vue-next'
import {prefs} from '../studio'
import type {GuideLayout} from '../model'
const p=defineProps<{url:string,ratio:number,current?:string,matte?:string,decal?:boolean,compare?:boolean,guides?:boolean,layout?:GuideLayout,editing?:boolean,
 frameStyle?:CSSProperties,zoom?:number,dx?:number,dy?:number,thirds?:boolean}>()
const emit=defineEmits<{drag:[e:PointerEvent],zoom:[e:WheelEvent],native:[ratio:number]}>()
const masks=computed(()=>(p.layout?.areas||[]).map(area=>{
 const ps=area.points
 const xs=ps.map(v=>v[0]),ys=ps.map(v=>v[1])
 const [left,right,top,bottom]=[Math.min(...xs),Math.max(...xs),Math.min(...ys),Math.max(...ys)]
 return {points:ps.map(pair=>pair.join(',')).join(' '),label:area.name,
         optional:area.optional,x:(left+right)/2,y:(top+bottom)/2,
         size:Math.min(20,(bottom-top)*.54,(right-left)*.84/(area.name.length+1))}
}))
const edges=ref(46)
const bad=ref(false)
watch(()=>p.url,()=>{bad.value=false;pixelWidth=0;emit('native',0)})
const shape=computed(()=>({
 aspectRatio:String(p.ratio),width:'min(100cqw,'+100*p.ratio+'cqh)',
 backgroundColor:p.decal?undefined:p.matte||'#000',
 transform:'translate('+(p.dx||0)+'px,'+(p.dy||0)+'px) scale('+(p.zoom||1)+')',
 '--line-scale':1/(p.zoom||1)
}))
const frame=ref<HTMLDivElement>()
let pixelWidth=0,observer:ResizeObserver|undefined
function measure(){
 const width=frame.value?.getBoundingClientRect().width
 if(width&&pixelWidth)emit('native',pixelWidth*(p.zoom||1)/(width*window.devicePixelRatio))
}
function loaded(e:Event){
 bad.value=false
 pixelWidth=(e.currentTarget as HTMLImageElement).naturalWidth
 measure()
}
onMounted(()=>{
 if(!frame.value||p.zoom===undefined)return
 observer=new ResizeObserver(measure)
 observer.observe(frame.value)
 window.addEventListener('resize',measure)
})
onBeforeUnmount(()=>{observer?.disconnect();window.removeEventListener('resize',measure)})
function slide(e:PointerEvent){
 const r=frame.value!.getBoundingClientRect()
 edges.value=Math.min(99,Math.max(1,(e.clientX-r.left)/r.width*100))
}
function startSplit(e:PointerEvent){
 const t=e.currentTarget as HTMLElement;t.setPointerCapture(e.pointerId)
 slide(e)
 t.onpointermove=slide;t.onlostpointercapture=()=>t.onpointermove=null
}
</script>
<template>
 <div class="art-bed" @wheel.prevent="$emit('zoom',$event)">
  <div class="art" ref="frame" :class="[decal?'checker '+prefs.checker:'',{draggable:editing||zoom&&zoom>1}]" :style="shape" @pointerdown="$emit('drag',$event)">
   <img :key="url" :src="url" :style="frameStyle" @error="bad=true" @load="loaded" alt=""/>
   <div v-if="bad" class="center gap8 muted"><ImageOff/>{{tr("预览不可用，请检查文件或切换版本")}}</div>
   <div v-if="compare&&current" class="before" :class="[decal?'checker '+prefs.checker:'']" :style="{clipPath:'inset(0 '+(100-edges)+'% 0 0)'}">
    <img :key="current" :src="current" :alt="tr('当前使用')"/>
   </div>
   <div v-if="thirds" class="thirds"></div>
   <svg v-if="guides&&layout" class="guides data-guides" viewBox="0 0 1280 720" :aria-label="layout.name+tr(' · 游戏面板范围参考')">
    <rect v-if="layout.top" width="1280" :height="layout.top"/>
    <rect v-if="layout.bottom<720" :y="layout.bottom" width="1280" :height="720-layout.bottom"/>
    <g text-anchor="middle" dominant-baseline="middle">
     <text v-if="layout.top" x="640" :y="layout.top/2">{{layout.name}} {{tr("· 面板范围参考")}}</text>
     <text v-if="layout.bottom<720" x="640" :y="(720+layout.bottom)/2">{{tr("下边缘")}}</text>
     <g v-for="m in masks" :key="m.label" :class="{conditional:m.optional}">
      <polygon :points="m.points"/>
      <text v-if="m.size>=10" :style="{fontSize:m.size+'px'}" :x="m.x" :y="m.y">{{m.label}}{{m.optional?' *':''}}</text>
     </g>
    </g>
   </svg>
   <svg v-else-if="guides" class="guides" viewBox="0 0 2560 1440" :aria-label="tr('游戏界面遮挡参考线')">
    <rect width="2560" height="200"/><rect y="1240" width="2560" height="200"/>
    <path d="M0 252H1340L1259 468H0Z M0 492H1250L1168 672H0Z M1790 1190L1850 1038H2560V1190Z"/>
    <g text-anchor="middle">
     <text x="1280" y="110">{{tr("上边缘")}}</text><text x="1280" y="1350">{{tr("下边缘")}}</text>
     <text x="640" y="378">{{tr("赛事信息")}}</text><text x="588" y="595">{{tr("奖励")}}</text><text x="2192" y="1130">{{tr("提示")}}</text>
    </g>
   </svg>
   <template v-if="compare&&current">
    <span class="tag left">{{tr("当前使用")}}</span><span class="tag right">{{editing?tr('导入构图'):tr('所选版本')}}</span>
    <button class="vertical-rule" :style="{left:edges+'%'}" @pointerdown.stop="startSplit"
     @keydown.right.stop.prevent="edges=Math.min(99,edges+2)" @keydown.left.stop.prevent="edges=Math.max(1,edges-2)" :title="tr('左右拖动以比较')">
     <span><ChevronsLeftRight/></span>
    </button>
   </template>
  </div>
 </div>
</template>
<style scoped>
.art-bed{width:100%;height:100%;container-type:size;display:grid;place-items:center;overflow:hidden;position:relative}
.art{position:relative;overflow:hidden;touch-action:none;box-shadow:0 4px 36px #0006}
.art.draggable{cursor:grab}.art.draggable:active{cursor:grabbing}
.art img,.guides,.before,.thirds{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.art img{max-width:none;object-fit:contain}
.before:not(.checker){background:black}
.art .center{height:100%;padding:16px}
.guides path,.guides rect{stroke:#ffbe739e;stroke-width:3px;fill:#080a0ca1}
.guides rect{fill:#000b}
.guides text{font:500 40px "Microsoft YaHei UI",sans-serif;fill:#ffdbaf;letter-spacing:4px}
.data-guides polygon,.data-guides rect{stroke:#ffbe739e;stroke-width:1.5px;fill:#080a0caa}
.data-guides rect{fill:#000c}
.data-guides .conditional polygon{stroke-dasharray:7 5;fill:#080a0c46}
.data-guides text{font-size:20px;letter-spacing:1.5px;paint-order:stroke;stroke:#14100baa;stroke-width:2.2px}
.thirds{background:linear-gradient(to right, transparent calc(100% - 1px),#ffffff65 100%) 0 0/33.3333% 100%,linear-gradient(to bottom, transparent calc(100% - 1px),#ffffff65 100%) 0 0/100% 33.3333%}
.tag{position:absolute;top:14px;padding:4px 10px;color:#fff;background:#0d0e11b3;border-radius:5px;font-size:12px;pointer-events:none}
.tag.left{left:14px}.tag.right{right:14px}
.vertical-rule{position:absolute;top:0;height:100%;width:27px;transform:translateX(-50%) scaleX(var(--line-scale));cursor:ew-resize;touch-action:none}
.vertical-rule:before{position:absolute;top:0;bottom:0;width:2px;background:white;box-shadow:0 0 6px #0006;content:""}
.vertical-rule span{display:grid;place-items:center;border-radius:50%;background:white;color:#111316;width:27px;height:29px;box-shadow:0 1px 6px #0007;position:relative;transform:scaleY(var(--line-scale))}
</style>
