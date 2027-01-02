<script setup lang="ts">
import {tr} from '../locale'
import {computed,ref,shallowRef,watch,onBeforeUnmount} from 'vue'
import {Search,X,ScanSearch,ArrowRight,FolderOpen,ScanLine,Contact,ImagePlus,FileJson,LoaderCircle,Save,Undo2,Check,ChevronRight,
 Download,Upload,Grid2x2,MapPin,Tags,PencilLine,Info,Film,AudioLines,FileCheck2,SquareStack,ArrowUpRight} from 'lucide-vue-next'
import {db,assets,index,openAsset,see,fail,races,searchTerms,matches as searchAsset,annotated,saveNote,notify,confirmAction,pick,reveal,run,imageFilter,navigate} from '../studio'
import {api} from '../api'
import {type Asset,type Source,type Kind,title,fileOf,files as allFiles,scenes,kindName,versionName,prettyBytes,clock,shortTime,secondaryRef,details} from '../model'
import {fileBasis,evidenceLabel,folderQuery,fileDescription} from '../variants'
import Shot from './Shot.vue'
import Choice from './Choice.vue'
type Hit={key:string,score:number}
type Report={count:number,output:string,folder?:string}
type Support={name?:string,key?:string,resource_id?:string,pool?:string,movies?:string[],path:string,channels?:number,codec?:string,sample_rate?:number,duration?:number,size?:number,sha256?:string}
const tabs=[tr('截图匹配'),tr('待核对'),tr('文件引用'),tr('映射管理')]
const tab=ref(tabs[0]),busy=ref(''),query=ref(''),group=ref('screens')
const label=ref(''),type=ref(''),shot=shallowRef<Source>(),hits=shallowRef<Hit[]>([])
const data=shallowRef<Record<string,Support>>({})
const output=shallowRef<Report>()
const files=computed(()=>Object.entries(data.value).filter(([id,v])=>[id,v.path,v.name,v.codec,v.key,v.pool,v.movies?.join(' ')].join(' ').toLowerCase().includes(query.value.toLowerCase().trim())))
const sourceCount=computed(()=>assets.value.filter(a=>a.kind==='loading').length)
const unchecked=computed(()=>assets.value.flatMap(a=>a.kind==='extra'?[]:
 allFiles(a).map(r=>({a,r,basis:fileBasis(a,r)})).filter(row=>row.basis!=='game'))
 .sort((a,b)=>Number(b.basis==='unidentified')-Number(a.basis==='unidentified')||Number(!!a.a.note.confirmed)-Number(!!b.a.note.confirmed)))
const unresolved=computed(()=>unchecked.value.filter(row=>row.basis==='unidentified'))
const unknowns=computed(()=>{
 const q=searchTerms(query.value),dir=folderQuery(query.value)
 return unchecked.value.filter(({a,r,basis})=>(!type.value||a.kind===type.value)&&(!label.value||label.value===basis)&&
  (!dir||r.variant===dir)&&(!q.length||searchAsset(a,q,undefined,r.variant)))
})
const limit=ref(18)
function personal(a:Asset){
 const n=a.note
 return [n.favorite?tr('已收藏'):'',n.confirmed?tr('个人确认'):'',n.events?tr('自定义关联 ')+n.events.length+tr(' 项',n.events.length):'',
  n.name||n.name_en?tr('自定义名称'):'',n.scenes&&JSON.stringify(n.scenes)!==JSON.stringify(a.scenes)?tr('自定义场景'):'',
  ...(n.tags||[]),n.note].filter(Boolean).join(' / ')
}
const notes=computed(()=>assets.value.map(a=>({a,detail:personal(a)})).filter(row=>row.detail))
const matches=computed(()=>hits.value.flatMap(h=>{const a=index.value.get(h.key);return a?[{...h,a}]:[]}))
const picks=computed(()=>assets.value.filter(a=>a.kind==='loading'&&a.events.length>0).slice(0,5))
const types=['loading','decal','video','dashboard','plate'] as Kind[]
const evidence=computed(()=>[...new Set(unchecked.value.map(row=>row.basis))].map(value=>({value,label:evidenceLabel(value)})))
let seq=0
async function load(){
 const id=++seq
 data.value={}
 try{
  const s=await api<Record<string,Support>>('support',{group:group.value})
  if(seq===id)data.value=s
 }catch(e){fail(e)}
}
watch([tab,group],()=>{query.value='';if(tab.value===tabs[2])load()})
watch([query,label,type],()=>limit.value=18)
async function work(name:string,fn:()=>Promise<void>){
 if(busy.value)return
 busy.value=name
 try{await fn()}catch(e){fail(e)}finally{busy.value=''}
}
let leaving=false
function release(source?:Source){if(source?.url)void api('unpin',{url:source.url}).catch(()=>{})}
onBeforeUnmount(()=>{leaving=true;release(shot.value)})
function match(){
 return work(tr('正在匹配截图'),async()=>{
  const path=await pick(tr('选择带有赛事背景的游戏截图'),imageFilter())
  if(!path)return
  const s=await run<Source>('import',{path,kind:'picture'},{focus:true})
  if(leaving){release(s);return}
  release(shot.value)
  shot.value=s
  hits.value=[]
  hits.value=await run<Hit[]>('match',{source:s.id},{focus:true})
 })
}
async function generate(sheet=false){
 await work(sheet?tr('正在生成总览'):tr('正在导出映射'),async()=>{
  const report=await run<Report>(sheet?'sheet':'map_export',{},{focus:true})
  output.value=report
  notify(sheet?tr('已提取 ')+report.count+tr(' 张加载图并生成总览',report.count):tr('已导出资源映射和 ')+report.count+tr(' 项个人标注',report.count),'success',tr('定位文件'),()=>reveal(report.output))
 })
}
function read(){
 return work(tr('正在核对文件'),async()=>{
  const path=await pick(tr('导入 HPR Studio 映射'),tr('HPR Studio 映射|*.json'))
  if(!path)return
  const r=await run('map_read',{path},{focus:true})
  if(!r.count){notify(tr('此文件没有个人标注可导入。'));return}
  confirmAction(tr('合并 ')+r.count+tr(' 份标注？',r.count),tr('其中 ')+r.replace+tr(' 项已有个人记录。仅覆盖文件中指定的字段，列表整体替换。旧版空白和默认场景将跳过，空赛事列表仍会清空个人关联。导入前会保留快照。'),tr('合并标注'),async()=>{
   await run('map_import',{path,sha256:r.sha256},{refresh:true,focus:true});notify(tr('已导入 ')+r.count+tr(' 份标注',r.count),'success')
  })
 })
}
function undo(item:{when:string,id:string,count:number}){
 confirmAction(tr('恢复 ')+shortTime(item.when)+tr(' 的标注？'),tr('当前标注、收藏和自定义赛事关联将切换到选中的 ')+item.count+tr(' 份记录。恢复前将自动保留当前快照。',item.count),tr('恢复标注'),async()=>{
  await run('map_undo',{id:item.id},{refresh:true,focus:true});notify(tr('标注已恢复'),'success')
 })
}
function confirm(a:Asset){
 confirmAction(tr('确认「')+title(a)+tr('」的映射？'),tr('只会记录你的个人确认。请先核对关联赛事，画面相似度不会转为游戏实测结论。'),tr('确认映射'),async()=>{
  await saveNote(a.key,{confirmed:true});notify(tr('个人确认已保存'),'success')
 })
}
</script>
<template>
 <section class="page lab">
  <div class="page-inner">
   <header class="head">
    <h1>{{tr("素材研究")}}</h1>
    <div class="row">
     <button class="tool" @click="navigate('extra')"><Grid2x2/>{{tr("辅助图标")}}</button>
     <button class="btn" @click="navigate('map')"><MapPin/>{{tr("赛事地图")}}</button>
    </div>
   </header>
   <div class="tabs">
    <button v-for="name of tabs" :class="{active:tab===name}" @click="tab=name">{{name}}</button>
   </div>
   <div class="callout neutral" v-if="busy"><LoaderCircle class="spinner"/>{{busy}}</div>
   <template v-if="tab===tabs[0]">
    <section class="matcher">
     <button class="pickshot stack center" @click="match" :disabled="!!busy" data-match>
      <img v-if="shot" :src="shot.url" :alt="shot.name"/>
      <template v-else><ScanLine/><b>{{tr("选择游戏截图")}}</b><span class="muted small">{{tr("保留完整画面和黑边即可")}}</span></template>
     </button>
     <div class="stack grow gap12">
      <span class="eyebrow">LOADING SCREEN</span>
      <h2 class="ellipsis">{{shot?.name||tr('从一张截图定位加载图')}}</h2>
      <p>{{tr("对比当前游戏的")}} {{sourceCount}} {{tr("张背景。匹配时避开赛事说明、奖励和提示区域。分数表示画面相似度，结果需自行核对。")}}</p>
      <div class="cluster">
       <button class="btn primary" :disabled="!!busy" @click="match"><ImagePlus/>{{shot?tr('换一张截图'):tr('选择截图')}}</button>
       <button class="btn" :disabled="!!busy||!sourceCount" @click="generate(true)" data-sheet><Contact/>{{tr("导出全部图片与总览")}}</button>
      </div>
     </div>
    </section>
    <div class="stack gap12" v-if="matches.length">
     <div class="spread"><h3>{{tr("相似画面 ·")}} {{matches.length}}</h3><small class="muted">{{tr("点击画面放大，核对后可修正关联")}}</small></div>
     <div class="hit-grid">
      <article class="hit stack gap8" v-for="{a,score} of matches" :key="a.key">
       <button @click="see(fileOf(a))" class="preview"><Shot :f="fileOf(a)" :width="660"/><span class="similarity mono">{{(score*100).toFixed(2)}}%</span></button>
       <button class="spread fill" @click="openAsset(a.key)"><b class="ellipsis">{{title(a)}}</b><small v-if="secondaryRef(a)" class="mono muted">{{a.ref}}</small></button>
       <p class="small ellipsis" :title="races(a).map(e=>e.name_en).join(' · ')">{{races(a).length}} {{tr("个入口 ·",races(a).length)}} {{races(a)[0]?.name_en||tr('暂无赛事')}}</p>
       <div class="spread">
        <button class="btn small" @click="annotated=a.key"><PencilLine/>{{tr("修正关联")}}</button>
        <button v-if="!a.note.confirmed" class="tool small" @click="confirm(a)"><Check/>{{tr("个人确认")}}</button>
        <small v-else class="sky">{{tr("个人已确认")}}</small>
       </div>
      </article>
     </div>
    </div>
    <div v-else-if="!busy" class="stack gap12">
     <div class="spread"><h3>{{tr("当前加载图")}}</h3><button class="link" @click="navigate('loading')">{{tr("浏览全部")}} {{sourceCount}} {{tr("张",sourceCount)}}<ArrowRight/></button></div>
     <div class="reference">
      <button v-for="a of picks" :key="a.key" @click="openAsset(a.key)" class="stack gap6">
       <Shot :f="fileOf(a)"/><small class="race muted">{{a.ref}}</small>
      </button>
     </div>
     <div class="hint"><Info/>{{tr("找不到对应画面时，可从素材详情中的「编辑标注」手动关联多个赛事。")}}</div>
    </div>
   </template>
   <template v-else-if="tab===tabs[1]">
    <div class="spread">
     <div class="stack gap6"><h2>{{tr("未在游戏中验证的素材")}}</h2><p>{{tr("按文件列出，普通与 4K 目录分别核对。")}}{{unresolved.length}} {{tr("项用途待识别。个人标注按编号共享。",unresolved.length)}}</p></div>
     <button v-if="unresolved.length" class="btn" @click="label='unidentified';type='';query=''">{{tr("只看待识别")}}</button>
    </div>
    <div class="row">
     <label class="input grow"><Search/><input v-model="query" :placeholder="tr('名称、资源编号、标签或备注')"/><button @click="query=''" v-if="query"><X/></button></label>
     <Choice v-model="type" :options="types.map(value=>({value,label:kindName[value]}))" :placeholder="tr('全部素材')" :label="tr('类型')"/>
     <Choice v-model="label" :options="evidence" :placeholder="tr('全部依据')" :label="tr('依据')"/>
     <small class="muted">{{unknowns.length}} {{tr("项",unknowns.length)}}</small>
    </div>
    <div class="rows">
      <article v-for="{a,r,basis} in unknowns.slice(0,limit)" :key="r.rel" class="row gap16" :data-variant="r.variant" :title="fileDescription(a,r)">
       <button class="still" @click="see(r)" :disabled="!!r.error"><Shot :f="r" :play="a.kind==='video'" :width="320"/></button>
       <button class="stack grow gap6 left" @click="openAsset(a.key,r.variant)">
       <b class="ellipsis">{{title(a,r.variant)}}</b>
        <small class="muted ellipsis"><template v-if="a.kind==='video'">{{versionName[r.variant]}} {{tr("目录 ·")}} </template>{{details(secondaryRef(a),a.category,a.note.note||scenes(a).join(' / ')||tr('暂无使用场景'))}}</small>
      </button>
      <span class="badge sky" v-if="a.note.confirmed">{{tr("个人确认")}}</span>
       <span class="badge" :class="basis==='unidentified'?'accent':'muted'">{{evidenceLabel(basis)}}</span>
      <button class="btn small" @click="annotated=a.key"><PencilLine/>{{tr("标注")}}</button>
       <button class="icon" @click="openAsset(a.key,r.variant)" :title="tr('打开素材')"><ArrowUpRight/></button>
     </article>
     <button class="btn more" v-if="limit<unknowns.length" @click="limit+=36">{{tr("再显示")}} {{Math.min(36,unknowns.length-limit)}} {{tr("项",Math.min(36,unknowns.length-limit))}}</button>
     <div class="empty" v-if="!unknowns.length"><ScanSearch/>{{tr("没有匹配的素材")}}</div>
    </div>
   </template>

   <template v-else-if="tab===tabs[2]">
    <div class="row gap16">
     <div class="segment">
      <button :class="{active:group==='screens'}" @click="group='screens'"><Film/>{{tr("菜单引用")}}</button>
      <button :class="{active:group==='sps'}" @click="group='sps'"><AudioLines/>{{tr("SPS 音频")}}</button>
     </div>
     <label class="input grow"><Search/><input v-model="query" :placeholder="tr('编号、场景或文件路径')"/><button @click="query=''" v-if="query"><X/></button></label>
     <small class="muted">{{files.length}} {{tr("项",files.length)}}</small>
    </div>
    <p class="small">{{group==='screens'?tr('这些文件记录了场景可以调用的视频。实际播放取决于画质设置、进入顺序和轮换。'):tr('SPS 是单独存放的音频。仅展示文件属性，没有已证实的视频对应关系时不作关联。')}}</p>
    <div class="rows resources">
     <article v-for="[id,row] of files" :key="id" class="row gap16">
      <div class="grow stack gap6">
       <div class="row"><b class="ellipsis">{{row.name||id}}</b><small class="muted ellipsis">{{row.pool||row.codec}}</small></div>
       <code class="muted">{{row.path}}</code>
       <small v-if="row.resource_id!=null" class="quiet mono">{{row.key}} · {{row.resource_id}}</small>
      </div>
      <div v-if="group==='screens'" class="cluster pool">
       <button class="btn small mono" v-for="id of row.movies" :disabled="!index.has('v'+id)" @click="openAsset('v'+id)">{{id}}</button>
      </div>
      <div v-else class="row gap16 small muted selectable" :title="row.sha256">
       <span>{{row.channels}} {{tr("声道",row.channels)}}</span><span>{{row.sample_rate}} Hz</span><span>{{prettyBytes(row.size||0)}}</span>
       <b class="mono white">{{clock(row.duration)}}</b>
      </div>
     </article>
     <div class="empty" v-if="!files.length"><Search/>{{tr("当前没有匹配的引用")}}</div>
    </div>
   </template>
   <template v-else>
    <div class="stack gap8">
     <h2>{{tr("个人映射与标注")}}</h2>
     <p>{{tr("导出的 JSON 包含游戏引用、各目录的实测范围和")}} {{notes.length}} {{tr("项个人标注。导入时只合并个人字段，保留工作室的文件引用和实测记录。",notes.length)}}</p>
    </div>
    <div class="cluster">
     <button class="btn primary" @click="generate()" :disabled="!!busy" data-export><Download/>{{tr("导出映射")}}</button>
     <button class="btn" @click="read" :disabled="!!busy" data-import><Upload/>{{tr("导入映射")}}</button>
    </div>
    <div v-if="db?.imports.length" class="stack">
     <h3>{{tr("标注快照")}}</h3>
     <div class="rows">
      <article class="row gap16" v-for="item of db.imports" :key="item.id">
       <FileCheck2 class="quiet"/><b class="race">{{shortTime(item.when)}}</b>
       <span class="grow muted">{{item.count}} {{tr("项标注",item.count)}}</span>
       <button class="btn small" data-undo @click="undo(item)"><Undo2/>{{tr("恢复此快照")}}</button>
      </article>
     </div>
    </div>
    <div class="stack">
     <h3>{{tr("已记录的素材")}}</h3>
     <div class="rows">
     <article v-for="{a,detail} in notes" :key="a.key" class="row gap16">
       <button class="grow left stack gap6" @click="openAsset(a.key)">
        <b class="ellipsis">{{title(a)}}</b>
       <small class="ellipsis muted">{{details(secondaryRef(a),detail)}}</small>
       </button>
       <button class="btn small" @click="annotated=a.key"><PencilLine/>{{tr("编辑标注")}}</button>
      </article>
      <div class="empty" v-if="!notes.length"><Tags/><h3>{{tr("尚未添加个人标注")}}</h3><p>{{tr("打开素材详情即可修改名称、添加备注或修正赛事映射。")}}</p><button class="link" @click="tab=tabs[1]">{{tr("查看待核对素材")}}<ArrowRight/></button></div>
     </div>
    </div>
   </template>
   <div class="output spread" v-if="output">
    <div class="stack grow gap4"><b>{{output.folder?tr('已导出 ')+output.count+tr(' 张图片与总览',output.count):tr('已导出映射文件')}}</b>
     <code class="muted">{{output.output}}</code>
     <small v-if="output.folder" class="muted selectable">{{tr("单图目录")}}　{{output.folder}}</small>
    </div>
    <button class="btn" @click="reveal(output.output)"><FolderOpen/>{{output.folder?tr('定位总览'):tr('定位文件')}}</button>
    <button class="icon" @click="output=undefined"><X/></button>
   </div>
  </div>
 </section>
</template>
<style scoped>
.lab{container-type:inline-size}
.lab .page-inner{max-width:1150px;gap:21px}
.matcher{display:flex;align-items:center;gap:clamp(20px,4cqw,56px);padding-block:12px 29px;border-bottom:var(--line)}
.matcher p{max-width:500px}.matcher .cluster{margin-top:8px}
.pickshot{width:41%;aspect-ratio:16/9;background-color:#1c1e21;border:1px dashed #56585e;border-radius:8px;align-items:center;overflow:hidden}
.pickshot:hover{background-color:var(--glow);border-color:var(--brand)}.pickshot:has(img){border:var(--line)}
.pickshot img{width:100%;height:100%;object-fit:contain;min-height:0}
.pickshot svg.lucide{width:34px;height:34px;stroke-width:1.4;color:var(--accent)}
.reference{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}
.reference button:hover img{opacity:.8}
.hit-grid{display:grid;gap:26px 18px;grid-template-columns:repeat(auto-fill,minmax(min(248px,100%),1fr))}
.hit .preview{display:block;position:relative}
.hit .similarity{position:absolute;bottom:7px;right:8px;padding:3px 6px;border-radius:4px;color:white;background:#0a0b0dd9}
.hit .mono{font-size:12px}
.rows{border-top:var(--line)}
.rows article{padding:13px 6px;border-bottom:var(--line)}
.rows article:hover{background:#ffffff03}
.rows .still{width:92px;display:block}.still .shot{aspect-ratio:16/9}
.rows .left{text-align:left;align-items:stretch}
.more{display:flex;margin:18px auto}
.resources .pool{flex-basis:48%;justify-content:flex-end}
.pool button{font-family:var(--mono);font-size:.9rem}
.output{background:var(--plate);border:var(--rimline);padding:13px 17px;border-radius:6px;order:0}
.output:has(code){position:sticky;bottom:0;box-shadow:0 5px 25px #0002}
@container(max-width:820px){.pickshot{width:40%}.matcher{padding-block:0 15px;gap:18px}.matcher .stack{gap:6px}.lab .page-inner{gap:15px}.hit-grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:16px 12px}.lab .matcher p{font-size:.94rem}}
</style>
