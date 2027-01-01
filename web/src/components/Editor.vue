<script setup lang="ts">
import {tr} from '../locale'
import {ref,reactive,computed,watch,onMounted,onBeforeUnmount} from 'vue'
import {ArrowLeft,ArrowRight,ArrowRightLeft,Eye,Clapperboard,RefreshCw,RotateCw,RotateCcw,Scan,Image,Grid2X2,Move,MoveHorizontal,
 PanelTop,Split,ChevronDown,CircleHelp,Check,FileCheck,LoaderCircle,TriangleAlert,Info,MonitorPlay,Undo2,Redo2,Scissors,
 Minimize2,FileVideo,Layers3,FolderOpen,ShieldCheck} from 'lucide-vue-next'
import {editor,session,db,mapping,nowPage,overlay,index,prefs,preferences,img,edit,notify,see,run,fail,navigate,openAsset,confirmAction,
 jobFocus,cancelJob,checked,variant,activeJobs,configuring,radSetup} from '../studio'
import {type RenderParams,type Variant,type FileItem,type RefSpec,type Source,versionName,title,clock,dimensions,
 fileOf,prettyBytes,kindName,files,spec,secondaryRef} from '../model'
import {clip,placement,ratio,beginDrag} from '../compose'
import {useGuides} from '../guides'
import {matchedFrame,dragScale} from '../framing'
import {api} from '../api'
import PictureStage from './PictureStage.vue'
import QualityControl from './QualityControl.vue'
import {outputQuality,proofWidth} from '../quality'
import {useQuality} from '../useQuality'
import Player from './Player.vue'
import Choice from './Choice.vue'
import Dial from './Dial.vue'
const entry=editor.value!,source=entry.source
const primary=entry.targets[0],a=index.value.get(primary.key)!
const movie=a.kind==='video',decal=a.kind==='decal',loading=a.kind==='loading'
const pack=source.kind!=='picture'&&(!movie||['KB2j','BIKi'].includes(source.info.codec||''))
const movieVersions=files(a)
const selected=ref<Variant[]>([primary.variant])
const cursor=ref(0)
const pickList=computed(()=>movie?movieVersions.filter(r=>selected.value.includes(r.variant)):entry.targets)
const f=computed(()=>pickList.value[cursor.value]||pickList.value[0]||primary)
const target=computed(()=>index.value.get(f.value.key)!)
const {layout,choices:layoutChoices,id:layoutKey}=useGuides(target)
const player=ref<InstanceType<typeof Player>>()
const duration=source.info.duration||0
const time=ref(0),jobId=ref(''),error=ref(''),processing=ref(false),loadingTool=ref(false)
const guides=ref(loading),thirds=ref(false),compare=ref(false),priorMovie=ref(false)
const setting=computed(()=>movie&&!db.value?.rad)
const tick=1/Math.max(1,source.info.fps||30)
const isBatch=computed(()=>pickList.value.length>1)
const uniqueDraft=computed(()=>pickList.value.filter(t=>index.value.get(t.key)?.files[t.variant]?.draft))
const sizeOptions=[{value:'native',label:tr('与目标相同')},{value:'720',label:'1280 × 720'},{value:'1080',label:'1920 × 1080'},{value:'1440',label:'2560 × 1440'},{value:'2160',label:'3840 × 2160'}]
const initial:RenderParams={x:movie?.5:0,y:movie?.5:0,zoom:1,angle:0,fit:decal?'contain':'cover',
 matte:'#101114',compensate:false,icon:decal&&entry.targets.every(t=>!!index.value.get(t.key)?.meta?.cat_file),start:0,end:duration,fps:movie?Math.min(60,primary.info.fps||30):30,
 volume:1,audio:false,size:'native',passthrough:pack,frameGame:false,
 quality:loading?(pack?'keep':'auto'):undefined}
const options=reactive<RenderParams>({...initial})
const disabled=computed(()=>processing.value||options.passthrough)
const job=computed(()=>session.value.jobs.find(j=>j.id===jobId.value))
const progress=computed(()=>Math.floor(100*(job.value?.progress||0)))
const inGame=ref(false)
const calibrated=computed(()=>movie&&options.size==='native'&&!options.passthrough&&!isBatch.value?matchedFrame(db.value,f.value,f.value.info):undefined)
const framing=computed(()=>!movie?undefined:priorMovie.value?matchedFrame(db.value,f.value,f.value.info)
 :options.passthrough?matchedFrame(db.value,f.value,source.info):options.size==='native'?matchedFrame(db.value,f.value,f.value.info):undefined)
const screenFrame=computed(()=>inGame.value?framing.value:undefined)
const correction=computed(()=>options.frameGame?calibrated.value:undefined)
const conform=computed(()=>priorMovie.value?undefined:correction.value)
const candidates=computed(()=>pickList.value.map(t=>({key:t.key,variant:t.variant,source:source.id,
 baseSha:t.sha256,draftRev:t.draftRev??null,
 params:{...options,quality:outputQuality(t,options.quality,options.passthrough),picker:decal&&options.icon,
  frameGame:!!correction.value,aperture:correction.value?.aperture}})))
const {plan:output,error:qualityError,pending:estimating,blocked:qualityBlocked,retry:retryQuality}=
 useQuality(computed(()=>loading?candidates.value:[]))
const display=computed(()=>loading||movie&&(options.size!=='native'||!!correction.value)?16/9:ratio(f.value.info))
watch(calibrated,frame=>{if(!frame)options.frameGame=false},{flush:'sync'})
watch(correction,frame=>{if(frame)inGame.value=true})
const inputRatio=source.kind==='loading'?16/9:ratio(source.info)
const transform=computed(()=>placement(inputRatio,display.value,options,movie))
const inputRef:RefSpec={...spec(primary,'input',source.id)}
const previewSpec=computed(()=>priorMovie.value?spec(f.value):inputRef)
const frozen=computed(()=>options.passthrough||priorMovie.value)
const zoomLimit=computed(()=>movie?8:40)
const zoomMin=movie?1:.03
const infoLine=computed(()=>[source.info.format||source.info.codec,dimensions(source.info),movie?((source.info.fps||0).toFixed(2)+' fps'):prettyBytes(source.bytes)].join(' · '))
const different=computed(()=>JSON.stringify(options)!==JSON.stringify(initial))
const resettable=computed(()=>JSON.stringify(options)!==JSON.stringify({...initial,
 passthrough:options.passthrough,quality:options.quality}))
const undo=ref<RenderParams[]>([]),redo=ref<RenderParams[]>([])
let lastChange=0,updating=false
let saved:RenderParams={...options}
watch(options,()=>{
 const now=performance.now()
 if(!updating){
  if(!lastChange||now-lastChange>260){undo.value.push(saved);if(undo.value.length>70)undo.value.shift()}
  redo.value=[]
  lastChange=now
 }
 saved={...options}
},{flush:'sync'})
function history(dir:number){
 const src=dir===1?redo:undo,dest=dir===1?undo:redo
 const old=src.value.pop()
 if(!old)return
 dest.value.push({...options});updating=true
 Object.assign(options,old);updating=false;lastChange=0
}
function reset(){lastChange=0;Object.assign(options,initial,{passthrough:options.passthrough,quality:options.quality})}
function setFit(fit:RenderParams['fit']){
 lastChange=0;Object.assign(options,{fit,x:initial.x,y:initial.y,zoom:1})
}
function rotate(step:number){lastChange=0;options.angle=(options.angle+step+540)%360-180}
function toggleVersion(v:Variant){
 if(selected.value.includes(v)){
  if(selected.value.length===1)return
  selected.value=selected.value.filter(x=>x!==v)
 }else selected.value=[...selected.value,v]
 cursor.value=0
}
function zoom(e:WheelEvent){
 if(frozen.value||processing.value)return
 const old=options.zoom
 const next=clip(old*Math.exp(-Math.sign(e.deltaY)*.087),zoomMin,zoomLimit.value)
 if(!movie){
  const r=(e.currentTarget as HTMLElement)?.closest('.art-bed')?.querySelector('.art')?.getBoundingClientRect()
  if(r){
   const x=(e.clientX-r.left)/r.width-.5,y=(e.clientY-r.top)/r.height-.5
   options.x=clip(x+(options.x-x)*next/old,-40,40)
   options.y=clip(y+(options.y-y)*next/old,-40,40)
  }
 }
 options.zoom=next
}
function drag(e:PointerEvent){
 if(frozen.value||processing.value)return
 const {x,y}=options
 const {w,h}=transform.value
 lastChange=0
 beginDrag(e,(dx,dy)=>{
  if(movie){
   const {u,v}=dragScale(screenFrame.value,conform.value)
   if(Math.abs(1-w)>.0001)options.x=clip(x+u*dx/(1-w),0,1)
   if(Math.abs(1-h)>.0001)options.y=clip(y+v*dy/(1-h),0,1)
  }else{options.x=clip(x+dx,-40,40);options.y=clip(y+dy,-40,40)}
 })
}
function trim(start:boolean,value:number){
 if(!Number.isFinite(value))return
 if(start)options.start=clip(value,0,Math.max(0,options.end-tick))
 else options.end=clip(value,Math.min(duration,options.start+tick),duration)
 if(!priorMovie.value)player.value?.jump(start?options.start:Math.max(0,options.end-tick))
}
function close(){
 const go=()=>{editor.value=undefined}
 if(!processing.value&&different.value)confirmAction(tr('放弃当前构图？'),tr('尚未生成的编辑会丢失，已保存的版本不受影响。'),tr('放弃编辑'),go)
 else go()
}
function requestStage(){
 if(processing.value||setting.value||!pickList.value.length||qualityBlocked.value)return
 if(uniqueDraft.value.length)confirmAction(tr('更新待应用版本？'),tr('有 ')+uniqueDraft.value.length+tr(' 个目标已有待用版本。新素材全部通过校验后才会更新待应用列表，已保存的方案不受影响。',uniqueDraft.value.length),tr('更新'),prepare)
 else prepare()
}
async function prepare(){
 if(qualityBlocked.value)return
 processing.value=true;error.value=''
 const items=candidates.value
 try{
  const done=await run('stage',{items,display:output.value?.display},{refresh:true,focus:true,onId:id=>jobId.value=id})
  const open=editor.value===entry
  if(open){editor.value=undefined;checked.value=[];variant.value=f.value.variant}
  notify(done.count+tr(' 份素材已转换并校验，尚未写入游戏。',done.count),'success',tr('查看待应用'),()=>navigate('pending'))
  if(open&&items.length>1)navigate('pending')
  else if(open&&items.length===1)see(fileOf(index.value.get(f.value.key)!,f.value.variant),'draft')
 }catch(e){
  if((e as any).handled){if(editor.value===entry)error.value=(e as Error).message}
  else if(editor.value===entry)error.value=(e as Error).message
  else fail(e)
 }finally{processing.value=false}
}
function keys(e:KeyboardEvent){
 if(e.defaultPrevented||overlay.value||document.fullscreenElement||(e.target as HTMLElement)?.closest('input,textarea,select'))return
 if(e.key==='Escape'){e.preventDefault();close();return}
 if(processing.value)return
 if(e.ctrlKey&&e.key.toLowerCase()==='z'){e.preventDefault();history(e.shiftKey?1:-1);return}
 if(e.ctrlKey&&e.key.toLowerCase()==='y'){e.preventDefault();history(1);return}
 if(e.ctrlKey&&e.key==='Enter'){e.preventDefault();requestStage();return}
 if(movie||options.passthrough)return
 const width=output.value?.outputs[f.value.key]?.width||f.value.info.width
 const dx=(e.shiftKey?10:1)/width,dy=dx*display.value
 switch(e.key){
  case 'ArrowLeft':options.x=clip(options.x-dx,-40,40);break
  case 'ArrowRight':options.x=clip(options.x+dx,-40,40);break
  case 'ArrowDown':options.y=clip(options.y+dy,-40,40);break
  case 'ArrowUp':options.y=clip(options.y-dy,-40,40);break
  default:return
 }
 e.preventDefault()
}
onMounted(()=>window.addEventListener('keydown',keys))
onBeforeUnmount(()=>{
 window.removeEventListener('keydown',keys)
 if(source.url)void api('unpin',{url:source.url}).catch(()=>{})
})
</script>
<template>
 <section class="editor grow">
  <div class="left grow stack">
   <header class="spread edit-bar">
    <div class="row grow">
     <button class="tool" @click="close"><ArrowLeft/>{{processing?tr('转到后台'):tr('返回')}}</button><span class="sep"/>
     <b class="ellipsis">{{source.name}}</b>
    </div>
    <div class="row gap4">
     <button class="icon" :disabled="!undo.length||processing" :title="tr('撤销构图  Ctrl Z')" @click="history(-1)"><Undo2/></button>
     <button class="icon" :disabled="!redo.length||processing" :title="tr('重做构图  Ctrl Shift Z')" @click="history(1)"><Redo2/></button>
     <span class="sep"/>
     <button v-if="!movie" class="tool" :class="{on:compare}" @click="compare=!compare" data-compare><Split/>{{tr("对比")}}</button>
     <div v-else class="segment">
      <button :class="{active:priorMovie}" @click="priorMovie=true">{{tr("当前")}}</button><button :class="{active:!priorMovie}" @click="priorMovie=false">{{tr("导入")}}</button>
     </div>
    </div>
   </header>
   <div class="canvas grow" :class="{cinema:movie}">
    <Player v-if="movie" ref="player" :resource="previewSpec" :poster="priorMovie?img(f,720):source.url"
     :frame-style="frozen?undefined:transform.style" :edit="!frozen" :ratio="priorMovie?ratio(f.info):options.passthrough?inputRatio:conform?ratio(f.info):display"
     :screen-frame="screenFrame" :conform="conform"
     :trim="frozen?undefined:options" @time="t=>time=t" @drag="drag" @zoom="zoom"/>
    <PictureStage v-else :url="source.url" :current="img(f,proofWidth(f.info))" :ratio="display" :frame-style="frozen?undefined:transform.style"
     :compare="compare" :decal="decal" :guides="guides" :layout="layout" :thirds="thirds" :editing="!frozen" :matte="options.matte" @drag="drag" @zoom="zoom"/>
   </div>
   <div class="tool-row spread">
    <div class="grow small muted ellipsis" :title="infoLine">{{infoLine}}</div>
    <div v-if="decal" class="row gap6 backdrops">
     <button v-for="(label,key) of {pattern:tr('透明'),dark:tr('深色'),light:tr('浅色')}" :key="key" :class="['checker',key,{active:prefs.checker===key}]" @click="preferences({checker:key})" :title="label+tr('背景')"/>
    </div>
    <Choice v-if="guides&&layoutChoices.length>1" v-model="layoutKey" :options="layoutChoices" :label="tr('面板布局')" class="guide-select"/>
    <button v-if="framing" class="tool" data-screen-view :class="{on:inGame}" :aria-pressed="inGame" :title="framing.description+tr('。只切换预览，不改变输出。')" @click="inGame=!inGame"><Scan/>{{tr("游戏取景 · 16∶9")}}</button>
    <button v-if="!movie" class="icon" :class="{on:thirds}" @click="thirds=!thirds" :title="tr('三分线')"><Grid2X2/></button>
    <button v-if="loading" class="tool" :class="{on:guides}" data-guides @click="guides=!guides" :title="tr('遮挡区参考 · 辅助线不会保存到图片')"><PanelTop/>{{tr("遮挡区")}}</button>
    <button class="tool" :disabled="processing||!resettable" @click="reset"><RefreshCw/>{{tr("重置")}}</button>
   </div>
   <div v-if="movie&&!options.passthrough" class="timeline">
    <div class="trim-info row">
     <Scissors class="muted"/>
     <button class="tool small" :disabled="priorMovie||processing" @click="trim(true,time)" :title="tr('以播放头设置起点')">{{tr("设为起点")}}</button>
     <input class="text mono" :aria-label="tr('开始秒数')" type="number" :value="options.start.toFixed(3)" :step="tick" min="0" :max="duration" :disabled="processing" @change="trim(true,+($event.target as HTMLInputElement).value)"/>
     <span class="quiet">—</span>
     <input class="text mono" :aria-label="tr('结束秒数')" type="number" :value="options.end.toFixed(3)" :step="tick" min="0" :max="duration" :disabled="processing" @change="trim(false,+($event.target as HTMLInputElement).value)"/>
     <button class="tool small" :disabled="priorMovie||processing" @click="trim(false,time)" :title="tr('以播放头设置终点')">{{tr("设为终点")}}</button>
     <span class="grow"/><span class="small muted">{{(options.end-options.start).toFixed(2)}} {{tr("秒")}}</span>
    </div>
    <div class="trim-range">
     <div class="trim-area" :style="{left:100*options.start/duration+'%',right:100*(1-options.end/duration)+'%'}"/>
     <input type="range" :aria-label="tr('视频起点')" :value="options.start" :step=".001" :max="duration" :disabled="processing" @input="trim(true,+($event.target as HTMLInputElement).value)"/>
     <input type="range" :aria-label="tr('视频终点')" :value="options.end" :step=".001" :max="duration" :disabled="processing" @input="trim(false,+($event.target as HTMLInputElement).value)"/>
    </div>
   </div>
  </div>
  <aside class="controls stack">
   <div class="target stack gap8">
    <div class="spread"><h2>{{movie?tr('视频编辑'):tr('构图与裁剪')}}</h2><span class="muted small">{{kindName[a.kind]}}</span></div>
    <div class="row gap8" v-if="isBatch">
     <span class="muted small">{{tr("查看目标")}}</span>
     <select class="pick grow" v-model.number="cursor">
      <option v-for="(t,k) in pickList" :key="t.rel" :value="k">{{k+1}}. {{title(index.get(t.key)!)}} {{t.variant==='file'?secondaryRef(index.get(t.key)!):versionName[t.variant]}}</option>
     </select>
    </div>
    <div v-else class="spread gap8"><b class="ellipsis">{{title(target)}}</b><span v-if="secondaryRef(target)" class="race quiet">{{target.ref}}</span></div>
    <div class="small muted">{{loading?tr('16∶9 · 游戏纹理 '):''}}{{dimensions(f.info)}} · {{f.info.format}}<template v-if="movie"> · {{versionName[f.variant]}} {{tr("目录")}}</template></div>
   </div>
   <div class="params scroll stack grow">
    <div v-if="movie&&movieVersions.length>1" class="stack gap8">
     <div class="spread"><h4>{{tr("目标目录")}}</h4><span class="quiet small">{{tr("至少选择一项")}}</span></div>
     <label v-for="v of movieVersions" :key="v.variant" class="check version-check">
      <input type="checkbox" :data-variant="v.variant" :checked="selected.includes(v.variant)" :disabled="processing||!!v.error" @change="toggleVersion(v.variant)"/>{{versionName[v.variant]}}
      <span class="grow"/><span class="small muted">{{dimensions(v.info)}}</span>
     </label>
    </div>
    <div class="stack gap8" v-if="pack">
     <label class="check"><input type="checkbox" v-model="options.passthrough" :disabled="processing"/>{{tr("直接使用已有资源包")}}</label>
     <p v-if="options.passthrough" class="small">{{tr("完整校验结构后原样保留文件。")}}{{movie?tr('保留原分辨率、时长及内嵌音频。'):tr('仅接受与此目标匹配的文件。')}}{{tr("关闭后可重新构图。")}}</p>
    </div>
    <div v-if="options.passthrough&&decal" class="stack gap8">
     <label class="check"><input type="checkbox" v-model="options.icon" :disabled="processing"/>{{tr("将包内缩略图同步到选择页")}}</label>
     <p class="small">{{tr("直接导入会保留包内已有的缩略图。如需根据画面重建图标，可在应用后点击「更新图标」。")}}</p>
    </div>
    <div v-if="calibrated" class="stack gap8">
     <label class="check"><input type="checkbox" data-frame-game v-model="options.frameGame" :disabled="processing"/>{{tr("适配地图入场取景")}}</label>
     <p class="small">{{tr("16∶9 实测只显示中间偏右的区域。")}}{{correction?tr('已按可见区构图，外侧补黑。切换「游戏取景」可检查完整文件。'):tr('勾选后会把构图放进可见区。其他屏幕比例可能露出黑边。')}}</p>
    </div>
    <p v-if="movie" class="hint"><Info/>{{tr("菜单还使用独立的音乐列表。这里只处理视频内的音轨，游戏是否播放取决于场景。")}}</p>
    <p class="callout" v-if="movie&&['1254886','1254887'].includes(a.ref)">{{tr("在实测样本中，普通 1254886 与 4K 目录的 1254887 内容相符。两个目录里的同号片段可能用途不同，请逐版预览。")}}</p>
    <QualityControl v-if="loading" v-model="options.quality" :targets="pickList" :disabled="processing"
      :plan="output" :pending="estimating" :allow-auto="!pack" :error="qualityError" @retry="retryQuality"/>
    <template v-if="!options.passthrough">
     <div class="stack gap12">
      <div class="spread"><h4>{{tr("画面适配")}}</h4><button class="link" :disabled="processing" @click="options.x=options.y=initial.x">{{tr("居中")}}</button></div>
      <div class="segment wide">
       <button v-for="(label,k) in {cover:tr('铺满'),contain:tr('完整'),stretch:tr('拉伸')}" :key="k" :class="{active:options.fit===k}" :disabled="processing" @click="setFit(k)">{{label}}</button>
      </div>
      <Dial v-model="options.zoom" :label="tr('缩放')" :min="movie?100:3" :max="movie?800:Math.max(500,options.zoom*100)" :factor="100" :default="1" unit="%" :disabled="processing"/>
      <div class="row gap8" v-if="!movie">
       <Dial class="grow" :label="tr('旋转')" v-model="options.angle" :min="-180" :max="180" :default="0" unit="°" :step=".1" :disabled="processing"/>
       <button class="icon small" @click="rotate(-90)" :disabled="processing" :title="tr('逆时针 90°')"><RotateCcw/></button>
       <button class="icon small" @click="rotate(90)" :disabled="processing" :title="tr('顺时针 90°')"><RotateCw/></button>
      </div>
      <div class="row gap12" v-for="axis of (['x','y'] as const)" :key="axis">
       <Dial class="grow" :label="(axis==='x'?tr('水平'):tr('垂直'))+(movie?tr('焦点'):tr('偏移'))" v-model="options[axis]" :min="movie?0:Math.min(-100,options[axis]*100)" :max="movie?100:Math.max(100,options[axis]*100)" :step=".1" :factor="100" unit="%" :default="initial[axis]" :disabled="processing"/>
      </div>
      <label class="spread small" v-if="loading">{{tr("空白处填充颜色")}}<input type="color" v-model="options.matte" :disabled="processing"/></label>
      <div class="hint"><Move/>{{movie?tr('拖动画面调整裁剪焦点，滚轮缩放。'):tr('拖动画面移动，滚轮缩放，方向键微调。')}}</div>
     </div>
     <div class="stack gap12" v-if="decal">
      <h4>{{tr("关联纹理")}}</h4>
      <label class="check"><input type="checkbox" v-model="options.compensate" :disabled="processing"/>{{tr("补偿游戏内的半透明效果")}}</label>
      <p class="small">{{tr("自动生成颜色与控制图。补偿依据数字 5 的车门实测，会改变中间透明度，其他图案请在车身上核对。")}}</p>
      <label class="check"><input type="checkbox" v-model="options.icon" :disabled="processing"/>{{tr("同步图案缩略图和选择页图标")}}</label>
      <p class="small">{{tr("同步生成 128 × 128 缩略图，保留整幅图案。请退出涂装编辑器再进入，切换分类不会刷新旧图标。")}}</p>
      <div v-if="target.meta.special_mask" class="callout"><TriangleAlert/>{{tr("目标含特殊遮罩，新图可能改变原有调色效果。")}}</div>
     </div>
     <div v-if="movie" class="stack gap12">
      <h4>{{tr("输出 BIK")}}</h4>
      <div class="spread small">{{tr("分辨率")}}<Choice :label="tr('分辨率')" v-model="options.size" :options="sizeOptions"/></div>
      <Dial v-model="options.fps" :min="1" :max="60" :step=".01" :default="initial.fps" :label="tr('帧率')" unit="fps" :disabled="processing"/>
      <template v-if="source.info.audio">
       <label class="check"><input type="checkbox" v-model="options.audio" :disabled="processing"/>{{tr("保留导入视频的音频")}}</label>
       <Dial v-if="options.audio" :label="tr('输出音量')" v-model="options.volume" :min="0" :max="200" :factor="100" :default="1" unit="%" :disabled="processing"/>
      </template>
      <p class="small">{{source.info.audio?tr('默认静音。播放条音量只影响预览。'):tr('导入视频没有内嵌音频。')}}{{tr("游戏独立音效文件将保留。")}}</p>
     </div>
    </template>
    <div class="hint" v-if="loading"><Info/>{{mapping.guide||(layout?tr('面板范围按游戏布局估算，虚线表示可能出现的内容。'):tr('遮挡区参考生涯赛事截图。'))}}{{tr("辅助线不会写入图片。")}}</div>
    <div class="stack gap8" v-if="setting">
     <div class="callout"><TriangleAlert/>{{tr("需要 RAD Video Tools 以读取 Bink 2 或转换视频。")}}</div>
     <button class="btn" :disabled="configuring" @click="radSetup(true)">{{tr("获取官方工具")}}</button>
     <button class="tool" :disabled="configuring" @click="radSetup(false)">{{tr("选择已有工具")}}</button>
    </div>
   </div>
   <div class="commit stack">
    <div class="callout error" v-if="error"><TriangleAlert/>{{error}}</div>
    <template v-if="processing">
     <div class="spread small"><span class="ellipsis">{{job?.detail||tr('正在准备')}}</span><b class="race">{{progress}}%</b></div>
     <div class="progress"><i :style="{width:progress+'%'}"/></div>
     <div class="row"><button class="btn grow" @click="close">{{tr("在后台继续")}}</button><button class="btn" @click="cancelJob(jobId)" :disabled="!job?.canCancel">{{tr("取消")}}</button></div>
    </template>
    <template v-else>
     <div class="hint"><ShieldCheck/>{{tr("先生成可预览的版本，确认后再写入游戏。")}}</div>
     <button class="btn primary large" @click="requestStage" data-stage :disabled="!pickList.length||setting||qualityBlocked"><FileCheck/>{{movie?tr('转换并校验'):tr('生成待用版本')}}{{isBatch?' · '+pickList.length+tr(' 项',pickList.length):''}}</button>
    </template>
   </div>
  </aside>
 </section>
</template>
<style scoped>
.editor{display:flex;background:#101113}
.left{gap:0}
.edit-bar,.tool-row{background:var(--nav);padding:10px 16px}
.edit-bar{border-bottom:var(--line)}
.tool-row{border-top:var(--line);padding-block:8px}
.canvas{margin:clamp(12px,2.2vw,35px)}
.canvas.cinema{margin:0}
.backdrops{margin-inline:7px}
.guide-select{flex:none;max-width:36%}.backdrops .checker{width:21px;height:21px;border-radius:4px;--tile:5px}
.backdrops .active{outline:1px solid var(--accent);outline-offset:1px}
.timeline{padding:12px 22px 20px;border-top:var(--line);background:var(--nav)}
.trim-info{gap:7px;justify-content:center;margin-bottom:9px}
.trim-info input.text{min-height:28px;padding:3px 5px;max-width:75px;text-align:center}
.trim-range{position:relative;height:22px;background:repeating-linear-gradient(90deg,#36393e 0 1px,transparent 1px 8px),#0002;margin:0 5px}
.trim-range input{pointer-events:none;position:absolute;inset:0;width:calc(100% + 10px);margin:0 -5px;height:22px}
.trim-area{position:absolute;height:100%;background:#ffac502b;border-block:1px solid #ffa451aa}
.trim-range input::-webkit-slider-runnable-track{background:none;height:22px}
.trim-range input::-webkit-slider-thumb{height:22px;width:10px;border-radius:3px;background:var(--brand);pointer-events:auto;margin:0;cursor:ew-resize}
.controls{background:var(--panel);width:clamp(304px,25vw,420px);border-left:var(--line);gap:0;--gutter:clamp(15px,1.4vw,23px)}
.target{padding:var(--gutter);border-bottom:var(--line)}
.target h2{font-size:1.22rem}
.target .pick{font-size:.87rem;max-width:75%;text-overflow:ellipsis}
.controls select{background:var(--plate);color:var(--ink)}
.params{gap:0;padding:0 var(--gutter) 15px}
.params>div{padding:17px 0;border-bottom:var(--line)}
.params>div:last-child{border-bottom:0}
.commit{border-top:var(--line);padding:15px var(--gutter)}
.commit .callout{max-height:100px;overflow:auto}
.version-check{padding:3px 0}
@media(max-width:1070px){.controls{width:282px}.timeline{padding-inline:13px}.trim-info{gap:4px}.trim-info .tool{padding-inline:4px}}
@media(max-height:920px){
 .target{padding-block:14px;gap:6px}
 .params{padding-bottom:7px}
 .params>div{padding-block:10px}
 .params>.stack{gap:8px}
 .commit{padding-block:11px;gap:8px}
}
@media(max-height:615px){
 .edit-bar,.tool-row{padding-block:5px}.target{padding-block:10px;gap:4px}
 .canvas:not(.cinema){margin:9px}.timeline{padding-block:5px 8px}.params>div{padding-block:8px}
 .commit{padding-block:8px}.commit .hint{display:none}.params .stack{gap:8px}
}
</style>
