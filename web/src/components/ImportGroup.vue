<script setup lang="ts">
import {distribute,footprint,inScope} from '../shuffle'
import {tr,text as copy} from '../locale'
import {computed,nextTick,onBeforeUnmount,onMounted,ref,reactive,watch} from 'vue'
import {ArrowRight,ChevronDown,FileCheck,FolderInput,ImageOff,Info,LoaderCircle,Search,Shuffle,RotateCcw,TriangleAlert,X} from 'lucide-vue-next'
import {filters,nowPage,mapping,matches,fileRaces,assets,cancelJob,checked,confirmAction,db,importGroup,index,pendingBatch,searchTerms,searchFile,navigate,notify,prefs,run,session} from '../studio'
import {folderQuery,states} from '../variants'
import {api} from '../api'
import {type Asset,type FileItem,type Source,type Variant,capitalize,dimensions,files,kindName,title,versionName,secondaryRef,details} from '../model'
import Choice from './Choice.vue'
import QualityControl from './QualityControl.vue'
import {outputQuality,qualityLabel,qualities,pairId,currentQuality,type QualityChoice} from '../quality'
import {useQuality} from '../useQuality'
import Modal from './Modal.vue'
import Shot from './Shot.vue'

type Row={name:string,source?:Source,error?:string,key:string,variant:string}
const group=importGroup.value!,kind=group.kind
const video=kind==='video',decal=kind==='decal'
const rows=ref<Row[]>([]),matchRow=ref(-1),query=ref(''),search=ref<HTMLInputElement>()
const fitLabels=computed(()=>({contain:tr('完整'),cover:tr('铺满'),stretch:tr('拉伸')}))
const fit=ref<keyof typeof fitLabels.value>(decal?'contain':'cover'),icon=ref(decal),compensate=ref(false),audio=ref(false)
const mode=ref<'read'|'prepare'|''>('read'),error=ref(''),jobId=ref('')
const busy=computed(()=>!!mode.value)
const job=computed(()=>session.value.jobs.find(j=>j.id===jobId.value))
let disposed=false
const entries=computed(()=>assets.value.filter(a=>a.kind===kind))
const loading=kind==='loading',random=ref(loading&&!!group.random)
const quality=ref<QualityChoice>('auto')
const overrides=ref<Record<string,QualityChoice>>({})
const rowId=(row:Row)=>pairId(row.key,row.source?.id||'')
const choiceFor=(row:Row)=>overrides.value[rowId(row)]||quality.value
function override(row:Row,e:Event){
 const v=(e.target as HTMLSelectElement).value as QualityChoice
 if(v===quality.value)delete overrides.value[rowId(row)]
 else overrides.value[rowId(row)]=v
}
const clear={scene:'',mode:'',faction:'',region:'',query:'',state:''}
const scope=reactive({...clear,...(loading&&nowPage.value==='loading'?filters:{})})
const optionsFor=(k:'scene'|'region'|'mode')=>Array.from(new Set((db.value?.events||[]).map(e=>e[k]).filter(Boolean)))
const impact=computed(()=>{
 const q=searchTerms(scope.query)
 const many=!!(scope.scene||scope.mode||scope.faction||scope.region)
 const pool=entries.value.filter(a=>searchFile(a,[],'file',folderQuery(scope.query),scope.state))
 return footprint(pool,fileRaces,
  (a,e)=>inScope(e,scope)&&matches(a,q,undefined,undefined,[e]),
  a=>!many&&matches(a,q,undefined,undefined,[]))
})
const blockers=computed(()=>rows.value.map((row,i)=>({row,i})).filter(({row})=>row.error||row.source?.kind!=='picture'))
const order=ref<number[]>([])
const targetCount=computed(()=>impact.value.targets.length)
const extra=computed(()=>random.value?Math.max(0,rows.value.length-targetCount.value):0)
function reshuffle(retry=true){
 overrides.value={}
 const next=distribute(rows.value.length,targetCount.value)
 if(retry&&rows.value.length>1&&next.length&&next.every((v,i)=>v===order.value[i])){
  // A second click should give a visibly different plan, even with two files.
  for(let i=0;i<next.length;i++)next[i]=(next[i]+1)%rows.value.length
 }
 order.value=next
}
watch(()=>random.value?JSON.stringify([rows.value.map(r=>r.source?.id),impact.value.targets.map(a=>a.key)]):'',()=>{
 matchRow.value=-1
 if(random.value)reshuffle(false)
},{immediate:true,flush:'sync'})
const pairs=computed<Row[]>(()=>!random.value?rows.value:blockers.value.length?[]:order.value.map((id,i)=>({
 ...rows.value[id],key:impact.value.targets[i].key,variant:'file'
})))
const schedule=computed(()=>{
 const n=rows.value.length,t=targetCount.value
 if(!t||!n||blockers.value.length)return ''
 if(n>t)return copy('随机选用 '+t+' 张，剩余 '+(n-t)+' 张不使用。','Uses '+t+' at random and leaves '+(n-t)+' unused.')
 if(n===t)return copy('每张图片只使用一次。','Each image is used once.')
 const low=Math.floor(t/n),high=Math.ceil(t/n),times=low===high?String(low):low+'–'+high
 return copy('每张图片使用 '+times+' 次。',n===1?'The image is used '+times+' times.':'Each image is used '+times+' times.')
})
const options=computed(()=>{
 const terms=searchTerms(query.value),folder=folderQuery(query.value)
 const current=rows.value[matchRow.value]?.variant
 const preferred=current==='std'||current==='4k'?current:prefs.defaultMovie as Variant
 return entries.value.flatMap(a=>{
  const f=searchFile(a,terms,preferred,folder)
  return f?[{a,f}]:[]
 }).slice(0,45)
})
const passthrough=(s?:Source)=>s?.kind==='decal'||s?.kind==='loading'||video&&['BIKi','KB2j'].includes(s?.info.codec||'')
const adjustable=computed(()=>rows.value.some(r=>!passthrough(r.source)&&r.source))
const hasAudio=computed(()=>rows.value.some(r=>!passthrough(r.source)&&r.source?.info.audio))
const invalid=computed(()=>report.value.filter(x=>x.issue))
const intended=computed(()=>report.value.flatMap(x=>x.targets))
const pictures=computed(()=>report.value.flatMap(x=>x.row.source?.kind==='picture'?x.targets:[]))
const pending=computed(()=>intended.value.filter(f=>f.draft).length)
const count=computed(()=>rows.value.length-invalid.value.length)
function chooseVariant(row:Row,a:Asset){
 row.key=a.key
 row.variant=video?(a.files[prefs.defaultMovie as Variant]?prefs.defaultMovie:files(a)[0].variant):'file'
}
function variants(a:Asset){
 const list=files(a).map(f=>({value:String(f.variant),label:versionName[f.variant]}))
 if(list.length>1)list.push({value:'both',label:tr('两版')})
 return list
}
const report=computed(()=>{
 const counts=new Map<string,number>()
 const plans=pairs.value.map(row=>{
  const a=index.value.get(row.key)
  const targets=a?files(a).filter(f=>row.variant==='both'||row.variant===f.variant):[]
  targets.forEach(f=>counts.set(f.rel,1+(counts.get(f.rel)||0)))
  return {row,a,targets}
 })
 return plans.map(p=>{
  const {a,row,targets}=p
  const issue=row.error||(!row.source?tr('无法读取'):!a?tr('请选择目标'):!targets.length?tr('该目录不存在，请另选'):
   targets.some(f=>(counts.get(f.rel)||0)>1)?tr('目标重复，请重新配对'):
   targets.some(f=>f.error)?tr('目标读取异常'):
   icon.value&&targets.some(f=>f.categoryIssue||!a.meta.cat_file)?tr('无法同步图标'): '')
  return {...p,issue}
 })
})
const candidates=computed(()=>report.value.flatMap(({row,targets,issue})=>issue?[]:targets.map(f=>({
 key:f.key,variant:f.variant,baseSha:f.sha256,draftRev:f.draftRev??null,source:row.source!.id,
 params:{fit:fit.value,passthrough:passthrough(row.source),picker:icon.value,icon:icon.value,
  quality:outputQuality(f,choiceFor(row),passthrough(row.source)),
  compensate:compensate.value,audio:audio.value&&!!row.source?.info.audio,matte:'#101114'}
}))))
const {plan:output,error:qualityError,pending:estimating,blocked:qualityBlocked,retry:retryQuality}=
 useQuality(computed(()=>loading?candidates.value:[]))
const hasOverrides=computed(()=>report.value.some(({row,issue})=>!issue&&overrides.value[rowId(row)]))
function rowLabel(row:Row,k:QualityChoice){
 const actual=output.value?.outputs[row.key]
 if((k==='auto'||k==='keep')&&choiceFor(row)===k&&actual?.quality&&!estimating.value)
  return (k==='auto'?copy('自动','Auto'):copy('沿用','Keep'))+' · '+qualityLabel(actual.quality)
 return qualityLabel(k)
}
async function choose(n:number){
 matchRow.value=matchRow.value===n?-1:n
 if(matchRow.value<0)return
 query.value=''
 await nextTick();search.value?.focus()
}
function assign({a,f}:{a:Asset,f:FileItem}){
 const row=rows.value[matchRow.value]
 row.key=a.key
 row.variant=f.variant
 matchRow.value=-1
}
function remove(n:number){
 release(rows.value[n]);rows.value.splice(n,1);matchRow.value=-1
 if(!rows.value.length)close()
}
function release(row:Row){if(row.source?.url)void api('unpin',{url:row.source.url}).catch(()=>{})}
function close(){if(!busy.value)importGroup.value=undefined}
function selectionStamp(){
 return JSON.stringify([random.value,fit.value,quality.value,icon.value,compensate.value,audio.value,
  report.value.map(({row,targets})=>[row.source?.id,choiceFor(row),targets.map(f=>[f.rel,f.sha256,f.draftRev])])])
}
function request(){
 if(busy.value||invalid.value.length||!intended.value.length||qualityBlocked.value)return
 matchRow.value=-1
 if(pending.value||extra.value){
  const expected=selectionStamp()
  const overwrite=tr('覆盖 ')+pending.value+tr(' 个待用版本？',pending.value)
  const heading=extra.value?copy('使用随机选出的 '+targetCount.value+' 张图片？',targetCount.value===1?'Use the selected image?':'Use the '+targetCount.value+' selected images?'):overwrite
  const details=extra.value?[copy('共导入 '+rows.value.length+' 张，按预览分配，余下 '+extra.value+' 张不使用。','Of '+rows.value.length+' imports, '+extra.value+' will be left out. The preview shows the exact selection.'),
   pending.value?copy('将覆盖 '+pending.value+' 个草稿。',pending.value===1?'1 existing draft will be replaced.':pending.value+' existing drafts will be replaced.'):''].join(' '):''
  confirmAction(heading,(details+' '+tr('全部转换和校验成功后才会更新列表。游戏文件和已存方案不会改动。')).trim(),extra.value?copy('确认分配','Use selection'):tr('更新待应用'),()=>{
   if(expected!==selectionStamp()){error.value=tr('目标或待用素材已变化，请重新核对列表。');return}
   return prepare()
  })
 }
 else prepare()
}
async function prepare(){
 if(invalid.value.length||!intended.value.length||qualityBlocked.value)return
 error.value='';mode.value='prepare';jobId.value=''
 const items=candidates.value
 try{
  const selected=intended.value.map(f=>f.rel)
  const done=await run('stage',{items,display:output.value?.display},{refresh:true,focus:true,onId:id=>jobId.value=id})
  checked.value=[];importGroup.value=undefined;pendingBatch.value=selected;navigate('pending')
  notify(tr('已生成并校验 ')+done.count+tr(' 份待用版本，尚未改动游戏。',done.count),'success')
 }catch(e){error.value=(e as Error).message+tr('。待应用列表保持不变。')}
 finally{mode.value=''}
}
onMounted(async()=>{
 try{
  const result=await run<Row[]>('gather',group,{focus:true,onId:id=>jobId.value=id})
  if(disposed){result.forEach(release);return}
  for(const row of result){
   const a=index.value.get(row.key)
   if(a&&!row.variant)chooseVariant(row,a)
  }
  rows.value=result
 }catch(e){error.value=(e as Error).message}
 finally{mode.value=''}
})
onBeforeUnmount(()=>{disposed=true;rows.value.forEach(release)})
</script>
<template>
 <Modal :title="tr('批量导入 · ')+kindName[kind]" :width="910" :locked="busy" @close="close">
  <template #icon><FolderInput/></template>
  <div class="stack gap12 intake">
   <div v-if="loading&&rows.length" class="spread">
    <div class="segment">
     <button data-precise :class="{active:!random}" :disabled="busy" @click="random=false">{{copy('按编号配对','Match by ID')}}</button>
     <button data-random :class="{active:random}" :disabled="busy" @click="random=true"><Shuffle/>{{copy('随机分配','Shuffle')}}</button>
    </div>
    <button v-if="random" class="tool small" data-reroll :disabled="busy||!pairs.length||rows.length<2" @click="reshuffle()"><Shuffle/>{{copy('重新分配','Reshuffle')}}</button>
   </div>
   <template v-if="random&&rows.length">
    <div class="scope" data-scope>
     <Choice v-model="scope.scene" :disabled="busy" :label="tr('场景')" :placeholder="tr('全部场景')" :options="optionsFor('scene')"/>
     <Choice v-model="scope.mode" :disabled="busy" :label="tr('模式')" :placeholder="tr('全部模式')" :options="optionsFor('mode')"/>
     <Choice v-model="scope.faction" :disabled="busy" :label="tr('阵营')" :placeholder="tr('全部阵营')" :options="[tr('车手'),tr('警察')]"/>
     <Choice v-model="scope.region" :disabled="busy" :label="tr('区域')" :placeholder="tr('全部区域')" :options="optionsFor('region').sort().map(v=>({value:v,label:capitalize(v)}))"/>
     <label class="input"><Search/><input v-model="scope.query" :disabled="busy" :placeholder="tr('搜索赛事、赛道或编号')"/></label>
     <Choice v-model="scope.state" :disabled="busy" :label="tr('状态')" :placeholder="tr('全部状态')" :options="states"/>
     <button class="tool small" :disabled="busy" data-reset-scope @click="Object.assign(scope,clear)"><RotateCcw/>{{copy('清空筛选','Clear filters')}}</button>
    </div>
    <div class="cluster small summary" data-impact aria-live="polite">
     <b>{{copy('已选图片',rows.length===1?'Image':'Images')}} <em>{{rows.length}}</em></b>
     <ArrowRight/><b>{{copy('加载图',targetCount===1?'Screen':'Screens')}} <em>{{targetCount}}</em></b>
     <span class="muted">{{impact.matched}} {{copy('个赛事入口',impact.matched===1?'event entry':'event entries')}}</span>
     <span v-if="schedule">{{schedule}}</span>
     <span v-if="pending" class="accent">{{pending}} {{copy('个已有草稿',pending===1?'existing draft':'existing drafts')}}</span>
    </div>
    <p v-if="mapping.caution" class="hint"><TriangleAlert/>{{mapping.caution}}</p>
    <p v-if="impact.shared" class="hint shared"><Info/>{{copy('按游戏文件关联分配。另有 '+impact.shared+' 个筛选外入口共用这些加载图，应用后也会改变。',impact.shared===1?'One other entry uses this artwork and will change too.':'Based on game files. '+impact.shared+' entries outside your filters share these screens and will change too.')}}</p>
    <p v-else-if="targetCount" class="hint"><Info/>{{copy('按游戏文件中的关联分配，不使用个人标注中的赛事关联。','Uses links from game files, independent of your event annotations.')}}</p>
    <p v-else class="hint"><Search/>{{copy('没有符合条件的加载图。请调整筛选条件。','No loading screens match. Try a different filter.')}}</p>
    <div v-if="blockers.length" class="stack gap8 sheet scroll">
     <div v-for="{row,i} of blockers" :key="i" class="pair row gap8 problem">
      <b class="ellipsis grow">{{row.name}}</b><small class="danger wrap">{{row.error||copy('资源包只能按编号配对。','Archives require ID matching.')}}</small>
      <button class="icon small" :title="tr('从本次配对移除')" :disabled="busy" @click="remove(i)"><X/></button>
     </div>
    </div>
   </template>
   <p v-if="!random" class="hint"><Info/>{{tr("按文件名开头的资源编号或完整包名配对。点击右侧目标可改选。")}}{{video?tr('文件名末尾可用 _4K 或 _STD 指定目录。'):tr('导入前请核对画面和编号。')}}</p>
   <div v-if="!random&&rows.length" class="spread">
    <b>{{tr("已配对")}} {{count}} / {{rows.length}}</b>
    <span v-if="invalid.length" class="small accent">{{invalid.length}} {{tr("项需处理",invalid.length)}}</span>
    <span v-else class="small muted">{{tr("将生成")}} {{intended.length}} {{tr("个版本",intended.length)}}{{pending?tr(' · 替换 ')+pending+tr(' 个草稿',pending):''}}</span>
   </div>
   <div v-if="loading&&candidates.length&&!busy" class="picture-options">
    <QualityControl v-model="quality" :targets="pictures" compact allow-auto :plan="output" :pending="estimating"
     :error="qualityError" :overrides="hasOverrides" @retry="retryQuality" @uniform="overrides={}"/>
    <div class="row gap8" v-if="pictures.length">
     <small class="muted">{{tr("画面适配")}}</small>
     <div class="segment">
      <button v-for="(label,key) of fitLabels" :key="key" :class="{active:fit===key}" @click="fit=key">{{label}}</button>
     </div>
    </div>
   </div>
   <div v-if="report.length" class="sheet scroll" :class="{shuffled:random}">
    <div class="entry" v-for="({row,a,targets,issue},n) of report" :key="random?row.key:row.source?.id||n">
     <div class="pair row gap12" :class="{problem:!!issue,picture:loading}" data-import-row>
      <div class="post" :class="{checker:decal,pattern:decal}">
       <img v-if="row.source" :src="row.source.url" alt="" loading="lazy" decoding="async"/>
       <ImageOff v-else class="muted"/>
      </div>
      <div class="grow stack gap4">
       <b class="ellipsis" :title="row.name">{{row.name}}</b>
       <small v-if="row.source" class="muted ellipsis">{{dimensions(row.source.info)}} · {{passthrough(row.source)?tr('原包校验'):video?tr('转为 BIK'):fitLabels[fit]}}</small>
       <small v-else class="danger wrap">{{row.error}}</small>
      </div>
      <ArrowRight class="quiet"/>
      <button class="target gap12" :class="{static:random}" :disabled="random||busy||!!row.error" data-assign :aria-expanded="matchRow===n" @click="choose(n)">
       <Shot v-if="targets[0]" :f="targets[0]" :width="160"/>
       <div class="stack gap4 grow">
        <b class="ellipsis">{{a?title(a,targets.length===1?targets[0].variant:undefined):tr('选择素材')}}</b>
        <small v-if="issue&&!row.error" class="accent ellipsis" :title="issue">{{issue}}</small>
        <small v-else-if="a" class="muted ellipsis">{{details(secondaryRef(a),a.category)}}{{targets.some(f=>f.draft)?tr(' · 有草稿'):''}}</small>
       </div>
       <ChevronDown v-if="!random" class="muted"/>
      </button>
      <select v-if="loading&&!issue&&row.source?.kind==='picture'&&targets[0]&&currentQuality(targets[0].info)&&!output?.outputs[row.key]?.fixed"
       class="pick per-row" :aria-label="row.name+' · '+copy('输出画质','Output quality')" data-quality-row
       :value="choiceFor(row)" :disabled="busy" @change="override(row,$event)">
       <option v-for="k in (['auto',...qualities,'keep'] as QualityChoice[])" :key="k" :value="k">{{rowLabel(row,k)}}</option>
      </select>
      <Choice v-if="video&&a" v-model="row.variant" :label="tr('目标目录')" :options="variants(a)" :placeholder="variants(a).some(o=>o.value===row.variant)?undefined:tr('请选择')" :disabled="busy" class="which"/>
      <button v-if="!random" class="icon small" :title="tr('从本次配对移除')" :disabled="busy" @click="remove(n)"><X/></button>
     </div>
     <div v-if="matchRow===n" class="options stack gap8">
      <label class="input"><Search/><input type="text" :ref="el=>search=el as HTMLInputElement" v-model="query" :placeholder="tr('输入编号、名称或场景')" @keydown.enter="options.length===1&&assign(options[0])" @keydown.esc.stop="matchRow=-1"/></label>
      <div class="targets scroll">
       <button v-for="v of options" :key="v.a.key" :data-option="v.a.key" @click="assign(v)" class="row gap8" :class="{on:a?.key===v.a.key}">
        <Shot :f="v.f" :width="128"/><span class="grow ellipsis">{{title(v.a)}}</span><small v-if="video||secondaryRef(v.a)" class="mono muted">{{details(secondaryRef(v.a),video?versionName[v.f.variant]:'')}}</small>
       </button>
       <p class="small" v-if="!options.length">{{tr("没有匹配项，请尝试名称或素材编号。")}}</p>
      </div>
     </div>
    </div>
   </div>
   <div class="cluster setup" v-if="!loading&&rows.length&&!busy">
    <div v-if="adjustable" class="row gap8">
     <small class="muted">{{tr("画面适配")}}</small>
     <div class="segment">
      <button v-for="(label,key) of fitLabels" :class="{active:fit===key}" @click="fit=key">{{label}}</button>
     </div>
    </div>
    <template v-if="decal">
     <label class="check"><input type="checkbox" v-model="icon"/>{{tr("同步选择页图标")}}</label>
     <label v-if="adjustable" class="check"><input type="checkbox" v-model="compensate"/>{{tr("补偿半透明效果")}}</label>
    </template>
    <label v-if="video&&hasAudio" class="check"><input type="checkbox" v-model="audio"/>{{tr("转换时保留音频")}}</label>
   </div>
   <small class="muted" v-if="video&&rows.length">{{tr("直接校验已有 BIK，保留其内嵌音轨。其他视频按各目标的尺寸、帧率转换，默认静音。")}}</small>
   <small class="muted" v-else-if="!random&&rows.some(r=>passthrough(r.source))">{{tr("已有资源包保持内容和尺寸，核对目标一致后才可使用。画面适配只影响独立图片。")}}</small>
   <div v-if="error" class="callout error wrap"><TriangleAlert/>{{error}}</div>
   <div v-if="busy" class="stack gap8">
    <div class="row gap8"><LoaderCircle class="spinner accent"/><span class="grow ellipsis">{{job?.detail||(mode==='read'?tr('正在读取本地素材'):tr('正在准备待用版本'))}}</span><b>{{Math.floor((job?.progress||0)*100)}}%</b></div>
    <div class="progress"><i :style="{width:100*(job?.progress||0)+'%'}"/></div>
   </div>
  </div>
  <template #actions>
   <span class="grow small muted">{{tr("所有文件通过校验后才更新待应用列表")}}</span>
   <button class="btn" v-if="busy" :disabled="!job?.canCancel" @click="cancelJob(jobId)">{{tr("取消任务")}}</button>
   <template v-else>
    <button class="btn" @click="close">{{tr("关闭")}}</button>
    <button v-if="rows.length" class="btn primary" data-prepare-group :disabled="!!invalid.length||!intended.length||qualityBlocked" @click="request"><FileCheck/>{{tr("生成待用版本")}}</button>
   </template>
  </template>
 </Modal>
</template>
<style scoped>
.sheet{border:var(--line);border-radius:7px;max-height:clamp(135px,calc(100vh - 365px),470px)}
.entry+.entry{border-top:var(--line)}
.pair{padding:8px 10px 8px 15px}
.pair.problem{box-shadow:inset 2px 0 0 var(--brand)}
.pair b{font-weight:530}
.post,.target .shot{display:grid;place-items:center;flex:none;overflow:hidden;background-color:#101114;border-radius:4px;width:74px;height:48px}
.post img{width:100%;height:100%;object-fit:contain}
.post{grid-template:100% / 100%}
.target{justify-content:flex-start;flex:0 0 43%;min-width:0;padding:6px 8px;border-radius:6px;text-align:left;border:var(--line)}
.scope{display:grid;grid-template-columns:1fr 1.3fr 1fr 1.5fr;gap:8px}
.scope .input{grid-column:span 2;height:32px}
.scope .tool{justify-self:end}
.summary{gap:12px}
.summary b{font-weight:520}
.summary em{font-style:normal;font-size:1.2rem;color:var(--accent);margin-left:3px}
.summary svg{width:15px;color:var(--muted)}
.hint.shared{color:var(--accent)}
.sheet.shuffled{max-height:clamp(95px,calc(100vh - 485px),405px)}
@media(max-height:725px){
 .intake{gap:8px}.sheet.shuffled{max-height:clamp(100px,calc(100vh - 410px),310px)}
 .scope{gap:5px}.scope .input,.scope .choice{height:29px}
 .intake .hint{font-size:.87rem}
}
@media(max-width:840px){
 .scope{grid-template-columns:1fr 1.15fr 1fr 1.22fr}
 .summary{gap:8px}
}
.target.static{opacity:1;cursor:default;pointer-events:none}
.target:not(.static):hover,.target[aria-expanded=true]{background:var(--hover2);border-color:var(--brand)}
.options{padding:8px 16px 16px;background:var(--hover)}
.options .input{height:33px}
.targets{display:grid;grid-template-columns:1fr 1fr;gap:3px;max-height:172px}
.targets button{padding:5px 8px;min-width:0;text-align:left;border-radius:6px}
.targets button:hover,.targets .on{background:var(--hover2)}
.targets .on{color:var(--accent)}
.targets .shot{width:54px;height:36px}
.setup{gap:20px}
.picture-options{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:start;gap:16px}
.picture .target{flex-basis:32%}
.per-row{flex:none;width:128px;cursor:pointer;font-size:.89rem;padding:5px}
.per-row option{color:var(--ink);background:var(--plate)}
@media(max-width:815px){.picture .target{flex-basis:29%}.picture{gap:7px}.picture .target .shot{width:48px;height:36px}}
@media(max-width:925px){.picture-options{grid-template-columns:1fr;gap:6px}}
.which{width:85px}
@media(max-height:620px){.sheet{max-height:186px}.pair{padding-block:4px}.options{padding-block:6px}.targets{max-height:108px}}
</style>
