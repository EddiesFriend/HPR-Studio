<script setup lang="ts">
import {text,tr} from '../locale'
import {computed,ref,watch} from 'vue'
import {Star,ChevronLeft,ChevronRight,ArrowUpRight,Import,Expand,BookOpen,ShieldCheck,PencilLine,ChevronDown,FileCheck,
 History,Undo2,Eye,ScanLine,Inbox,Trash2,Gamepad2,CheckCircle2,TriangleAlert,RotateCcw,FolderPlus,SquareArrowOutUpRight,
 Download,Zap,LockKeyhole,Layers3,Clock,Link,Image,Info} from 'lucide-vue-next'
import {db,mapping,session,file as currentFile,variant,annotated,applyDrafts,prefs,preferences,see,advance,inspectorPage,
 edit,checkChanges,navigate,hideDraft,selectedRace,races,fileRaces,pinScheme,notify,fail,run,pick,favorite,galleryKeys,
 editingBusy,pendingReview,byPath,regenerate,remember,exportFiles,startExport} from '../studio'
import {type Asset,type Origin,type Variant,type FileItem,type Race,activeChange,clock,versionName,subtitle,scenes,files,fileOf,
 title,secondaryRef,spec,hasChange,sameDraft,ownsSlot,onlyIcon,kindOne,dimensions,capitalize,prettyBytes,shortTime,basisName} from '../model'
import Shot from './Shot.vue'
import VariantSelect from './VariantSelect.vue'
import EventRows from './EventRows.vue'
const props=defineProps<{asset:Asset}>()
const a=computed(()=>props.asset)
const f=computed(()=>fileOf(a.value,variant.value))
const movie=computed(()=>a.value.kind==='video'),decal=computed(()=>a.value.kind==='decal'),loading=computed(()=>a.value.kind==='loading')
const valid=computed(()=>!f.value.error&&a.value.kind!=='extra')
const impacted=computed(()=>fileRaces(a.value))
const personal=computed(()=>a.value.note.events?races(a.value):[])
const section=inspectorPage
const sections=['main','links','versions','evidence'] as const
const history=computed(()=>db.value?.details.history.filter(t=>t.seal===db.value?.details.backup?.manifest_sha256&&t.state==='committed'&&(t.items.some(x=>x.rel===f.value.rel)||ownsSlot(t,f.value.key)))||[])
const meta=computed(()=>a.value.meta)
const matchedSample=computed(()=>!f.value.error&&!!f.value.sha256&&f.value.sha256===meta.value.variant_names?.[f.value.variant]?.sha256)
const cat=computed(()=>byPath.value.get('DECALLIBRARY/'+meta.value.cat_file))
const shadow=computed(()=>{
 const o=db.value?.details.scan?.overrides
 return o?.uncertain?tr('无法核对 update 目录，请检查路径后重新扫描。'):o?.files?.includes(f.value.rel.toUpperCase())?tr('update 目录有同名文件，读取顺序未核实，已暂停应用。'):''
})
const linked=computed(()=>scenes(a.value))
const hoverDraft=ref(false)
const from=computed(()=>hoverDraft.value&&f.value.draft?'draft':'current')
const size=computed(()=>f.value.info)
const impactName=computed(()=>loading.value?tr('关联 ')+impacted.value.length:movie.value?tr('场景'):tr('位置'))
const status=computed(()=>a.value.observation?.verifiedVariants&&!a.value.observation.verifiedVariants.includes(f.value.variant)?tr('此目录未实测'):(basisName[a.value.basis]||a.value.basis))
const first=computed(()=>!!f.value.baseline)
const onDemand=computed(()=>db.value?.details.backup?.mode==='demand')
const labels=computed(()=>({main:tr('详情'),links:impactName.value,versions:tr('版本'),evidence:tr('依据')}))
const info=computed(()=>[
 [tr('当前格式'),[size.value.format,dimensions(size.value)].join('   ·   ')],
 ...(movie.value?[[tr('帧率'),size.value.fps?.toFixed(2)+' fps'],[tr('时长'),clock(size.value.duration,true)],[tr('内嵌音轨'),size.value.audio||tr('无')]]:[]),
 ...(loading.value?[[tr('显示比例'),'16∶9'],[tr('纹理容量'),prettyBytes(size.value.capacity!)],[tr('资源 ID'),size.value.internal_id]]:[]),
 ...(decal.value||loading.value?[[tr('纹理层数'),size.value.levels||size.value.mips||'—']]:[]),
 [tr('文件大小'),prettyBytes(f.value.size,2)],
])
function restore(origin:Origin,label:string,id?:string){
 void checkChanges([spec(f.value,origin,id)],label+' · '+title(a.value,f.value.variant))
}
async function importStock(){
 try{
  const v=f.value
  const suffix=v.rel.split('.').at(-1)
  const path=await pick(tr('核对与当前 Steam 版本相同的文件'),tr('游戏素材|*.')+suffix)
  if(path){await run('stock_import',{...spec(v),path},{focus:true,refresh:true});notify(tr('已核对清单，候选文件已归档。'),'success')}
 }catch(e){fail(e)}
}
watch(variant,()=>hoverDraft.value=false)
</script>
<template>
 <aside class="inspector">
  <div class="inspect-head spread gap4">
   <span class="race muted ellipsis"><span :class="{'ref-kind':secondaryRef(a)}">{{a.kind==='extra'?'BIN':kindOne[a.kind]}} <span v-if="secondaryRef(a)" class="quiet">/</span> </span>{{secondaryRef(a)}}</span>
   <div class="row gap4">
    <button class="icon small" :class="{'active-star':a.note.favorite}" @click="favorite(a)" :title="movie?tr('收藏按编号保留两个目录，最近打开区分目录'):a.note.favorite?tr('移除收藏'):tr('收藏')"><Star/></button>
    <button class="icon small" :title="tr('编辑名称、标签与映射')" data-note @click="annotated=a.key"><PencilLine/></button>
    <span class="sep"/>
    <button class="icon small" :disabled="galleryKeys.length<2" :title="tr('上一项')" @click="advance(-1)"><ChevronLeft/></button>
    <button class="icon small" :disabled="galleryKeys.length<2" :title="tr('下一项')" @click="advance(1)"><ChevronRight/></button>
   </div>
  </div>
  <div class="inspect-body scroll grow">
   <div class="ins-preview stack">
    <button class="hero-preview" @click="see(f,from)" data-preview :disabled="!!f.error&&from==='current'" :title="movie?tr('播放视频'):tr('大图预览')">
     <Shot :f="f" :width="720" :from="from" :play="movie" eager>
      <i class="expand"><Expand/></i>
      <span v-if="movie" class="vtime race">{{clock(from==='current'?size.duration:f.draft?.info.duration)}}</span>
     </Shot>
    </button>
    <div class="spread" v-if="movie||decal||f.draft">
     <VariantSelect v-if="movie" :asset="a" :chosen="f.variant" @change="v=>{variant=v;remember(fileOf(a,v))}"/>
     <div class="backdrop-pick row gap6" v-if="decal">
      <button v-for="(label,key) of {pattern:tr('透明'),dark:tr('深色'),light:tr('浅色')}" :key="key" :class="['checker',key,{active:prefs.checker===key}]" :title="label+tr('背景')" @click="preferences({checker:key})"/>
     </div>
     <div class="segment" v-if="f.draft">
      <button :class="{active:!hoverDraft}" @click="hoverDraft=false">{{tr("当前")}}</button><button :class="{active:hoverDraft}" @click="hoverDraft=true">{{tr("待用")}}</button>
     </div>
    </div>
    <div class="title-block stack gap4">
     <h2 class="wrap">{{title(a,f.variant)}}</h2>
     <div class="minor wrap" v-if="subtitle(a)&&title(a)!==subtitle(a)">{{subtitle(a)}}</div>
    </div>
    <div class="cluster gap6 line-info">
     <span class="badge" :class="f.error?'danger':hasChange(f)||f.categoryIssue||f.external?'accent':'muted'">{{activeChange(f)}}</span>
     <span class="badge" :class="status===tr('游戏内实测')?'positive':'muted'">{{status}}</span>
     <span v-if="a.note.confirmed" class="badge sky">{{tr("个人确认")}}</span>
    </div>
   </div>
   <div class="tabs inspect-tabs">
    <button v-for="s of sections" :key="s" :class="{active:s===section}" :data-section="s" @click="section=s">{{labels[s]}}</button>
   </div>
   <section class="inspect-section stack gap16">
    <div class="callout error" v-if="f.error"><TriangleAlert/>{{f.error}}</div>
    <div v-if="f.error&&f.sha256&&f.baseline&&f.modified&&a.kind!=='extra'" class="stack">
     <p class="small">{{text('目标已损坏。退出游戏后可保留损坏文件副本，恢复备份中的内容。','This file is damaged. Close the game to keep a copy of the damaged file and restore your backup.')}}</p>
     <button class="btn" @click="restore('baseline',tr('恢复已损坏的素材'))"><RotateCcw/>{{onDemand?text('恢复首次写入前的版本','Restore first-write backup'):tr("恢复接管前版本")}}</button>
    </div>
    <template v-if="section==='main'">
     <div v-if="decal" class="stack gap6">
      <div class="spread"><b>{{a.category}}</b><span class="muted small">{{tr("车库 · 图案")}}</span></div>
      <div v-if="meta.tab_hint" class="location">{{meta.tab_hint}}</div>
      <div v-if="meta.column&&meta.row" class="row gap6"><span class="accent">{{tr("第")}} {{meta.column}} {{tr("列")}}</span><span class="quiet">/</span><span>{{text("第","Row")}} {{meta.row}} {{tr("行")}}</span><small class="muted">{{tr("从左上起算")}}</small></div>
      <div v-if="cat&&!f.categoryIssue" class="row picker-status">
       <Shot :f="cat" :extra="{role:'slot',icon:String(size.resource_ids?.I)}" :width="128"/>
       <div class="stack gap4 grow"><b>{{tr("选择页图标")}}</b><small class="muted">{{f.categoryModified?tr('已修改 · '):''}}{{size.resource_ids?.I}}</small></div>
       <button class="tool small" :disabled="editingBusy||!!shadow" @click="regenerate([f])" data-rebuild :title="tr('使用当前图案重新生成缩略图和选择页图标')"><RotateCcw/>{{tr("更新图标")}}</button>
      </div>
      <p class="callout" v-if="f.categoryIssue">{{f.categoryIssue}}{{tr("。导入时可关闭图标同步。")}}</p>
     </div>
     <template v-else-if="loading">
      <div class="stack gap8">
       <div class="spread"><b>{{mapping.label}}{{tr("入口")}}</b><button class="link" data-all-events @click="section='links'">{{tr("查看全部")}} {{impacted.length}} <ArrowUpRight/></button></div>
       <EventRows :items="impacted.slice(0,3)" :confirmed="a.observation?.confirmedEvents"/>
       <p class="small accent" data-map-warning v-if="mapping.notice">{{mapping.notice}}</p>
       <p class="small" v-if="!mapping.caution&&impacted.length>1">{{tr("替换将影响共用这张图的入口。")}}</p>
       <button class="link small" v-if="a.note.events" @click="section='links'">{{tr("个人映射")}}　{{personal.length}} {{tr("个入口",personal.length)}}<ChevronRight/></button>
      </div>
     </template>
     <div class="stack gap8" v-else-if="movie">
      <div class="spread"><b>{{a.category}}</b><button class="link" @click="section='links'">{{linked.length}} {{tr("个场景",linked.length)}} <ArrowUpRight/></button></div>
      <div class="row gap8 small subtle"><span>{{dimensions(size)}}</span><span class="sep"/>{{size.fps?.toFixed(2)}} fps<span class="sep"/>{{size.codec}}</div>
      <p class="small" v-if="[tr('主菜单'),tr('线上多人')].includes(a.category)">{{tr("背景会轮换，需等游戏选中这个编号。")}}</p>
     </div>
     <div v-else class="hint"><LockKeyhole/>{{a.key.startsWith('aCAT_')?tr('选择页由多张图案共用。请在车辆贴图内同步或更新单个图标。'):tr('编辑器控件仅供查看。')}}</div>
     <p v-if="shadow" class="callout">{{shadow}}</p>
     <p class="small" v-if="movie&&meta.variant_names&&from==='current'">{{matchedSample?tr('普通和 4K 目录的参考画面不同，当前文件已匹配对应样本。'):tr('当前画面未匹配参考样本，请按目录、编号和预览核对目标。')}}</p>
     <div v-if="a.note.note||a.note.tags?.length" class="stack gap8">
      <div class="cluster"><small v-for="tag of a.note.tags" :key="tag" class="badge muted">{{tag}}</small></div><p class="small" style="white-space:pre-wrap">{{a.note.note}}</p>
     </div>
     <div class="refresh stack gap6" v-if="valid">
      <div class="hint" :class="{positive:f.hot}"><Zap v-if="f.hot"/><Clock v-else/>{{f.hot?tr('离开场景后可尝试热替换'):tr('退出后应用')}}</div>
      <p v-if="f.hot||session.gameOn" class="small">{{f.instruction}}</p>
     </div>
     <div class="stack gap8">
      <div class="spread small" v-for="entry of info" :key="''+entry[0]"><span class="muted">{{entry[0]}}</span><span class="subtle">{{entry[1]}}</span></div>
      <button class="spread link" v-if="valid" @click="section='versions'"><span class="row gap6"><ShieldCheck/>{{first?(onDemand?text('可恢复首次写入前的副本','First-write backup available'):tr('可恢复到接管前版本')):onDemand?text('首次写入时自动备份','Backed up on first write'):tr('尚无接管前备份')}}</span><ChevronRight/></button>
     </div>
    </template>
    <template v-else-if="section==='links'">
     <div class="spread"><b>{{loading?tr('关联赛事入口'):movie?tr('引用场景'):tr('游戏位置')}}</b>
      <button class="link" @click="annotated=a.key"><PencilLine/>{{tr("修正")}}</button>
     </div>
     <template v-if="loading">
      <p class="small accent" data-map-warning v-if="mapping.notice">{{mapping.notice}}</p>
      <p class="small">{{mapping.label}} · {{impacted.length}} {{tr("个入口。个人标注仅用于查找和校对，替换仍可能影响全部引用。",impacted.length)}}</p>
      <EventRows data-reference-events :items="impacted" :confirmed="a.observation?.confirmedEvents"/>
      <template v-if="a.note.events"><h4>{{tr("个人映射 ·")}} {{personal.length}}</h4>
       <EventRows v-if="personal.length" data-personal-events :items="personal" :confirmed="a.observation?.confirmedEvents"/>
       <p class="small" v-else>{{tr("你取消了所有个人关联。")}}</p>
      </template>
     </template>
     <template v-else>
      <div class="stack gap8" v-if="decal"><h3>{{a.category}}</h3><p>{{meta.tab_hint}}</p><b v-if="meta.column">{{tr("第")}} {{meta.column}} {{tr("列 · 第")}} {{meta.row}} {{tr("行")}}</b>
       <code>{{meta.cat_file}}</code></div>
      <div class="cluster"><span v-for="s of linked" :key="s" class="badge">{{s}}</span></div>
      <template v-if="a.screens?.length"><h4>{{tr("界面引用")}}</h4><code class="muted">{{a.screens.join(' · ')}}</code></template>
      <p v-if="movie" class="small">{{tr("同一编号在不同界面可能不会每次播放。场景引用可用于定位，实际显示以游戏为准。")}}</p>
     </template>
    </template>
    <template v-else-if="section==='versions'">
     <div v-if="f.draft" class="stack gap8 version-row">
      <div class="spread"><b>{{tr("待应用")}}</b><small class="mono muted">{{prettyBytes(f.draft.size)}}</small></div>
      <p class="small">{{f.draft.name}}</p>
      <div class="cluster"><button class="btn small" @click="see(f,'draft')"><Eye/>{{tr("比较")}}</button><button class="btn small" @click="pinScheme([f])"><FolderPlus/>{{tr("保存方案")}}</button><button class="icon small" :title="tr('移出待应用')" @click="hideDraft([f])"><Trash2/></button></div>
     </div>
     <div class="stack gap8 version-row">
      <div class="spread"><b>{{tr("当前使用")}}</b><small class="mono muted">{{prettyBytes(f.size)}}</small></div>
      <p class="small">{{activeChange(f)}} · {{f.info.format}}</p>
      <div class="cluster" v-if="valid"><button class="btn small" @click="see(f)"><Eye/>{{tr("预览")}}</button><button class="btn small" @click="pinScheme([f],'current')"><FolderPlus/>{{tr("保存方案")}}</button></div>
     </div>
     <div class="stack gap8 version-row" v-if="valid">
      <div class="spread"><b>{{onDemand?text('首次写入前版本','Before first write'):tr("接管前版本")}}</b><ShieldCheck class="positive" v-if="first"/></div>
      <template v-if="first">
       <p class="small">{{f.categoryIssue?tr('分类图标不可核对'):hasChange(f)?tr('与当前内容不同'):tr('与当前内容一致')}} · {{f.stock===true?tr('匹配 Steam 本地清单'):f.stock===false?tr('与本地清单不同'):tr('无对应清单证据')}}</p>
       <div class="cluster">
        <button class="btn small" @click="see(f,'baseline')"><Eye/>{{tr("预览")}}</button>
        <button class="btn small" v-if="hasChange(f)" @click="restore('baseline',onDemand?text('恢复首次写入前的版本','Restore first-write backup'):tr('恢复接管前版本'))" data-restore><RotateCcw/>{{tr("恢复")}}</button>
       </div>
      </template>
      <p class="small" v-else-if="onDemand">{{text('此文件尚未保护。首次写入之前会自动备份并校验。','No copy yet. Studio automatically backs up and verifies this file before the first write.')}}</p>
      <button v-else class="btn" @click="navigate('backup')"><ShieldCheck/>{{tr("备份管理")}}</button>
     </div>
     <div v-if="first&&valid&&f.stock!==true" class="stack gap8 version-row">
      <b>{{tr("游戏原版核对")}}</b>
      <template v-if="f.stockCopy">
       <p class="small">{{tr("已保存与本地清单校验值相同的来源。")}}</p>
       <div class="cluster"><button class="btn small" @click="see(f,'stock')"><Eye/>{{tr("预览")}}</button><button class="btn small" @click="restore('stock',tr('恢复清单对应版本'))"><RotateCcw/>{{tr("恢复")}}</button></div>
      </template>
      <template v-else><p class="small">{{tr("没有已核验的原版副本，保留你现有的素材。")}}{{f.stock===false?tr('可导入同版本文件，核对通过后再恢复。'):tr('此项目前无法核实来源。')}}</p>
       <button v-if="db?.stock.available&&f.stock===false" class="btn small" @click="importStock"><FileCheck/>{{tr("核对本地文件")}}</button></template>
     </div>
     <div class="stack gap12" v-if="valid">
      <div class="spread"><b>{{tr("修改前副本")}}</b><span class="muted small">{{history.length}} {{tr("份",history.length)}}</span></div>
      <p v-if="!history.length" class="small">{{tr("每次应用前会自动保存当前文件。")}}</p>
      <div class="stack gap6" v-for="(h,i) of history" :key="h.id">
       <small>{{i===0?tr('上一次修改前'):h.label}}</small>
       <div class="spread"><span class="muted small">{{shortTime(h.started_at)}}</span>
        <div class="row gap4"><Shot v-if="cat&&onlyIcon(h,f)" :f="cat" from="history" :extra="{id:h.id,role:'slot',icon:String(size.resource_ids?.I)}" :width="128" style="width:34px" :title="tr('本次仅修改选择页图标')"/><button v-else class="icon small" :title="tr('预览')" @click="see(f,'history',h.id)"><Eye/></button><button class="icon small" @click="startExport([spec(f,'history',h.id)])" :title="tr('导出修改前版本')"><Download/></button><button class="btn small" @click="restore('history',tr('恢复历史版本'),h.id)"><Undo2/>{{onlyIcon(h,f)?tr('恢复图标'):tr('恢复')}}</button></div>
       </div>
      </div>
     </div>
    </template>
    <template v-else>
     <div class="stack gap6">
      <b>{{tr("验证范围")}}</b>
      <p v-if="movie||loading" class="small muted">{{text('以下记录来自测试时的素材，当前内容请以预览为准。','These records refer to the tested files. Preview the selected version to see its contents.')}}</p>
      <p class="small" v-if="a.observation"><b v-if="movie&&a.observation.verifiedVariants?.length">{{a.observation.verifiedVariants.map(v=>versionName[v]).join('、')}} {{tr("目录实测 ·")}} </b>{{a.observation.summary}}</p>
      <p class="small" v-if="a.historicalObservation">{{tr("接管时记录 ·")}} {{a.historicalObservation.summary}}</p>
      <p v-for="e of [...a.evidence,...a.notes]" :key="e" class="small">{{e}}</p>
      <p v-if="decal&&meta.special_mask" class="accent small">{{tr("该图案使用特殊遮罩，建议先保留接管前版本并检查透明边缘。")}}</p>
      <p v-if="meta.slot_confidence==='grid'" class="small">{{tr("选择页相似度")}} {{Math.round(meta.slot_score*100)}}%<template v-if="!a.observation"> {{tr("· 此图案未单独上车确认")}}</template>。</p>
     </div>
     <div class="stack gap8"><b>{{tr("当前路径")}}</b><code class="muted">{{f.rel}}</code>
      <span class="small muted">SHA-256</span><code class="muted">{{f.sha256}}</code>
     </div>
     <div v-if="meta.stem" class="stack"><b>{{tr("内部名称")}}</b><code>{{meta.stem}}</code></div>
     <div v-if="size.internal_ids" class="stack gap8">
      <b>{{tr("纹理引用")}}</b>
      <div class="spread" v-for="(v,k) in size.internal_ids" :key="k"><code class="muted">{{k}} {{size.resource_ids?.[k]}}</code><code>{{v}}</code></div>
      <div class="cluster channels" v-if="decal">
       <div v-for="(label,role) in {D:tr('颜色'),M:tr('控制图'),I:tr('缩略图')}" :key="role" v-show="size.internal_ids[role]">
        <Shot v-if="size.internal_ids[role]" :f="f" :extra="{role}" :width="224"/><small class="muted">{{role}} · {{label}}</small>
       </div>
       <div v-if="cat&&!f.categoryIssue">
        <Shot :f="cat" :extra="{role:'slot',icon:String(size.resource_ids?.I)}" :width="128"/><small class="muted">{{tr("CAT · 选择页")}}</small>
       </div>
      </div>
     </div>
     <div v-if="a.observation?.evidence?.length" class="stack gap8"><b>{{tr("测试记录")}}</b><code class="muted">{{a.observation.evidence.join(' · ')}}</code></div>
    </template>
   </section>
  </div>
  <div v-if="valid" class="action-bar stack gap8">
   <span class="small ellipsis muted" v-if="f.draft">{{tr("待应用 ·")}} {{f.draft.name}}</span>
   <div class="row gap8">
    <button class="btn large" @click="exportFiles([f])" data-export :title="tr('导出当前')+kindOne[a.kind]" :aria-label="tr('导出当前素材')"><Download/></button>
    <button :class="['btn','large','grow',{primary:!f.draft}]" :disabled="editingBusy||!!shadow" @click="edit(f)" data-edit><Import/>{{a.kind==='dashboard'?tr('仪表盘设计器'):f.draft?tr('换素材'):movie?tr('导入视频'):tr('导入图片')}}</button>
    <button class="btn primary large grow" v-if="f.draft" :disabled="pendingReview||!!shadow||sameDraft(f)" @click="applyDrafts([f])" data-apply><CheckCircle2/>{{sameDraft(f)?tr('内容相同'):tr('应用')}}</button>
    <button class="btn large" v-else-if="hasChange(f)&&first" @click="section='versions'"><History/>{{tr("恢复")}}</button>
   </div>
  </div>
 </aside>
</template>
<style scoped>
.inspector{display:flex;flex-direction:column;overflow:hidden;flex:none;width:var(--right);border-left:var(--line);background:var(--panel);--p:clamp(16px,1.3vw,23px)}
.inspect-head{padding:12px var(--p) 11px;flex:none}
@media(max-width:1210px){.ref-kind:lang(en){display:none}}
.inspect-head .race{font-size:.9rem}.inspect-head .race .quiet{margin:0 4px}
.inspect-body{overflow-y:auto;scrollbar-gutter:stable}
.ins-preview,.inspect-section,.inspect-tabs{margin:0 calc(var(--p) - 8px) 0 var(--p)}
.inspect-section{padding:16px 1px 21px;font-size:.96rem}
.ins-preview{gap:12px;padding-bottom:12px}
.hero-preview{position:relative;cursor:zoom-in;display:block;width:100%}
.hero-preview:focus-visible{border-radius:6px}
.hero-preview .shot.decal-shot{height:clamp(137px,27vh,340px);aspect-ratio:auto}
.hero-preview :deep(.decal-shot>img){padding:5%}
.expand,.vtime{position:absolute;z-index:1;right:8px;bottom:8px;border-radius:4px;padding:5px;background:#0d0f12a8;display:inline-flex;align-items:center;color:white}
.expand svg{height:14px;width:14px}
.vtime{left:8px;right:auto;font-size:.85rem;padding:3px 6px}
.hero-preview:hover .expand{background:#0d0f12e0}
.title-block h2{font-size:1.34rem;font-weight:590}
.title-block .minor{font:13px/1.4 var(--race);color:var(--muted);letter-spacing:.03em}
.inspect-tabs{gap:0;justify-content:space-between;position:sticky;top:0;background:var(--panel);z-index:5}
.inspect-tabs button{font-size:.915rem}
.refresh{padding:12px;background:var(--hover);border-radius:6px}
.refresh .hint{font-weight:510;color:var(--body)}.refresh .hint.positive{color:var(--green)}
.version-row{border-bottom:var(--line);padding-bottom:14px}
.action-bar{padding:14px var(--p);border-top:var(--line)}
.action-bar .btn.grow{padding-inline:6px}
.backdrop-pick .checker{width:20px;height:20px;border-radius:4px;--tile:5px}
.backdrop-pick .active{outline:1px solid var(--brand);outline-offset:1px}
.location{font-size:.98rem;color:var(--body)}
.picker-status{padding:9px 0 0}.picker-status .shot{width:45px}.picker-status b{font-size:.88rem}
.channels{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.channels>div{width:100%;text-align:center}
.channels small{font-size:.79rem}
@media(max-height:615px){.inspect-head{padding-block:5px}.action-bar{padding-block:8px}.ins-preview{gap:8px;padding-bottom:6px}.title-block h2{font-size:1.23rem}.inspect-section{padding-top:11px}.inspect-tabs{height:34px}}
</style>
