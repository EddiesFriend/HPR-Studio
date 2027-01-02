<script setup lang="ts">
import {tr,text} from '../locale'
import {proofWidth} from '../quality'
import {ref,computed,onMounted,onBeforeUnmount,watch,nextTick} from 'vue'
import {Download,ArrowLeft,X,Split,ChevronRight,ChevronLeft,ZoomIn,ZoomOut,Scan,Fullscreen,PanelTop,Layers,Import,Play,Expand} from 'lucide-vue-next'
import {startExport,preview,db,mapping,prefs,remember,index,img,editor,showInspector,fail,edit,galleryKeys,galleryVersions,selectAsset,focusTick,nowPage,checked} from '../studio'
import {type Origin,type RefSpec,type Asset,type Variant,title,secondaryRef,kindName,versionName,fileOf,spec,originName,dimensions,clock,prettyBytes} from '../model'
import {collection} from '../navigation'
import Player from './Player.vue'
import {useGuides} from '../guides'
import {matchedFrame} from '../framing'
import type {Info} from '../model'
import Choice from './Choice.vue'
import PictureStage from './PictureStage.vue'
import VariantSelect from './VariantSelect.vue'
import Shot from './Shot.vue'
const initial=preview.value!
const area=ref<HTMLElement>(),film=ref<HTMLElement>()
const a=computed(()=>index.value.get(preview.value!.key)!)
const {layout,choices:layoutChoices,id:layoutKey}=useGuides(a)
const f=computed(()=>fileOf(a.value,preview.value?.variant))
const from=computed(()=>preview.value!.from)
const movie=computed(()=>a.value.kind==='video')
const graphic=computed(()=>['decal','extra','dashboard','plate'].includes(a.value.kind))
const ratio=computed(()=>graphic.value?(f.value.info.width/f.value.info.height||1):16/9)
const guides=ref(false),compare=ref(from.value!=='current'&&!movie.value),dx=ref(0),dy=ref(0),zoom=ref(1)
const scope=computed(()=>collection.includes(nowPage.value)&&galleryKeys.value.includes(a.value.key)&&!editor.value?galleryKeys.value:[])
const originList=computed(()=>{
 const v:{key:Origin,id?:string}[]=[{key:'current'}]
 if(f.value.draft)v.push({key:'draft'})
 if(f.value.baseline&&a.value.kind!=='extra')v.push({key:'baseline'})
 if(f.value.previous)v.push({key:'history',id:f.value.previous})
 if(f.value.stockCopy&&f.value.stock!==true)v.push({key:'stock'})
 if(initial.key===a.value.key&&initial.variant===f.value.variant&&initial.id){
  const idx=v.findIndex(x=>x.key===initial.from)
  const lead={key:initial.from,id:initial.id}
  if(idx>=0)v[idx]=lead;else v.push(lead)
 }
 return v
})
const inGame=ref(false),played=ref<Info>()
const info=computed(()=>played.value||(from.value==='draft'?f.value.draft?.info:from.value==='current'?f.value.info:undefined))
const thumb=computed(()=>img(f.value,movie.value?720:proofWidth(info.value),from.value,preview.value?.id?{id:preview.value.id}:{}))
const nativeZoom=ref(0),actual=ref(false)
const inspectable=computed(()=>a.value.kind==='decal'||a.value.kind==='loading')
const percent=computed(()=>Math.round(100*zoom.value/(inspectable.value&&nativeZoom.value||1)))
const byteSize=computed(()=>from.value==='current'?f.value.size:from.value==='draft'?f.value.draft?.size:undefined)
const caption=computed(()=>info.value?[dimensions(info.value),info.value.format||info.value.codec,inspectable.value&&byteSize.value?prettyBytes(byteSize.value):''].filter(Boolean).join(' · '):'')
const framing=computed(()=>movie.value?matchedFrame(db.value,f.value,info.value):undefined)
function original(i:Info){played.value=i}
watch(preview,()=>{played.value=undefined})
const offset=computed(()=>scope.value.indexOf(a.value.key))
const strip=computed(()=>{
 if(scope.value.length<2)return []
 const n=scope.value.length
 const start=Math.min(Math.max(0,n-13),Math.max(0,offset.value-6))
 return scope.value.slice(start,start+13).map(k=>index.value.get(k)!)
})
function documentFullscreen(){void area.value?.querySelector('.stage')?.requestFullscreen().catch(fail)}
function exitScreen(){if(document.fullscreenElement)document.exitFullscreen().catch(fail)}
function reset(){dx.value=dy.value=0;zoom.value=1;actual.value=false}
function measure(value:number){
 nativeZoom.value=value
 if(value&&actual.value)zoom.value=value
}
function oneToOne(){
 if(actual.value){reset();return}
 if(nativeZoom.value>0){actual.value=true;zoom.value=nativeZoom.value;dx.value=dy.value=0}
}
function close(){preview.value=undefined}
function change(v:Origin,id?:string){preview.value=spec(f.value,v,id);if(v==='current')compare.value=false}
function moveTo(x:Asset,v?:Variant){
 const resolved=fileOf(x,v||galleryVersions.value.get(x.key)||prefs.defaultMovie as Variant)
 preview.value=spec(resolved);remember(resolved)
 if(scope.value.length){selectAsset(x,resolved.variant,showInspector.value);focusTick.value++}
 compare.value=false;guides.value=guides.value&&x.kind==='loading';reset()
}
function step(n:number){
 const keys=scope.value
 if(keys.length>1)moveTo(index.value.get(keys[(offset.value+keys.length+n)%keys.length])!)
}
function scale(factor:number){
 actual.value=false
 zoom.value=Math.min(8,Math.max(1,zoom.value*factor));if(zoom.value<=1)reset()
}
function pan(e:PointerEvent){
 const el=e.currentTarget as HTMLDivElement
 if(zoom.value<=1)return
 el.setPointerCapture(e.pointerId)
 const l=dx.value-e.clientX,t=dy.value-e.clientY
 el.onpointermove=q=>{
  const maxX=el.clientWidth*(zoom.value-.5)/2,maxY=el.clientHeight*(zoom.value-.5)/2
  dx.value=Math.max(-maxX,Math.min(maxX,l+q.clientX));dy.value=Math.max(-maxY,Math.min(maxY,t+q.clientY))
 }
 el.onlostpointercapture=()=>el.onpointermove=null
}
function keys(e:KeyboardEvent){
 if(e.defaultPrevented||document.fullscreenElement||document.querySelector('.scrim'))return
 if(e.key==='Escape'){e.stopImmediatePropagation();close();return}
 if(movie.value||(e.target as Element)?.closest('input,textarea,select,.vertical-rule'))return
 switch(e.key){
  case 'ArrowLeft':step(-1);break
  case 'ArrowRight':step(1);break
  case ' ':e.preventDefault();close();break
  case '0':reset();break
  case '=':case '+':scale(1.25);break
  case '-':scale(.8);break
  default:return
 }
}
watch(offset,async()=>{await nextTick();film.value?.querySelector('.chosen')?.scrollIntoView({block:'nearest',inline:'center'})},{immediate:true})
onMounted(()=>{area.value?.focus();window.addEventListener('keydown',keys)})
onBeforeUnmount(()=>window.removeEventListener('keydown',keys))
</script>
<template>
 <div class="viewer" ref="area" tabindex="-1">
  <header class="row">
   <button class="tool" @click="close"><ArrowLeft/>{{tr("返回")}}</button><span class="sep"/>
   <div class="row grow"><b class="ellipsis">{{title(a)}}</b><small v-if="secondaryRef(a)" class="race quiet">{{a.ref}}</small></div>
   <VariantSelect v-if="movie" :asset="a" :chosen="f.variant" @change="v=>moveTo(a,v)"/>
   <div class="segment" v-if="originList.length>1">
    <button v-for="o in originList" :key="o.key" :class="{active:from===o.key}" @click="change(o.key,o.id)">{{originName[o.key]}}</button>
   </div>
   <button class="icon" v-if="a.kind!=='extra'&&!f.error" :title="tr('导出所看版本')" @click="startExport([preview!])" data-view-export><Download/></button>
   <button v-if="a.kind!=='extra'&&!f.error&&!editor" class="btn small" @click="edit(f)" :title="a.kind==='plate'?text('车牌设计器','Plate Designer'):a.kind==='dashboard'?tr('仪表盘设计器'):tr('导入新素材')"><Import/>{{a.kind==='plate'?text('车牌设计器','Plate Designer'):a.kind==='dashboard'?tr('仪表盘设计器'):text('导入','Import')}}</button>
  </header>
  <div class="stage grow" @dblclick="!movie&&exitScreen()">
   <Player v-if="movie" :resource="preview!" :poster="thumb" :screen-frame="inGame?framing:undefined" @loaded="original"/>
   <PictureStage v-else :ratio="ratio" :url="thumb" :decal="graphic" :zoom="zoom" :dx="dx" :dy="dy" :guides="guides" :layout="layout" :compare="compare&&from!=='current'" :current="img(f,proofWidth(f.info))" @native="measure" @drag="pan" @zoom="e=>scale(e.deltaY<0?1.15:1/1.15)"/>
  </div>
  <div class="spread summary">
   <div class="row subtle small grow">
    <span>{{kindName[a.kind]}}</span>
    <span v-if="caption" class="muted race ellipsis" :title="caption">{{caption}}</span>
    <span v-if="a.kind==='loading'" class="ellipsis" :class="guides&&mapping.guide?'accent':'quiet'" :title="mapping.guide">{{guides&&mapping.guide?tr('接管时布局参考'):tr('以 16∶9 显示')}}</span>
   </div>
   <button v-if="framing" class="tool" data-screen-view :class="{on:inGame}" :aria-pressed="inGame" :title="framing.description+tr('。其他显示比例可能不同。')" @click="inGame=!inGame"><Scan/>{{tr("游戏取景 · 16∶9")}}</button>
   <template v-if="!movie">
    <button class="tool" :class="{on:compare}" v-if="from!=='current'" @click="compare=!compare"><Split/>{{tr("与当前对比")}}</button>
    <Choice v-if="guides&&layoutChoices.length>1" v-model="layoutKey" :options="layoutChoices" :label="tr('面板布局')" class="guide-select"/>
    <button class="tool" :class="{on:guides}" v-if="a.kind==='loading'" @click="guides=!guides"><PanelTop/>{{tr("遮挡区")}}</button>
    <div class="row gap4">
     <button v-if="inspectable" data-native-zoom class="tool small race" :disabled="!nativeZoom" :class="{on:actual}" :aria-pressed="actual"
      :title="text('解码后预览图的每个像素对应一个屏幕像素','One screen pixel per decoded preview pixel')" @click="oneToOne">1:1</button>
     <button class="icon small" :title="tr('缩小')" :disabled="zoom<=1" @click="scale(.8)"><ZoomOut/></button>
     <button class="tool small race" @click="reset" :title="tr('还原视图')">{{zoom===1&&!actual?tr('适应'):percent+'%'}}</button>
     <button class="icon small" :title="tr('放大')" :disabled="zoom>=8" @click="scale(1.25)"><ZoomIn/></button>
     <button class="icon" :title="tr('全屏 · 双击空白区域退出')" @click="documentFullscreen"><Expand/></button>
    </div>
   </template>
   <div class="row gap6" v-if="scope.length>1">
    <span class="sep"/>
    <button class="icon" :title="tr('上一项')" @click="step(-1)"><ChevronLeft/></button>
    <span class="race small">{{offset+1}} / {{scope.length}}</span>
    <button class="icon" :title="tr('下一项')" @click="step(1)"><ChevronRight/></button>
   </div>
  </div>
  <div ref="film" class="filmstrip row" v-if="strip.length">
   <button v-for="asset in strip" :key="asset.key" :class="{chosen:asset.key===a.key}" @click="moveTo(asset)" :data-film="asset.key" :title="title(asset,galleryVersions.get(asset.key))"><Shot :f="fileOf(asset,galleryVersions.get(asset.key))" :width="160" foreground/></button>
  </div>
 </div>
</template>
<style scoped>
.viewer{position:absolute;inset:var(--bar) 0 0;background:var(--bg);display:flex;flex-direction:column;z-index:30;outline:none}
.viewer header,.summary{min-height:52px;flex:none;padding:7px 18px;background:var(--nav);gap:12px}
.viewer header{border-bottom:var(--line)}
.summary{border-top:var(--line)}.guide-select{flex:none}.summary:has(.guide-select) .quiet{display:none}
@media(max-width:1060px){.summary:has(.guide-select) .subtle>*{display:none}.summary:has(.guide-select) .row{gap:2px}.summary:has(.guide-select) .tool{padding-inline:7px}}
.stage{background:#0f1012;padding:16px}
.stage:has(.player){padding:0}
.stage:fullscreen{padding:0;background:black}
.filmstrip{justify-content:center;gap:9px;padding:11px;background:var(--nav);border-top:var(--line)}
.filmstrip button{width:clamp(44px,6.7vw,128px);overflow:hidden;border-radius:5px;opacity:.65}
.filmstrip .shot{width:100%;aspect-ratio:16/9;border-radius:4px}
.filmstrip button:hover,.filmstrip button.chosen{opacity:1}
.filmstrip .chosen{outline:2px solid var(--brand);outline-offset:2px}
@media(max-height:625px){.viewer header,.summary{min-height:41px;gap:7px;padding:4px 11px}.filmstrip{display:none}.stage{padding:7px}}
</style>
