<script setup lang="ts">
import {inScope} from '../shuffle'
import {tr,english,text as copy} from '../locale'
import {computed,nextTick,onMounted,onUnmounted,reactive,ref,watch} from 'vue'
import {Search,X,SlidersHorizontal,LayoutGrid,Rows3,Heart,PanelRight,Map as MapIcon,ScanSearch,Star,Play,Check,Square,
 Download,RotateCcw,CheckSquare,Inbox,ImageOff,ArrowUpDown,ChevronDown,FolderPlus,Import,ChevronRight,Shuffle,PanelRightClose,ListFilter,FileCheck,CheckCircle2,Eye,Film} from 'lucide-vue-next'
import {assets,db,prefs,recentFiles,preferences,current,item,variant,preview,focusTick,nowPage,navigate,file as currentFile,
 showInspector,favorite,checked,selectAsset,edit,see,videoSettings,pinScheme,resetFilters,matches,races,searchTerms,searchFile,overlay,
 exportFiles,regenerate,importMany,index,editor,notify,applyDrafts,tasksVisible,galleryKeys,galleryVersions,filters as f,clearFilters,rescan} from '../studio'
import {type Asset,type Variant,type Kind,type Race,type FileItem,kindName,title,spec,versionName,
 activeChange,secondaryRef,details,clock,capitalize} from '../model'
import {states,matchesState,folderQuery,fileBadge,otherBadge,fileDescription,stockUnknown} from '../variants'
import Shot from './Shot.vue'
import Choice from './Choice.vue'
const list=ref<HTMLDivElement>(),search=ref<HTMLInputElement>()
const filterOpen=ref(false),selecting=ref(false)
const y=ref(0),width=ref(0),height=ref(0),page=nowPage.value
const isDecal=page==='decal'||page==='extra',isLoading=page==='loading',isMovie=page==='video'
const name=page==='favorites'?tr('收藏'):kindName[page as Kind]
const all=computed(()=>assets.value.filter(a=>page==='favorites'?a.note.favorite:a.kind===page))
const uniq=(arr:string[])=>Array.from(new Set(arr.filter(Boolean)))
const cats=computed(()=>{
 const ranked=isDecal?[...all.value].sort((a,b)=>a.meta.category_id-b.meta.category_id):all.value
 const kinds=uniq(ranked.map(a=>a.category))
 if(isMovie){
  const order=[tr('主菜单'),tr('线上多人'),tr('生涯地图'),tr('启动与标题'),tr('生涯开场'),tr('赛事过场'),tr('赛道过场')]
  return kinds.sort((a,b)=>(order.includes(a)?order.indexOf(a):100)-(order.includes(b)?order.indexOf(b):100))
 }
 return kinds
})
const catalog=computed(()=>cats.value.map(c=>{
 const id=all.value.find(a=>a.category===c)?.meta.category_id
 return {value:c,label:(isDecal&&id!=null?String(id+1).padStart(2,'0')+'  ':'')+c+'    '+all.value.filter(a=>a.category===c).length}
}))
const options=(k:'scene'|'region'|'mode')=>uniq((db.value?.events||[]).map(a=>a[k]))
const preferred=reactive(new Map<string,Variant>())
if(page==='favorites')for(const {file} of recentFiles.value){
 if(file.variant!=='file'&&!preferred.has(file.key))preferred.set(file.key,file.variant)
}
function rememberVersion(){
 if(item.value?.kind==='video')preferred.set(item.value.key,variant.value)
}
rememberVersion()
const query=computed(()=>searchTerms(f.query))
const directory=computed(()=>folderQuery(f.query))
const compared=computed(()=>f.state===stockUnknown()||!!(db.value?.stock.available&&db.value.stock.when))
const resolved=computed(()=>{
 const map=new Map<string,FileItem>()
 for(const a of all.value){
  const r=searchFile(a,a.kind==='video'?query.value:[],preferred.get(a.key)||prefs.defaultMovie as Variant,directory.value,f.state,f.edition)
  if(r)map.set(a.key,r)
 }
 return map
})
const activeFile=(a:Asset)=>resolved.value.get(a.key)!
const allSelected=computed(()=>!!visible.value.length&&checked.value.length===visible.value.length)
const isGrid=computed(()=>prefs.mode==='grid')
const filtered=computed(()=>Object.entries(f).some(([k,v])=>!!v&&k!=='sort'))
const selected=computed(()=>checked.value.filter(k=>resolved.value.has(k)).map(k=>index.value.get(k)!))
const selectionFiles=computed(()=>selected.value.map(activeFile))
const bulkEdit=computed(()=>selected.value.length>0&&selected.value.every(a=>a.kind===selected.value[0].kind&&['loading','decal'].includes(a.kind)))
const bulkDrafts=computed(()=>selectionFiles.value.filter(s=>s.draft))
function applicable(e:Race){
 return inScope(e,f)
}
const visible=computed(()=>{
 const q=query.value
 const filtersRace=!!(f.faction||f.region||f.mode||f.scene)
 const result=all.value.filter(a=>{
  if(f.category&&a.category!==f.category||f.kind&&a.kind!==f.kind)return false
  if(!resolved.value.has(a.key))return false
  return (!filtersRace&&(!q.length||a.kind==='video'))||matches(a,q,filtersRace?applicable:undefined)
 })
 if(f.sort==='name')result.sort((a,b)=>title(a,activeFile(a).variant).localeCompare(title(b,activeFile(b).variant),english.value?'en':'zh-CN',{numeric:true}))
 if(f.sort==='id')result.sort((a,b)=>a.ref.localeCompare(b.ref,'en',{numeric:true}))
 if(f.sort==='use')result.sort((a,b)=>races(b).length-races(a).length)
 if(f.sort==='duration')result.sort((a,b)=>(activeFile(b).info.duration||0)-(activeFile(a).info.duration||0))
 if(f.sort==='default'&&page==='decal')result.sort((a,b)=>((a.meta.category_id??99)-(b.meta.category_id??99))||((a.meta.slot??999)-(b.meta.slot??999)))
 if(f.sort==='default'&&isMovie)result.sort((a,b)=>cats.value.indexOf(a.category)-cats.value.indexOf(b.category))
 return result
})
const sortOptions=[{value:'default',label:page==='decal'?tr('游戏顺序'):isMovie?tr('按场景'):tr('默认顺序')},{value:'name',label:tr('名称')},{value:'id',label:tr('编号')},
 ...(isLoading?[{value:'use',label:tr('关联最多')}]:isMovie?[{value:'duration',label:tr('时长')}]:[])]
const metrics=computed(()=>{
 const gap=isDecal?11:14
 const ideal=(isDecal?(english.value?160:139):english.value?243:219)*prefs.scale
 const cols=isGrid.value?Math.max(1,Math.round((width.value+gap)/(ideal+gap))):1
 const tile=Math.max(0,(width.value-(cols-1)*gap)/cols)
 const image=Math.round(tile*(isDecal?0.92:9/16))
 const step=isGrid.value?image+(english.value&&isDecal?59:47):68
 const rows=Math.ceil(visible.value.length/cols)
 return {gap,cols,tile,image,step,rows}
})
const viewRange=computed(()=>{
 const {cols,step,rows}=metrics.value
 const start=Math.max(0,Math.floor(y.value/step)-1)
 const end=Math.min(rows,Math.ceil((y.value+height.value)/step)+2)
 return {a:start*cols,b:end*cols,offset:start*step,full:step*rows}
})
const slice=computed(()=>visible.value.slice(viewRange.value.a,viewRange.value.b).map((a,i)=>{
 const r=activeFile(a)
 const other=f.edition||directory.value?'':otherBadge(a,r,compared.value)
 const description=[title(a,r.variant),a.meta.tab_hint||a.category,fileDescription(a,r),other].filter(Boolean).join('\n')
 return {a,i:viewRange.value.a+i,r,badge:fileBadge(r,compared.value),other,description}
}))
function choose(a:Asset){
 const r=activeFile(a)
 selectAsset(a,r.variant,false)
 if(preview.value?.key===a.key&&preview.value.from==='current'&&preview.value.variant!==r.variant)preview.value=spec(r)
}
function moveTo(key:string,center=false){
 const i=visible.value.findIndex(a=>a.key===key)
 if(!list.value||i<0)return
 const row=Math.floor(i/metrics.value.cols)*metrics.value.step,h=metrics.value.step
 if(center||row<list.value.scrollTop||row+h>list.value.scrollTop+height.value){
  list.value.scrollTop=center?row-(height.value-h)/2:row<list.value.scrollTop?row:row+h-height.value
  y.value=list.value.scrollTop
 }
}
function refreshSelection(){
 galleryKeys.value=visible.value.map(a=>a.key)
 galleryVersions.value=new Map(visible.value.map(a=>[a.key,activeFile(a).variant]))
 const a=visible.value.find(a=>a.key===current.value)||visible.value[0]
 if(!a)current.value=''
 else if(a.key!==current.value||activeFile(a).variant!==variant.value)choose(a)
 if(checked.value.length)checked.value=checked.value.filter(k=>galleryKeys.value.includes(k))
}
// Range selection stays anchored through consecutive Shift+arrows and Shift+clicks.
let rangeAnchor=''
function select(i:number,ctrl=false,shift=false){
 const a=visible.value[i]
 if(!a)return
 if(!shift)rangeAnchor=''
 const anchor=rangeAnchor||current.value
 const j=visible.value.findIndex(x=>x.key===anchor)
 if(shift&&j>=0)rangeAnchor=anchor
 if(shift&&j>=0)checked.value=visible.value.slice(Math.min(i,j),Math.max(i,j)+1).map(x=>x.key)
 else if(ctrl||selecting.value){
  checked.value=checked.value.includes(a.key)?checked.value.filter(k=>k!==a.key):[...checked.value,a.key]
 }else checked.value=[]
 choose(a)
 list.value?.focus({preventScroll:true})
}
function selectAll(){rangeAnchor='';checked.value=allSelected.value?[]:visible.value.map(a=>a.key)}
function reset(){clearFilters();selecting.value=false;filterOpen.value=false}
function deselect(){rangeAnchor='';checked.value=[];selecting.value=false}
function open(i:number){const a=visible.value[i];choose(a);see(activeFile(a))}
function key(e:KeyboardEvent){
 if(overlay.value||editor.value||tasksVisible.value||e.isComposing||e.defaultPrevented)return
 if((e.key==='f'&&e.ctrlKey)||e.key==='/'&&!(e.target as Element)?.closest('input,textarea')){
  e.preventDefault();search.value?.select();return
 }
 if(e.key==='Escape'){
  if(filterOpen.value){filterOpen.value=false;return}
  if(checked.value.length||selecting.value)deselect()
  else if(f.query){f.query='';list.value?.focus()}
  return
 }
 const target=e.target as Element
 if(target?.closest?.('input,textarea,select,[contenteditable]'))return
 if(target?.closest?.('button')&&!(target.closest('.side,.toolbar')&&e.key.startsWith('Arrow')))return
 const n=visible.value.findIndex(a=>a.key===current.value),m=metrics.value
 if(n<0)return
 let k=n
 switch(e.key){
  case 'ArrowUp':k-=m.cols;break
  case 'ArrowDown':k+=m.cols;break
  case 'ArrowRight':k++;break
  case 'ArrowLeft':k--;break
  case 'Home':k=0;break
  case 'End':k=visible.value.length-1;break
  case 'PageUp':k-=Math.max(1,Math.floor(height.value/m.step))*m.cols;break
  case 'PageDown':k+=Math.max(1,Math.floor(height.value/m.step))*m.cols;break
  case ' ':case 'Enter':e.preventDefault();open(n);return
  case 'a':if(e.ctrlKey){e.preventDefault();selectAll()}return
  default:return
 }
 e.preventDefault()
 k=Math.min(Math.max(0,k),visible.value.length-1)
 if(e.shiftKey)select(k,false,true)
 else{rangeAnchor='';choose(visible.value[k]);list.value?.focus({preventScroll:true})}
 moveTo(current.value)
}
let observer:ResizeObserver
// A direct jump or an explicit switch in the inspector must not be replaced
// by the first hit when the same tick also clears or changes the filters.
let keepKey=''
function keepSelection(){
 keepKey=current.value
 nextTick(()=>{keepKey=''})
}
watch(resetFilters,()=>{rangeAnchor='';rememberVersion();keepSelection()},{flush:'sync'})
watch([current,variant],([key,v],[previous])=>{
 const a=item.value,r=currentFile.value
 if(!a||a.kind!=='video'||!r||nowPage.value!==page||!resolved.value.has(key)||activeFile(a).variant===v)return
 if(key!==previous){choose(a);return}
 // The inspector and viewer also allow switching to the other directory.
 // Keep that explicit choice, relaxing only incompatible predicates.
 keepSelection()
 rememberVersion()
 if(f.edition)f.edition=v
 if(!matchesState(a,r,f.state)){f.state='';notify(tr('此目录不符合原状态，已清除状态筛选。'))}
 if((directory.value&&directory.value!==v)||!matches(a,query.value,undefined,v))f.query=''
 nextTick(()=>moveTo(key))
})
watch(visible,refreshSelection,{immediate:true})
watch(f,()=>{
  if(list.value)list.value.scrollTop=0
  y.value=0;deselect()
   if(visible.value.length)choose(visible.value.find(a=>a.key===keepKey)||visible.value[0])
   if(keepKey)nextTick(()=>moveTo(current.value,true))
 })
watch(focusTick,()=>nextTick(()=>moveTo(current.value,true)))
watch(()=>[prefs.scale,prefs.mode],()=>nextTick(()=>moveTo(current.value)))
onMounted(()=>{
 let first=true
 observer=new ResizeObserver(()=>{
  if(!list.value)return
  const widthBefore=width.value
  width.value=Math.max(1,list.value.clientWidth-8)
  height.value=list.value.clientHeight
  if(first||widthBefore!==width.value){first=false;nextTick(()=>moveTo(current.value))}
 })
 observer.observe(list.value!)
 window.addEventListener('keydown',key)
})
onUnmounted(()=>{observer.disconnect();window.removeEventListener('keydown',key)})
</script>
<template>
 <div class="gallery grow" :class="[page,{'gallery-grid':isGrid,'gallery-list':!isGrid}]">
  <div class="toolbar stack">
   <div class="head">
    <div class="titleline"><h1>{{name}}</h1><span :title="isMovie?tr('按编号统计，每项操作对应画面标出的目录'):''">{{visible.length.toLocaleString()}} <template v-if="filtered">/ {{all.length.toLocaleString()}}</template></span></div>
    <div class="row gap6">
     <button v-if="isLoading" class="tool small wide-tool" @click="navigate('map')" :title="tr('赛事地图')"><MapIcon/>{{tr("赛事地图")}}</button>
     <button v-if="isLoading" class="tool small wide-tool" @click="navigate('research')" :title="tr('匹配游戏截图')"><ScanSearch/>{{tr("截图匹配")}}</button>
     <button v-if="isLoading" data-shuffle :aria-label="copy('随机分配','Shuffle')" class="tool small import-set" :title="copy('随机分配图片到筛选出的加载图','Shuffle images across filtered loading screens')" @click="importMany('loading',undefined,true)"><Shuffle/><span>{{copy('随机分配','Shuffle')}}</span></button>
     <button v-if="isMovie||isLoading||page==='decal'" data-import-group :aria-label="tr('批量导入')" class="tool small import-set" :title="tr('批量导入不同素材，按编号配对')" @click="importMany(page as Kind)"><Import/><span>{{tr("批量导入")}}</span></button>
     <div class="segment">
      <button :class="{active:isGrid}" :title="tr('画廊')" @click="preferences({mode:'grid'})"><LayoutGrid/></button>
      <button :class="{active:!isGrid}" :title="tr('列表')" @click="preferences({mode:'list'})"><Rows3/></button>
     </div>
     <button class="icon multi" :title="tr('多选 · Ctrl 或 Shift + 单击')" :class="{on:selecting||checked.length}" @click="selecting||checked.length?deselect():selecting=true"><CheckSquare/></button>
     <button class="icon" :class="{on:showInspector}" :title="showInspector?tr('收起详情'):tr('展开详情')" @click="showInspector=!showInspector"><PanelRight/></button>
    </div>
   </div>
   <button v-if="isMovie&&!db?.rad" data-rad-link class="rad-link" @click="videoSettings">
    <Film/><span class="grow">{{tr("预览 Bink 2 和转换视频需要 RAD Video Tools")}}</span><b>{{tr("去配置")}}</b><ChevronRight/>
   </button>
   <div class="row gap8 filters">
    <label class="input grow"><Search/><input type="text" ref="search" v-model="f.query" :placeholder="isLoading?tr('搜索赛事、赛道或编号'):isDecal?tr('搜索图案、标签或编号'):tr('搜索名称、场景或编号')" @keydown.enter="list?.focus()"/><button v-if="f.query" @click="f.query=''" :title="tr('清空搜索')"><X/></button></label>
    <Choice v-if="page==='favorites'" v-model="f.kind" :label="tr('类型')" :placeholder="tr('全部类型')" :options="Object.entries(kindName).map(([value,label])=>({value,label}))"/>
    <Choice v-if="isMovie||page==='decal'" v-model="f.category" :label="tr('分类')" :placeholder="isMovie?tr('全部场景'):tr('全部分类')" :options="catalog" class="categories"/>
    <Choice v-if="isLoading" v-model="f.faction" :label="tr('阵营')" :placeholder="tr('全部阵营')" :options="[tr('车手'),tr('警察')]"/>
    <Choice v-if="isLoading" v-model="f.mode" :label="tr('模式')" :placeholder="tr('全部模式')" :options="options('mode')" class="modes"/>
    <button class="btn more" :class="{on:filterOpen||f.state||f.scene||f.region||f.edition||f.sort!=='default'}" @click="filterOpen=!filterOpen" :title="tr('筛选、排序和显示')"><SlidersHorizontal/><span>{{tr("筛选")}}</span><i v-if="f.state||f.scene||f.region||f.edition" class="dot"/></button>
   </div>
   <div class="advanced stack gap12" v-if="filterOpen">
    <div class="cluster">
     <Choice v-model="f.state" :label="tr('状态')" :placeholder="tr('全部状态')" :options="states"/>
     <Choice v-if="isLoading" v-model="f.scene" :label="tr('场景')" :placeholder="tr('全部场景')" :options="options('scene')"/>
     <Choice v-if="isLoading" v-model="f.region" :label="tr('区域')" :placeholder="tr('全部区域')" :options="options('region').sort().map(v=>({value:v,label:capitalize(v)}))" class="regions"/>
     <Choice v-if="isMovie" v-model="f.edition" :label="tr('视频目录')" :placeholder="tr('全部目录')" :options="[{value:'4k',label:tr('4K 目录')},{value:'std',label:tr('普通目录')}]"/>
     <button class="tool small" @click="reset">{{tr("重置")}}</button>
    </div>
    <div class="cluster">
     <ArrowUpDown class="muted"/><Choice v-model="f.sort" :label="tr('排序')" :options="sortOptions"/>
     <div class="segment" v-if="isDecal"><button v-for="(n,k) of {pattern:tr('透明'),light:tr('浅色'),dark:tr('深色')}" :key="k" :class="{active:prefs.checker===k}" @click="preferences({checker:k})">{{n}}</button></div>
     <label v-if="isGrid" class="row gap8 small muted">{{tr("缩略图")}}<input type="range" min=".7" max="1.65" step=".05" :value="prefs.scale" @input="preferences({scale:+($event.target as HTMLInputElement).value})" style="width:100px"/></label>
    </div>
   </div>
   <div v-if="!filterOpen&&(f.region||f.scene||f.state||f.edition)" class="cluster">
    <button v-for="k in (['region','scene','state','edition'] as const).filter(k=>f[k])" :key="k" class="btn small on" @click="f[k]=''">{{k==='edition'?(f[k]==='4k'?'4K':tr('普通')):f[k]}}<X/></button>
    <button class="tool small" @click="reset">{{tr("清空筛选")}}</button>
   </div>
   <div class="batch cluster" v-if="selecting||checked.length">
    <label class="check"><input type="checkbox" :checked="allSelected" @change="selectAll"/>{{checked.length?tr('已选 ')+checked.length:tr('全选')}}</label>
    <span class="grow"/>
    <button class="tool small" v-if="selected.length&&selected.every(a=>a.kind==='decal'&&a.meta.cat_file&&!a.files.file?.categoryIssue)" @click="regenerate(selectionFiles)" :title="tr('由当前图案重新生成选择页图标')"><RotateCcw/>{{tr("更新图标")}}</button>
    <button class="tool small" v-if="selected.length&&!selected.some(a=>a.kind==='extra')" data-export-batch @click="exportFiles(selectionFiles)"><Download/>{{tr("导出")}}</button>
    <button v-if="bulkEdit" class="tool small" @click="edit(selectionFiles[0],'',selectionFiles)"><Import/>{{tr("导入同一张图")}}</button>
    <button v-if="selected.length&&!selected.some(a=>a.kind==='extra')" class="tool small" @click="pinScheme(selectionFiles,'current')"><FolderPlus/>{{tr("保存方案")}}</button>
    <button v-if="bulkDrafts.length" class="btn small primary" @click="applyDrafts(bulkDrafts)">{{tr("应用待用版本 (")}}{{bulkDrafts.length}})</button>
    <button class="icon small" :title="tr('退出多选')" @click="deselect"><X/></button>
   </div>
  </div>
  <div class="viewport grow" tabindex="0" ref="list" @scroll="y=($event.target as HTMLDivElement).scrollTop" :aria-label="name">
   <div v-if="!visible.length" class="empty">
    <Star v-if="page==='favorites'&&!all.length"/><ImageOff v-else/>
    <h3>{{filtered?tr('没有符合条件的素材'):page==='favorites'?tr('还没有收藏'):tr('未发现这类素材')}}</h3>
    <p v-if="filtered">{{tr("尝试其他关键词或清空筛选条件。")}}</p>
    <p v-else-if="page==='favorites'">{{tr("点击素材上的星标，常用的贴图、加载图和背景视频会集中在这里。")}}</p>
    <p v-else>{{tr("检查安装目录和文件状态，再重新扫描。")}}</p>
    <button v-if="filtered" class="btn" @click="reset">{{tr("清空筛选")}}</button>
    <button v-else-if="page==='favorites'" class="btn" @click="navigate('loading')">{{tr("浏览赛事加载图")}}</button>
    <button v-else class="btn" @click="rescan()">{{tr("重新扫描")}}</button>
   </div>
   <div v-else class="tracks" :style="{height:viewRange.full+'px'}">
    <div class="tiles" :style="{transform:'translateY('+viewRange.offset+'px)',gridTemplateColumns:'repeat('+metrics.cols+',minmax(0,1fr))',gridAutoRows:metrics.step+'px',columnGap:metrics.gap+'px'}">
     <div v-for="{a,r,i,badge,other,description} in slice" :key="a.key" :data-key="a.key" :data-variant="r.variant" class="tile" :class="{selected:current===a.key,picked:checked.includes(a.key)}"
      :title="description" role="button" :aria-label="description" :aria-pressed="current===a.key"
      @click="select(i,$event.ctrlKey,$event.shiftKey)" @dblclick="open(i)">
      <Shot :f="r" :width="isGrid?(isDecal?320:prefs.scale>1.2?720:480):192" :style="isGrid?{height:metrics.image+'px'}:{}" :alt="title(a,r.variant)">
       <div v-if="isGrid" class="tile-over">
        <span v-if="badge" class="state ellipsis" :class="badge.tone">{{badge.name}}</span>
        <span class="grow"/>
        <button v-if="(selecting||checked.length)" class="overbtn" :class="{on:checked.includes(a.key)}" :title="tr('选择')" @dblclick.stop @click.stop="select(i,true,false)"><Check v-if="checked.includes(a.key)"/><Square v-else/></button>
        <button v-else :class="['overbtn','star',{kept:a.note.favorite}]" :title="a.note.favorite?tr('移除收藏'):tr('收藏')" @click.stop="favorite(a)" @dblclick.stop><Star :class="{'active-star':a.note.favorite}"/></button>
       </div>
       <span class="duration race" v-if="isGrid&&a.kind==='video'">
        <i v-if="other" class="dot accent" :title="other"/><small>{{versionName[r.variant]}}</small>
        <Play fill="currentColor"/>{{clock(r.info.duration)}}
       </span>
      </Shot>
      <div class="caption">
       <b class="ellipsis">{{title(a,r.variant)}}</b>
       <small v-if="isGrid&&secondaryRef(a)" class="race ellipsis">{{a.ref}}</small>
       <small v-if="!isGrid" class="muted ellipsis"><template v-if="a.kind==='video'"><i v-if="other" class="dot accent" :title="other"/>{{versionName[r.variant]}} · </template>{{details(secondaryRef(a),a.category)}}</small>
      </div>
      <template v-if="!isGrid">
       <span class="list-meta ellipsis">{{isLoading?races(a).length+tr(' 个赛事入口',races(a).length):a.kind==='video'?clock(r.info.duration):a.meta.tab_hint||r.info.format}}</span>
       <span class="list-state small muted ellipsis" :class="{accent:badge&&badge.tone!=='unknown'}">{{badge?.name||activeChange(r)}}</span>
       <button class="icon small" :title="tr('预览')" @click.stop="open(i)"><Eye/></button>
       <button class="icon small" :class="{'active-star':a.note.favorite}" :title="tr('收藏')" @click.stop="favorite(a)"><Star/></button>
      </template>
     </div>
    </div>
   </div>
  </div>
 </div>
</template>
<style scoped>
.gallery{display:flex;flex-direction:column;container-type:inline-size;position:relative}
.toolbar{flex:none;padding:var(--pad) var(--pad) 14px;gap:15px}
.rad-link{display:flex;align-items:center;gap:7px;padding:8px 11px;background:var(--glow);border-radius:6px;text-align:left;font-size:.9rem}
.rad-link b,.rad-link svg{color:var(--accent)}
.rad-link:hover b{text-decoration:underline}
.toolbar .filters .input{height:33px;min-width:0}
.filters .input button svg{width:14px}
.filters .categories{max-width:31%}
.filters .modes{max-width:22%}
.advanced .regions{max-width:240px}
.advanced .choice{height:30px}
.filters .choice{flex-shrink:1}
.advanced{padding:12px 13px;background:var(--panel);border:var(--line);border-radius:7px;animation:in var(--time)}
.batch{background:var(--plate);padding:6px 9px;border-radius:6px;flex-wrap:wrap}
.batch .check{margin:0 6px}
.viewport{outline:0;overflow-y:scroll;overscroll-behavior:contain;padding-inline:calc(var(--pad) - 4px) calc(var(--pad) - 12px);position:relative;overflow-anchor:none;contain:layout paint}
.tracks{position:relative;width:100%}
.tiles{position:absolute;top:0;left:4px;right:4px;display:grid;align-items:start;padding-top:3px}
.tile{min-width:0;cursor:pointer;position:relative}
.gallery-grid .tile .shot{width:100%;border-radius:7px;aspect-ratio:auto}
.gallery-grid .tile .shot:deep(img){transition:transform .19s var(--easing),opacity var(--time)}
.gallery-grid .tile:hover .shot:deep(img){transform:scale(1.027)}
.tile .shot{outline:1px solid transparent;outline-offset:2px;transition:outline-color var(--time)}
.gallery-grid .tile:hover .shot{outline-color:#ffffff47}
.gallery-grid .tile:is(.selected,.picked) .shot{outline-color:var(--brand);outline-width:2px}
.gallery-grid .tile.picked:not(.selected) .shot{outline-color:#cc9a67;outline-width:1px}
.gallery-grid .caption{display:flex;align-items:baseline;justify-content:space-between;gap:8px;margin-top:9px}
.caption b{font-size:.95rem;color:var(--body);font-weight:490}
.caption small{flex:none;font-size:.84rem}
.gallery-grid .caption small{color:var(--quiet);letter-spacing:.025em;max-width:46%}
.tile:is(.selected,.picked) .caption b,.tile:hover .caption b{color:var(--ink)}
.tile:is(.selected,.picked) .caption small{color:var(--accent)}
.tile-over{display:flex;align-items:flex-start;position:absolute;z-index:2;inset:8px 8px auto;pointer-events:none;gap:5px}
.overbtn{width:26px;height:26px;border-radius:5px;background:#0d1013bc;color:#fff;pointer-events:auto;box-shadow:0 1px 6px #0002}
.overbtn svg{width:15px;height:15px}.overbtn.on{color:var(--brand-ink);background:var(--brand)}
.tile:not(:hover) .star:not(.kept,:focus-visible){opacity:0}
.overbtn:hover{background:#141519}
.state{font-size:11px;color:var(--ink);line-height:1.6;padding:1px 6px;border-radius:4px;font-weight:550;background:#0e1114dc}
.state.draft{color:var(--brand-ink);background:var(--brand)}
.state.broken{color:var(--danger)}.state.mod{color:var(--green)}
.state.prior{color:var(--accent)}.state.unknown{color:var(--body)}
.tile-over .state{min-width:0}.tile-over .overbtn{flex:none}
.duration{position:absolute;bottom:8px;right:8px;display:flex;gap:6px;align-items:center;background:#090a0bd9;color:white;border-radius:4px;padding:4px 7px;font-size:12px;line-height:1}
.duration small{font-size:11px}.caption .dot{margin-right:5px}
.duration svg.lucide{width:10px;height:10px}
.gallery-list .tile{display:flex;min-width:0;align-items:center;gap:13px;height:65px;background:transparent;border:1px solid transparent;border-bottom-color:var(--rule);padding:0 10px}
.gallery-list .tile:hover{background:var(--hover)}
.gallery-list .tile:is(.selected,.picked){background:var(--glow);border-color:#ffa16566;border-radius:6px}
.gallery-list .shot{width:79px;height:45px;border-radius:5px}
.gallery-list .caption{display:flex;flex-direction:column;gap:5px;flex:1;min-width:0}
.list-meta{max-width:24%;width:145px;font-size:.89rem;color:var(--muted)}
.list-state{width:100px}
.gallery-grid:is(.decal,.extra):lang(en) .caption{flex-direction:column;align-items:stretch;gap:2px;margin-top:6px}
.gallery-grid:is(.decal,.extra):lang(en) .caption small{max-width:none;font-size:.78rem}
@container(max-width:960px){.wide-tool{display:none}}
@container(max-width:690px){.import-set span{display:none}.import-set{padding-inline:6px}}
@container(max-width:490px){.toolbar .head{gap:6px;flex-wrap:wrap}.titleline h1{font-size:1.4rem}}
@container(max-width:755px){.wide-tool{display:none}.toolbar{gap:11px}.list-meta{display:none}.filters .more{padding:0 8px}}
@container(max-width:570px){
 .filters .more span,.gallery-list .list-state{display:none}
 .filters{gap:5px}.filters .input{gap:4px;padding-inline:7px}
 .gallery-list .tile{padding:0 6px;gap:8px}
 .filters .choice:deep(select){padding:0 20px 0 7px}
 .filters .choice:deep(svg.lucide){right:5px}
 .gallery-grid .caption{gap:4px}.gallery-grid .caption small{font-size:10px}
}
@media(max-height:615px){.toolbar{gap:8px;padding-block:10px}.advanced{padding-block:7px;gap:7px}.titleline h1{font-size:1.45rem}}
</style>
