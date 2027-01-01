<script lang="ts">
// A cold Bink library can queue dozens of RAD reads before the first media
// range request. Keep local connections free for playback and user actions.
const strips = new Set<() => void>()
const covers = new Set<() => void>()
const active = new Set<() => void>()
function schedule(start:() => void,foreground:boolean){
 const waiting=foreground?strips:covers
 function drain(){
  while(active.size<3 && (strips.size||covers.size)){
   const queue=strips.size?strips:covers
   const first=queue.values().next().value!
   queue.delete(first)
   active.add(first)
   first()
  }
 }
 waiting.add(start)
 drain()
 return ()=>{
  waiting.delete(start)
  if(active.delete(start))drain()
 }
}
</script>
<script setup lang="ts">
import {tr} from '../locale'
import {computed,ref,watch} from 'vue'
import {ImageOff,Play,Film} from 'lucide-vue-next'
import {prefs,img,db} from '../studio'
import type {FileItem,Origin} from '../model'
const props=withDefaults(defineProps<{f:FileItem,width?:number,from?:Origin,extra?:Record<string,string>,plain?:boolean,eager?:boolean,foreground?:boolean,play?:boolean,alt?:string}>(),{width:480,from:'current'})
const error=ref(false),ready=ref(false)
const url=computed(()=>img(props.f,props.width,props.from,props.extra||{}))
const transparent=computed(()=>['d','a'].includes(props.f.key[0]))
const needsDecoder=computed(()=>!db.value?.rad&&(props.from==='current'?props.f.info:props.from==='draft'?props.f.draft?.info:null)?.codec==='KB2j')
watch([url,needsDecoder],()=>{ready.value=false;error.value=false})
const box=ref<HTMLElement>()
const limited=computed(()=>props.f.key[0]==='v'&&!props.eager)
const admitted=ref('')
let release:(()=>void)|undefined
watch([url,limited,needsDecoder,box],([path,queued,missing,el],_,cleanup)=>{
 admitted.value=''
 if(!queued||missing||!el)return
 // Observe before admission. A native lazy image below the fold could hold
 // an active slot indefinitely. Keep off-screen, unmounted or changed rows out.
 let disposed=false
 const observer=new IntersectionObserver(entries=>{
  if(disposed||!entries.at(-1)?.isIntersecting)return
  observer.disconnect()
  release=schedule(()=>{admitted.value=path},!!props.foreground)
 },{rootMargin:'220px'})
 observer.observe(el)
 cleanup(()=>{disposed=true;observer.disconnect();release?.();release=undefined})
},{immediate:true})
function complete(event:Event,ok:boolean){
 if((event.currentTarget as HTMLImageElement).getAttribute('src')!==url.value)return
 release?.()
 release=undefined
 ready.value=ok
 error.value=!ok
}
</script>
<template>
 <div ref="box" :class="['shot',transparent&&!plain?'decal-shot checker '+prefs.checker:'',{'shot-error':error&&!needsDecoder,'shot-wait':!ready&&!error&&!needsDecoder,'needs-decoder':needsDecoder}]">
  <span v-if="needsDecoder" class="rad-preview" :title="tr('预览 Bink 2 需要配置 RAD Video Tools')" :aria-label="tr('配置 RAD 后可预览')"><Film/><small>{{tr("需要 RAD")}}</small></span>
  <img v-else-if="!error&&(!limited||admitted===url)" :key="url" :class="{ready}" :src="url" :loading="eager||limited?'eager':'lazy'" :fetchpriority="eager?'auto':'low'" decoding="async" :alt="alt||''" @error="complete($event,false)" @load="complete($event,true)"/>
  <ImageOff v-else-if="error" :aria-label="tr('预览不可用')" class="quiet"/>
  <i v-if="play&&ready" class="playmark"><Play fill="currentColor"/></i>
  <slot/>
 </div>
</template>
<style>
.shot{position:relative;display:grid;place-items:center;overflow:hidden;isolation:isolate;background-color:#232428;flex:none;width:100%;aspect-ratio:16/9;border-radius:var(--corner)}
.shot:not(.checker,.shot-error):after{content:"";position:absolute;inset:0;box-shadow:inset 0 0 0 1px #ffffff0d;border-radius:inherit;pointer-events:none}
.shot>img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:0;transition:opacity .16s,transform .27s var(--easing)}
.shot>img.ready{opacity:1}
.shot.needs-decoder{container-type:inline-size;background:linear-gradient(142deg,#343a43,#20252b 80%)}
.rad-preview{display:flex;align-items:center;justify-content:center;gap:7px;color:#b8c2cd}
.rad-preview small{font-size:.83rem}
.rad-preview svg.lucide{width:18px;height:18px}
@container(max-width:135px){.rad-preview small{display:none}}
.shot.decal-shot{aspect-ratio:1;--tile:10px}
.shot.decal-shot>img{object-fit:contain;padding:9%}
.shot.shot-error{background:#27282b}
.shot-wait:before{position:absolute;inset:0;content:"";background:linear-gradient(105deg,transparent 0%,#ffffff08 45%,transparent 90%);animation:loadshot 1.45s ease infinite}
@keyframes loadshot{from{transform:translateX(-100%)}to{transform:translateX(100%)}}
.playmark{width:41px;height:41px;border-radius:50%;background:#101214a6;border:1px solid #fff6;color:#fff;display:grid;place-items:center;z-index:1;transition:transform .2s}
.playmark svg.lucide{margin-left:2px;width:17px}
button:hover .playmark{transform:scale(1.08);background:#0b0c0ee0}
</style>