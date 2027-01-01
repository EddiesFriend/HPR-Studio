<script setup lang="ts">
import {tr} from '../locale'
import {computed,onBeforeUnmount,onMounted,ref,watch,type CSSProperties} from 'vue'
import {LoaderCircle,Play,Pause,Volume2,VolumeX,Maximize,Minimize,Repeat,RefreshCw,FastForward,ChevronFirst,ChevronLast,VideoOff} from 'lucide-vue-next'
import {api} from '../api'
import {run,cancelJob,fail,db,configuring,radSetup} from '../studio'
import {clock,type Info,type Job,type RefSpec,type Framing} from '../model'
import {projection,innerBox} from '../framing'
const p=defineProps<{resource:RefSpec,poster:string,screenFrame?:Framing,conform?:Framing,frameStyle?:CSSProperties,ratio?:number,trim?:{start:number,end:number},edit?:boolean,muted?:boolean}>()
const emit=defineEmits<{time:[n:number],loaded:[data:Info,sha:string],zoom:[e:WheelEvent],drag:[e:PointerEvent]}>()
const area=ref<HTMLDivElement>(),player=ref<HTMLVideoElement>(),id=ref(''),url=ref(''),issue=ref(''),time=ref(0)
const canPlay=ref(false),playing=ref(false),repeat=ref(false),muted=ref(true),volume=ref(.7),duration=ref(0),currentInfo=ref<Info>()
const screen=ref(false),timeline=ref<HTMLInputElement>()
const progress=ref<Job>()
const measured=computed(()=>!!progress.value&&!progress.value.finished&&progress.value.progress>0)
// The encoder may include its own phase percentage in the detail string.
const hint=computed(()=>progress.value?.detail.replace(/\s+\d+(?:\.\d+)?%\s*$/,'')||(url.value?tr('正在载入画面和时间轴'):tr('首次打开需要生成本地预览。')))
const missingRad=computed(()=>!db.value?.rad&&issue.value.includes('RAD Video Tools'))
async function configure(automatic:boolean){
 if(document.fullscreenElement)await document.exitFullscreen()
 await radSetup(automatic)
}
const aspect=computed(()=>p.screenFrame?16/9:p.ratio||(currentInfo.value?currentInfo.value.width/currentInfo.value.height:16/9))
const stageStyle=computed(()=>({aspectRatio:String(aspect.value),width:'min(100cqw,'+100*aspect.value+'cqh)'}))
const from=computed(()=>p.trim?.start||0)
const to=computed(()=>Math.min(p.trim?.end||duration.value,duration.value))
let seq=0,anim=0
const seeking=ref(false)
function stop(){
 seq++
 if(id.value&&!url.value)void cancelJob(id.value,true).catch(()=>{})
 id.value='';progress.value=undefined
 if(player.value){player.value.pause();player.value.removeAttribute('src');player.value.load()}
 if(url.value)void api('unpin',{url:url.value}).catch(()=>{})
 url.value=''
 cancelAnimationFrame(anim)
 playing.value=canPlay.value=seeking.value=false;time.value=duration.value=0
}
async function load(){
 stop();const rev=seq;url.value='';issue.value='';currentInfo.value=undefined
 try{
  const result=await run<{url:string,info:Info,original:Info,sha:string}>('play',p.resource,{onId:v=>{
    if(seq===rev)id.value=v
    else void cancelJob(v,true).catch(()=>{})
  },onProgress:j=>{if(seq===rev)progress.value=j}})
  if(rev===seq){url.value=result.url;currentInfo.value=result.info;emit('loaded',result.original,result.sha)}
  else void api('unpin',{url:result.url}).catch(()=>{})
 }catch(err){if(seq===rev)issue.value=(err as any).handled?tr('预览已取消'):(err as Error).message}
 finally{if(seq===rev){id.value='';progress.value=undefined}}
}
function metadata(){
 const v=player.value
 if(!v)return
 duration.value=v.duration;v.volume=volume.value
 if(from.value)v.currentTime=from.value
 canPlay.value=true
 if(!p.edit)void v.play().catch(()=>{})
}
function jump(t:number){
 const v=player.value
 if(!v||!Number.isFinite(t))return
 time.value=v.currentTime=Math.max(0,Math.min(duration.value,t))
 emit('time',time.value)
}
function frameStep(offset:number){
 const v=player.value
 if(!v||!canPlay.value)return
 v.pause()
 const fps=currentInfo.value?.fps||30
 const n=Math.round(v.currentTime*fps)+offset
 jump(Math.min(Math.max(0,n)/fps,Math.max(0,duration.value-.5/fps)))
}
function toggle(){
 const v=player.value;if(!v||!canPlay.value)return
 if(v.paused){
  if(v.currentTime>=to.value-.02||v.currentTime<from.value)jump(from.value)
  void v.play().catch(fail)
 }else v.pause()
}
function frame(){
 const v=player.value
 if(!v)return
 if(!seeking.value){
  if(!v.paused&&to.value&&v.currentTime>=to.value){
   if(repeat.value){jump(from.value)}else{v.pause();jump(to.value)}
  }
  time.value=v.currentTime;emit('time',time.value)
 }
 if(!v.paused)anim=requestAnimationFrame(frame)
}
function onseek(){cancelAnimationFrame(anim);frame()}
function onplay(){playing.value=true;cancelAnimationFrame(anim);anim=requestAnimationFrame(frame)}
function onpause(){playing.value=false;cancelAnimationFrame(anim)}
function onend(){onpause();if(repeat.value){jump(from.value);player.value?.play().catch(fail)}}
function changeVolume(e:Event){volume.value=+(e.target as HTMLInputElement).value;if(player.value)player.value.volume=volume.value;muted.value=!volume.value}
async function fullscreen(){
 try{if(!document.fullscreenElement)await area.value!.requestFullscreen();else await document.exitFullscreen()}catch(e){fail(e)}
}
function onScreen(){screen.value=!!document.fullscreenElement}
function keys(e:KeyboardEvent){
 if(e.defaultPrevented||e.isComposing||e.ctrlKey||e.altKey||e.metaKey||document.querySelector('.scrim'))return
 // The timeline retains focus after scrubbing. Its native 1 ms step is
 // for pointer precision, not keyboard frame stepping. Leave volume alone.
 if(e.target!==timeline.value&&(e.target as HTMLElement)?.closest('input,select,textarea,[contenteditable]'))return
 switch(e.key.toLowerCase()){
  case ' ':toggle();break
  case 'arrowleft':e.shiftKey?frameStep(-1):jump(time.value-5);break
  case 'arrowright':e.shiftKey?frameStep(1):jump(time.value+5);break
  case ',':frameStep(-1);break
  case '.':frameStep(1);break
  case 'f':fullscreen();break
  case 'm':muted.value=!muted.value;break
  default:return
 }
 e.preventDefault()
}
watch(()=>JSON.stringify(p.resource),load,{immediate:true})
watch(()=>db.value?.rad,(rad,previous)=>{if(rad&&!previous&&issue.value.includes('RAD Video Tools'))void load()})
watch(()=>p.muted,x=>muted.value=x!==false,{immediate:true})
onMounted(()=>{document.addEventListener('fullscreenchange',onScreen);window.addEventListener('keydown',keys)})
onBeforeUnmount(()=>{stop();document.removeEventListener('fullscreenchange',onScreen);window.removeEventListener('keydown',keys)})
defineExpose({jump,toggle,load})
</script>
<template>
 <div class="player" ref="area">
  <div class="video-bed grow" @dblclick="!edit&&fullscreen()">
   <div class="film-frame" :class="{adjust:edit}" :style="stageStyle" @click="!edit&&toggle()" @pointerdown="$emit('drag',$event)" @wheel.prevent="$emit('zoom',$event)">
    <div class="video-plane" :style="projection(screenFrame)">
     <div class="video-plane" :style="innerBox(conform)">
      <img v-if="!canPlay&&!missingRad" :key="poster" :src="poster" :style="frameStyle" alt=""/>
    <video v-if="url" :key="url" ref="player" :style="frameStyle" :src="url" preload="auto" playsinline :muted="muted"
     @loadedmetadata="metadata" @play="onplay" @pause="onpause" @ended="onend" @seeked="onseek"
     @error="issue=tr('当前系统无法播放预览，请检查 WebView2 和 Windows 媒体组件。')"/>
     </div>
    </div>
    <slot/>
   </div>
   <div class="player-load center" v-if="!canPlay||issue">
    <div class="stack gap12">
     <template v-if="missingRad">
      <b>{{tr("配置视频预览")}}</b><p>{{tr("这段 Bink 2 视频需要 RAD Video Tools，可选择已有的 radvideo64.exe。")}}</p>
      <div class="cluster"><button class="btn small primary" @click="configure(false)" :disabled="configuring">{{tr("选择已有工具")}}</button>
      <button class="btn small" @click="configure(true)" :disabled="configuring">{{tr("下载并配置")}}</button></div>
     </template>
     <template v-else-if="issue"><VideoOff/><p>{{issue}}</p><button class="btn small" @click="load"><RefreshCw/>{{tr("重试预览")}}</button></template>
     <template v-else>
      <div class="row"><LoaderCircle class="spinner accent"/>{{url?tr('正在打开视频'):progress?.title||tr('正在准备预览')}}<span class="grow"/><b v-if="measured&&progress" class="mono">{{Math.floor(progress.progress*100)}}%</b></div>
      <div class="progress" v-if="measured&&progress"><i :style="{width:100*progress.progress+'%'}"/></div>
      <div class="spread"><small class="muted ellipsis">{{hint}}</small><button v-if="progress?.canCancel" class="link" @click="cancelJob(id)">{{tr("取消")}}</button></div>
     </template>
    </div>
   </div>
   <button v-if="canPlay&&!playing&&!edit&&time===0" class="big-play" :title="tr('播放')" @click="toggle"><Play fill="currentColor"/></button>
  </div>
  <div class="player-tools stack gap6">
   <div class="scrub" :class="{trim:trim}">
    <div class="rail"><i :style="{width:100*time/(duration||1)+'%'}"/><b v-if="trim" :style="{left:100*from/(duration||1)+'%',right:100*(1-to/(duration||1))+'%'}"/></div>
    <input ref="timeline" :aria-label="tr('视频时间轴')" aria-keyshortcuts="Shift+ArrowLeft Shift+ArrowRight" :aria-valuetext="time.toFixed(3)+tr(' 秒')" type="range" min="0" :max="duration||1" :value="time" step=".001" :disabled="!canPlay" @input="jump(+($event.target as HTMLInputElement).value)" @pointerdown="seeking=true" @pointerup="seeking=false" @pointercancel="seeking=false" @lostpointercapture="seeking=false"/>
   </div>
   <div class="row gap8">
    <button class="icon" :disabled="!canPlay" data-play :title="playing?tr('暂停  Space'):tr('播放  Space')" @click="toggle"><Pause v-if="playing" fill="currentColor"/><Play v-else fill="currentColor"/></button>
    <span class="race time" :title="tr('预览位置 ')+time.toFixed(3)+tr(' 秒 · Shift + 方向键逐帧')">{{clock(time,true)}} <span class="quiet">/ {{clock(duration,true)}}</span></span>
    <div class="row gap4 frame-pair">
     <button class="icon small" :disabled="!canPlay" data-frame-prev :title="tr('上一预览帧  Shift + ←')" @click="frameStep(-1)"><ChevronFirst/></button>
     <button class="icon small" :disabled="!canPlay" data-frame-next :title="tr('下一预览帧  Shift + →')" @click="frameStep(1)"><ChevronLast/></button>
    </div>
    <span class="grow"/>
    <button class="icon" :class="{on:repeat}" :disabled="!canPlay" :title="tr('循环播放')" @click="repeat=!repeat"><Repeat/></button>
    <div v-if="currentInfo?.audio" class="row gap4">
     <button class="icon" @click="muted=!muted" :title="muted?tr('取消静音  M'):tr('静音  M')"><VolumeX v-if="muted"/><Volume2 v-else/></button>
     <input :aria-label="tr('预览音量')" class="volume" type="range" min="0" max="1" step=".01" :value="muted?0:volume" @input="changeVolume"/>
    </div>
    <button v-else-if="canPlay" class="icon" :title="tr('该视频没有内嵌音轨')" disabled><VolumeX/></button>
    <button class="icon" :title="screen?tr('退出全屏  Esc'):tr('全屏  F')" data-full @click="fullscreen"><Minimize v-if="screen"/><Maximize v-else/></button>
   </div>
  </div>
 </div>
</template>
<style scoped>
.player{display:flex;flex-direction:column;min-height:0;min-width:0;width:100%;height:100%;background:#0c0d0f;position:relative}
.video-bed{position:relative;display:grid;place-items:center;container-type:size;overflow:hidden}
.video-plane{position:absolute;top:0;left:0;width:100%;height:100%;overflow:hidden;pointer-events:none}
.film-frame{background:black;position:relative;overflow:hidden;cursor:pointer}
.film-frame.adjust{cursor:grab;touch-action:none}.film-frame.adjust:active{cursor:grabbing}
video,.film-frame img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;pointer-events:none;max-width:none}
.player-load{position:absolute;inset:0;background:#0005}
.player-load .stack{background:#191a1eee;padding:18px 22px;border-radius:9px;width:min(375px,88%);max-height:96%;overflow:auto;box-shadow:0 12px 30px #0007}
.player-load p{font-size:.93rem;color:var(--body)}
.big-play{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);border-radius:50%;background:#08090aae;border:1px solid #fff5;width:62px;height:62px;color:white}
.big-play svg{width:23px;height:23px;margin-left:3px}
.big-play:hover{background:#141517ee;border-color:white}
.player-tools{padding:4px 22px 11px;flex:none;background:#151618}
.player:fullscreen{background:black}
.player:fullscreen .player-tools{padding-inline:4vw;padding-block:7px 19px}
.player-tools .icon{color:var(--ink)}
.player-tools .icon.on{color:var(--accent)}
.time{font-size:14px;letter-spacing:.04em;font-variant-numeric:tabular-nums}
.volume{max-width:80px}
.scrub{position:relative;height:18px}
.scrub input{position:absolute;inset:0}
.scrub input::-webkit-slider-runnable-track{background:transparent}
.rail{position:absolute;top:8px;width:100%;height:3px;pointer-events:none;background:var(--rim);border-radius:12px}
.rail i{position:absolute;inset:0 auto 0 0;background:var(--brand);border-radius:inherit}
.rail b{position:absolute;top:-5px;bottom:-5px;background:var(--glow);border-inline:2px solid var(--accent)}
@media(max-height:615px){.player-tools{gap:1px;padding:3px 12px 7px}}
</style>
