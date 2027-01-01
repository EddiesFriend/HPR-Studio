<script setup lang="ts">
import {tr} from '../locale'
import {computed,ref} from 'vue'
import {Timer,Info,ArrowRight,Play,RotateCcw,Film,ChevronDown,Activity,ArrowUpRight,CheckCircle2} from 'lucide-vue-next'
import {db,index,openAsset,see,checkChanges,pendingReview} from '../studio'
import {title,fileOf,versionName,clock,activeChange,files,spec,secondaryRef,details} from '../model'
import Shot from './Shot.vue'
type Timing={id:string,group:string,label:string,press:number,earlySpace:number,legal:number,title?:number,launcher:number,
 space:number,menu:number,moved:number,firstFrame:number,logo:number,network:number,marker:number,captureStep:number}
const data=db.value!.startup
const runs=(data?.runs||[]) as Timing[]
const intro=computed(()=>index.value.get('v1254910'))
const startAssets=computed(()=>Array.from(index.value.values()).filter(a=>a.kind==='video'&&a.category===tr('启动与标题')))
const changes=computed(()=>startAssets.value.flatMap(a=>files(a)).filter(f=>f.modified&&f.baseline&&f.sha256))
const selected=ref<Timing>(runs[0])
const names:Record<string,string>={control:tr('常规'),short:tr('标题短片'),restored:tr('恢复后'),marker:tr('4 秒标记'),early:tr('提前按键')}
const line=(t:number|undefined)=>t==null?'—':Number(t).toFixed(2)
const diff=(k:string)=>data.groups.short[k].median-data.groups.control[k].median
const left=(t?:number)=>({left:((t||0)/end*100)+'%'})
const end=Math.max(100,Math.ceil(Math.max(...runs.map(r=>r.moved))/10)*10)
const keys=Array.from({length:6},(_,i)=>end*i/5)
function restore(){checkChanges(changes.value.map(f=>spec(f,'baseline')),tr('恢复接管前启动视频'))}
</script>
<template>
 <section class="page grow">
  <div class="page-inner startup">
   <header class="head">
    <h1>{{tr("启动设置")}}</h1>
    <button v-if="changes.length" class="btn" @click="restore" :disabled="pendingReview"><RotateCcw/>{{tr("恢复接管前片头")}}</button>
   </header>
   <section class="startup-intro row gap20">
    <button class="opening" v-if="intro" @click="see(fileOf(intro))" :title="tr('播放当前片头')"><Shot :f="fileOf(intro)" :width="560" play/></button>
    <div class="grow stack gap8">
     <div class="cluster"><h2>{{tr("跳过启动动画")}}</h2><span class="badge accent">{{tr("暂不可用")}}</span></div>
     <p v-if="data">{{tr("换成标题短片后，标题画面提前约")}} {{Math.abs(diff('title')).toFixed(1)}} {{tr("秒出现。首次按键提示仅相差")}} {{Math.abs(diff('press')).toFixed(2)}} {{tr("秒，低于采样精度。未测出菜单更早可操作，因此没有开放跳过开关。")}}</p>
     <p v-else>{{tr("当前素材库缺少可核验的启动对照数据，未启用跳过功能。")}}</p>
     <div v-if="intro"><button class="link" @click="openAsset(intro.key)">{{tr("自定义启动画面")}}<ArrowRight/></button></div>
    </div>
   </section>
   <div class="stack gap12" v-if="startAssets.length">
    <div class="spread"><h3>{{tr("启动视频")}}</h3><small class="muted">{{tr("片头改动需在游戏关闭后应用")}}</small></div>
    <div class="clips">
     <button v-for="a in startAssets" :key="a.key" @click="openAsset(a.key)" class="clip">
      <Shot :f="fileOf(a)" :width="240"/>
      <div class="stack grow gap4">
       <b class="ellipsis">{{title(a)}}</b>
       <small class="muted">{{details(secondaryRef(a),clock(fileOf(a).info.duration,true),activeChange(fileOf(a)))}}</small>
      </div>
      <ArrowUpRight/>
     </button>
    </div>
   </div>
   <template v-if="data&&runs.length">
    <div class="stack gap12">
     <div class="spread"><h3 class="sectiontitle"><Activity/>{{tr("启动实测")}}</h3><span class="race muted small">BUILD {{data.build}}　/　{{runs.length}} {{tr("次",runs.length)}}</span></div>
     <p class="small">{{tr("以游戏进程启动为零点，按键提示首次可见后继续。主菜单响应向左键并切换高亮时，记为可操作。点击每一轮查看时间点。")}}</p>
     <div class="graph stack gap16">
      <div class="legend cluster">
       <span><i class="dot title"/>{{tr("标题画面")}}</span><span><i class="dot press"/>{{tr("按键提示")}}</span><span><i class="dot network"/>{{tr("联网")}}</span><span><i class="dot moved"/>{{tr("菜单响应")}}</span>
      </div>
      <div>
       <div class="series axis">
        <span/><div class="line"><span v-for="tick in keys" :key="tick" :style="left(tick)">{{tick}}</span></div><span>{{tr("秒")}}</span>
       </div>
       <button v-for="r in runs" class="series" :key="r.id" :class="{selected:selected.id===r.id}" @click="selected=r">
        <span>{{names[r.group]}} {{data.groups[r.group].n>1?r.label.slice(-1):''}}</span>
        <div class="line">
         <div class="track" :style="{width:(100*r.moved/end)+'%'}"/>
         <span class="dot title" v-if="r.title" :style="left(r.title)" :title="tr('标题 ')+line(r.title)"/>
         <span class="dot press" :style="left(r.press)" :title="tr('提示 ')+line(r.press)"/>
         <span class="dot network" :style="left(r.network)" :title="tr('联网 ')+line(r.network)"/>
         <span class="dot moved" :style="left(r.moved)" :title="tr('菜单响应 ')+line(r.moved)"/>
        </div>
        <span class="race">{{line(r.moved)}}</span>
       </button>
      </div>
      <div class="reading">
       <div v-for="pair of [[tr('首帧'),selected.firstFrame],[tr('法律页'),selected.legal],[tr('厂商标识'),selected.logo],[tr('标题'),selected.title],[tr('按键提示'),selected.press],[tr('按下空格'),selected.space],[tr('主菜单'),selected.menu],[tr('响应方向键'),selected.moved]]" :key="String(pair[0])">
        <small class="muted">{{pair[0]}}</small><span class="race">{{line(pair[1] as number)}}</span>
       </div>
      </div>
     </div>
    </div>
    <section class="notes stack"><h3>{{tr("测试条件与限制")}}</h3>
     <div class="hint" v-for="message of data.notes" :key="message"><Info/>{{message}}</div>
     <div class="hint"><Timer/>{{tr("数据来自上述构建和测试机。实际耗时会受磁盘、账号连接和网络状态影响。")}}</div>
    </section>
   </template>
  </div>
 </section>
</template>
<style scoped>
.startup{max-width:1080px}
.startup-intro{background:var(--panel);border:var(--line);padding:19px;border-radius:9px}
.opening{width:clamp(210px,26%,325px)}
.startup-intro p{font-size:.955rem}
.clips{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.clip{justify-content:flex-start;text-align:left;gap:14px;overflow:hidden;padding:9px 15px 9px 9px;background:var(--panel);border:var(--line);border-radius:7px}
.clip .shot{width:clamp(78px,7vw,126px)}.clip>svg{color:var(--muted)}
.clip:hover{background:var(--plate)}.clip:hover>svg{color:var(--accent)}
.graph{padding:18px 20px 16px;border:var(--line);border-radius:8px;background:var(--panel)}
.legend{gap:24px;padding-left:10px}
.legend span{display:flex;align-items:center;gap:7px;color:var(--muted);font-size:.89rem}
.dot.title{color:#dbdce1}.dot.press{color:var(--brand)}.dot.network{color:var(--sky)}.dot.moved{color:var(--green)}
.series{display:grid;width:100%;grid-template-columns:96px 1fr 68px;align-items:center;justify-content:stretch;gap:13px;text-align:left;padding:0 9px;height:32px;border-radius:4px;font-size:.91rem}
.series>span:last-child{text-align:right}
.series:hover,.series.selected{background:var(--hover2)}
.series.selected>span:first-child{color:var(--accent)}
.line{position:relative;height:100%;background:repeating-linear-gradient(90deg,var(--rule),var(--rule) 1px,transparent 1px,transparent 20%)}
.track{position:absolute;top:50%;height:3px;transform:translateY(-50%);background:#73777f70}
.line .dot{width:9px;height:9px;box-shadow:0 0 0 2px var(--panel)}
.line>span{position:absolute;top:50%;transform:translate(-50%,-50%)}
.axis{height:23px;color:var(--quiet);font:12px var(--race)}
.axis .line{background:none}
.axis .line>span:first-child{transform:translateY(-50%)}
.axis .line>span:last-child{transform:translate(-100%,-50%)}
.reading{padding:16px 8px 3px;border-top:var(--line);display:grid;grid-template-columns:repeat(8,1fr);gap:8px}
.reading>div{display:flex;flex-direction:column;gap:5px;font-size:1.03rem}
.reading>div>small{font-size:.82rem}
.notes{padding-bottom:30px}
@media(max-width:970px){.startup-intro{padding:14px}.clip>svg{display:none}.clip{gap:9px}.clip small{font-size:11px}}
</style>
