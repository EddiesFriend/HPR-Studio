<script setup lang="ts">
import {language,systemLanguage,text,tr,type Language} from '../locale'
import {computed,ref,watch} from 'vue'
import {Languages,FolderOpen,RefreshCw,ShieldCheck,HardDrive,Settings2,Palette,Clapperboard,Keyboard,Info,Check,Download,Archive,Activity,FileSearch} from 'lucide-vue-next'
import {changingLanguage,setLanguage,db,session,assets,prefs,connect,configuring,activeJobs,rescan,navigate,preferences,radSetup,systemDpi,confirmAction,notify,run,fail} from '../studio'
import {prettyBytes,shortTime,files,kindName,buildLabel} from '../model'
import {api} from '../api'
import {resolutionLabel,type GameDisplay} from '../quality'
import Mark from './Mark.vue'
const info=computed(()=>db.value!.details)
const display=ref<GameDisplay>(),resolutionError=ref('')
const presets=['1280x720','1600x900','1920x1080','2560x1440','3440x1440','3840x2160','7680x4320']
const custom=ref(!!prefs.qualityDisplay&&!presets.includes(prefs.qualityDisplay))
const manual=ref(prefs.qualityDisplay?prefs.qualityDisplay.split('x').map(Number):[1920,1080])
const valid=computed(()=>{
 const [w,h]=manual.value
 return Number.isInteger(w)&&Number.isInteger(h)&&w>=640&&h>=360&&Math.max(w,h)<=16384&&w/h>=.5&&w/h<=6
})
async function detect(){
 try{
  display.value=await api<GameDisplay>('quality_display')
  if(!custom.value&&!prefs.qualityDisplay)manual.value=[display.value.width,display.value.height]
 }catch(e){resolutionError.value=(e as Error).message}
}
void detect()
function chooseResolution(e:Event){
 const v=(e.target as HTMLSelectElement).value
 custom.value=v==='custom'
 if(custom.value)return
 if(v)manual.value=v.split('x').map(Number)
 preferences({qualityDisplay:v})
}
const scan=computed(()=>info.value.scan)
const issues=computed(()=>assets.value.flatMap(a=>files(a).filter(f=>f.error)))
const active=computed(()=>activeJobs.value.some(j=>j.action==='scan'||j.action==='open'))
const shortcuts=[[tr('全局搜索'),'Ctrl','K'],[tr('筛选当前素材库'),'Ctrl','F'],[tr('切换素材库'),'Alt','1 – 5'],[tr('切换当前素材'),'↑ ↓ ← →'],[tr('打开或关闭预览'),'Space'],[tr('多选或连续选择'),'Ctrl / Shift',tr('单击')],[tr('放大或缩小'),tr('滚轮')],[tr('撤销构图'),'Ctrl','Z'],[tr('逐像素调整'),'↑ ↓ ← →'],[tr('视频全屏'),'F'],[tr('静音切换'),'M'],[tr('重新扫描'),'F5']]
type StorageTotals={bytes:number,count:number}
type Usage=StorageTotals&{proxies:StorageTotals,thumbnails:StorageTotals,protectedCount:number,protectedBytes:number,unmanagedBytes:number,unmanagedCount:number,removedBytes:number,removedCount:number,limit:number,choices:number[],skipped:number}
const cache=ref<Usage>(),cacheBusy=ref(false),cacheError=ref('')
const ratio=computed(()=>cache.value?Math.min(100,100*cache.value.bytes/(1048576*cache.value.limit)):0)
async function manage(op='status',params:Record<string,unknown>={}){
 if(cacheBusy.value)return
 cacheBusy.value=true;cacheError.value=''
 try{
  const value=await run<Usage>('cache',{op,...params},{focus:op!=='status'})
  cache.value=value
  if(op!=='status')notify((op==='limit'?tr('容量已更新。'):'')+tr('已释放 ')+prettyBytes(value.removedBytes)+tr('，保留 ')+value.protectedCount+tr(' 份在用或近期预览。',value.protectedCount),'success')
 }catch(e){cacheError.value=(e as Error).message;fail(e)}
 finally{cacheBusy.value=false}
}
function clearPreviews(kind:string,label:string){
 confirmAction(tr('清理')+label+'？',tr('会核验并移除已登记、可重新生成的缓存。保留在用内容和最近 15 秒访问的文件。游戏、编辑副本、方案及备份不受影响。'),tr('清理缓存'),()=>manage('clear',{kind,confirmed:true}))
}
watch(()=>info.value.data,()=>{cache.value=undefined;void manage()},{immediate:true})
function clearRecent(){confirmAction(tr('清空最近打开？'),tr('只移除总览和搜索页的最近访问记录。收藏、备份和游戏内容都会保留。'),tr('清空'),()=>preferences({recent:[]}))}
</script>
<template>
 <section class="page grow"><div class="page-inner settings">
  <h1>{{tr("设置")}}</h1>
  <div class="block group spread language">
   <div class="row"><Languages class="accent"/><div class="stack gap4">
    <b>{{text('界面语言','Language')}}</b>
    <small class="muted">Windows · {{systemLanguage==='zh'?'中文':'English'}}</small>
   </div></div>
   <div class="segment" role="group" :aria-label="text('界面语言','Language')">
    <button v-for="key in (['auto','zh','en'] as Language[])" :key="key" :data-language="key" :class="{active:language===key}" :aria-pressed="language===key" :disabled="changingLanguage" @click="setLanguage(key)">
     {{key==='auto'?text('跟随系统','Use Windows'):key==='zh'?'中文':'English'}}
    </button>
   </div>
  </div>
  <article class="stack gap16">
   <h3 class="sectiontitle"><HardDrive/>{{tr("本地游戏")}}</h3>
   <div class="block stack">
    <div class="group row">
     <div class="grow stack gap6"><b>{{tr("安装目录")}}</b><code>{{info.game}}</code>
      <small class="muted">{{buildLabel(info.build)}}</small>
     </div>
     <button class="btn" @click="connect()" :disabled="!!activeJobs.length" :title="tr('切换到另一安装目录')"><FolderOpen/>{{tr("选择目录")}}</button>
    </div>
    <div class="group stack gap8" data-recommendation>
     <div class="spread">
      <div class="grow stack gap6"><b>{{text('加载图画质参考分辨率','Game resolution for loading screens')}}</b>
       <small class="muted">{{text('仅用于自动推荐，不会更改游戏设置。','Used by Auto quality only. Your game settings stay unchanged.')}}</small>
      </div>
      <select class="pick" data-quality-display :aria-label="text('参考分辨率','Reference resolution')" :value="custom?'custom':prefs.qualityDisplay" @change="chooseResolution">
       <option value="">{{text('自动识别','Detect automatically')}}</option>
       <option v-for="p in presets" :key="p" :value="p">{{p.replace('x',' × ')}}</option>
       <option value="custom">{{text('自定义','Custom')}}</option>
      </select>
     </div>
     <div class="row resolution" v-if="custom">
      <input class="text" v-model.number="manual[0]" type="number" min="640" max="16384" :aria-label="text('宽度','Width')"/> ×
      <input class="text" v-model.number="manual[1]" type="number" min="360" max="16384" :aria-label="text('高度','Height')"/>
      <button class="btn small" :disabled="!valid||prefs.qualityDisplay===manual.join('x')" @click="preferences({qualityDisplay:manual.join('x')})">{{text('使用此分辨率','Use resolution')}}</button>
      <small v-if="!valid" class="danger">{{text('请检查宽度、高度和比例。','Check dimensions and aspect ratio.')}}</small>
     </div>
     <small class="muted">{{prefs.qualityDisplay?text('手动指定','Manual')+' · '+prefs.qualityDisplay.replace('x',' × '):display?resolutionLabel(display):resolutionError}}</small>
    </div>
    <div class="group row">
     <div class="grow stack gap6"><b>{{tr("素材索引")}}</b>
      <small class="muted">{{tr("最近更新于")}} {{shortTime(scan.completed)}} · {{scan.seconds?.toFixed(2)}} {{tr("秒 · 复用")}} {{scan.reused||0}} {{tr("份",scan.reused||0)}}</small>
      <small class="muted">{{scan.parsed}} / {{scan.files}} {{tr("个文件解析成功 ·",scan.files)}} {{scan.errors}} {{tr("个异常",scan.errors)}}</small></div>
     <button class="btn" @click="rescan()" :disabled="active"><RefreshCw/>{{tr("重新扫描")}}</button>
     <button class="tool" @click="rescan(true)" :disabled="active" :title="tr('逐个重新解析并计算校验值')"><FileSearch/>{{tr("深度扫描")}}</button>
    </div>
    <div class="group stack" v-if="scan.mapping?.state==='fallback'||scan.mapping?.state==='refreshed'">
     <b>{{tr("赛事映射")}}</b><p class="small">{{scan.mapping.summary}}</p>
     <details v-if="scan.mapping.error"><summary class="small">{{tr("查看原因")}}</summary><code>{{scan.mapping.error}}</code></details>
    </div>
    <div v-if="scan.overrides?.warnings?.length" class="group stack"><b class="accent">{{tr("检测到额外资源目录")}}</b>
     <p class="small" v-for="message in scan.overrides.warnings">{{message}}</p>
     <details v-if="scan.overrides.files.length"><summary class="small">{{tr("查看同名文件")}}</summary><code v-for="path in scan.overrides.files" class="override">{{path}}</code></details>
    </div>
    <div v-if="issues.length" class="group stack"><div v-for="f in issues.slice(0,40)" :key="f.rel" class="wrap small"><code>{{f.rel}}</code><p class="danger">{{f.error}}</p></div></div>
    <div class="group row">
     <div class="grow stack gap6"><b>{{tr("工作区")}}</b><code>{{info.data}}</code>
      <small class="muted">{{tr("可用")}} {{prettyBytes(info.free)}}　{{tr("·　索引、预览、编辑副本、方案与记录")}}</small>
     </div>
     <button class="btn" @click="navigate('backup')"><ShieldCheck/>{{tr("备份管理")}}</button>
    </div>
   </div>
  </article>
  <article class="stack gap16" data-video-tools>
   <h3 class="sectiontitle"><Clapperboard/>{{tr("视频转换")}}</h3>
   <div class="block stack">
    <div class="group stack">
     <div class="spread">
      <div class="row"><b>RAD Video Tools</b><span v-if="db!.rad" class="badge positive">{{tr("已核对")}}</span><span v-else class="badge accent">{{tr("需要配置")}}</span></div>
      <div class="row"><button class="btn" :disabled="configuring" @click="radSetup(false)"><FolderOpen/>{{tr("选择已有工具")}}</button>
       <button v-if="!db!.rad" class="btn primary" :disabled="configuring" @click="radSetup(true)"><Download/>{{tr("下载并配置")}}</button>
      </div>
     </div>
     <code v-if="db!.rad">{{db!.rad}}</code>
     <p class="small">{{text('预览 Bink 2 和转换视频时在本机使用 RAD。可从官网获取，也可选择已安装的 radvideo64.exe 或已核验版本的官方 RADTools.exe 安装包。不会运行安装程序。','Bink 2 previews and video conversion use RAD locally. Download from the official site or choose an installed radvideo64.exe or a supported RADTools.exe package. Studio never runs the installer.')}}</p>
     <p class="small">{{text('仅限非商业使用，商业用途须另获许可。请勿转发 RAD 工具。','For noncommercial use only. Commercial use requires a separate license. Do not redistribute RAD Video Tools.')}}</p>
     <code class="muted">https://www.radgametools.com/bnkdown.htm</code>
    </div>
    <div class="group spread">
     <div class="stack gap4"><b>{{tr("优先显示的目录")}}</b><small class="muted">{{tr("同一编号存在两版时使用。目录名称与实际分辨率可能不同。")}}</small></div>
     <div class="segment"><button v-for="k in ['std','4k']" :key="k" :class="{active:prefs.defaultMovie===k}" @click="preferences({defaultMovie:k})">{{k==='std'?tr('普通'):'4K'}}</button></div>
    </div>
   </div>
  </article>
  <article class="stack gap16" data-cache>
   <h3 class="sectiontitle"><Archive/>{{tr("预览缓存")}}</h3>
   <div class="block stack" v-if="cache">
    <div class="group stack">
     <div class="row"><b>{{tr("本地空间")}}</b>
      <span class="muted small grow numeric">{{prettyBytes(cache.bytes)}} / {{prettyBytes(cache.limit*1048576,0)}}</span>
      <label class="muted small" for="cache-limit">{{tr("容量上限")}}</label>
      <select id="cache-limit" class="field" :value="cache.limit" :disabled="cacheBusy" @change="manage('limit',{mib:+($event.target as HTMLSelectElement).value})">
       <option v-for="v of cache.choices" :value="v">{{prettyBytes(v*1048576,0)}}</option>
      </select>
      <button class="tool" :title="tr('重新统计')" :disabled="cacheBusy" @click="manage()"><RefreshCw/></button>
     </div>
     <div class="meter"><i :style="{width:ratio+'%'}"></i></div>
     <p class="small">{{tr("超过上限会优先清理最久未使用的预览。保留正在使用与最近 15 秒访问的")}} {{cache.protectedCount}} {{tr("份文件，容量可能暂时超出上限。",cache.protectedCount)}}</p>
    </div>
    <div class="group row" v-for="(label,k) of {thumbnails:tr('缩略图'),proxies:tr('视频预览')}" :key="k">
     <b class="grow">{{label}}</b><small class="muted numeric">{{cache[k].count}} {{tr("份　·",cache[k].count)}}　{{prettyBytes(cache[k].bytes)}}</small>
     <button class="btn" :disabled="cacheBusy||!cache[k].count" :data-clear="k" @click="clearPreviews(k,label)">{{tr("清理")}}</button>
    </div>
    <div v-if="cache.unmanagedCount||cache.skipped" class="group stack">
     <p v-if="cache.unmanagedCount" class="small">{{tr("另有")}} {{cache.unmanagedCount}} {{tr("份未登记或有变化的文件（",cache.unmanagedCount)}}{{prettyBytes(cache.unmanagedBytes)}}{{tr("）。这些文件保留在原处，未计入上限。")}}</p>
     <p v-if="cache.skipped" class="small">{{tr("已跳过")}} {{cache.skipped}} {{tr("项受保护、被占用或无法核验的缓存。",cache.skipped)}}</p>
    </div>
   </div>
   <div class="group row" v-else><small class="muted grow">{{cacheError||tr('正在统计预览用量…')}}</small><button v-if="!cacheBusy" class="btn" @click="manage()">{{tr("重试")}}</button></div>
  </article>
  <article class="stack gap16">
   <h3 class="sectiontitle"><Palette/>{{tr("外观与交互")}}</h3>
   <div class="block stack">
    <div class="group spread"><b>{{tr("工作区配色")}}</b><div class="segment"><button v-for="(n,k) in {amber:tr('石墨橙'),cool:tr('深海琥珀')}" :key="k" :class="{active:prefs.theme===k}" @click="preferences({theme:k})">{{n}}</button></div></div>
    <div class="group spread"><b>{{tr("贴图背景")}}</b><div class="segment"><button v-for="(n,k) in {pattern:tr('透明格纹'),dark:tr('深色'),light:tr('浅色')}" :key="k" :class="{active:prefs.checker===k}" @click="preferences({checker:k})">{{n}}</button></div></div>
    <label class="group check spread"><span>{{tr("界面过渡动效")}}</span><input type="checkbox" :checked="prefs.motion" @change="preferences({motion:!prefs.motion})"/></label>
    <label class="group check spread"><span>{{tr("收起导航文字")}}</span><input type="checkbox" :checked="prefs.compact" @change="preferences({compact:!prefs.compact})"/></label>
    <div class="group spread"><b>{{tr("最近打开")}}</b><button class="btn small" :disabled="!prefs.recent.length" @click="clearRecent">{{tr("清空记录")}}</button></div>
   </div>
  </article>
  <article class="stack gap16">
   <h3 class="sectiontitle"><Keyboard/>{{tr("快捷键")}}</h3>
   <div class="shortcuts">
    <div v-for="s in shortcuts" :key="s[0]" class="row gap6"><span class="grow">{{s[0]}}</span><kbd v-for="k of s.slice(1)" :key="k">{{k}}</kbd></div>
   </div>
  </article>
  <article class="about stack">
   <div class="row"><Mark/><b class="race">HPR Studio</b><span class="race muted">1.3.1　/　Windows x64　·　{{Math.round(systemDpi/96*100)}}%</span></div>
   <p class="small">{{tr("独立的本地素材管理工具，与 Electronic Arts 或游戏开发商无隶属关系。请仅使用你有权使用的素材。")}}</p>
   <p class="small">{{tr("使用 Microsoft Edge WebView2、PyAV 与 FFmpeg 9.1 动态库。FFmpeg 按 GNU LGPL 2.1 或更高版本提供，许可、对应源码及替换方法位于程序目录下的 licenses/media-runtime。第三方声明见 licenses 文件夹。")}}</p>
  </article>
 </div></section>
</template>
<style scoped>
.resolution{flex-wrap:wrap}
.resolution input{width:92px}
.group .pick,.group option{color:var(--ink);background:var(--plate)}
.override{display:block;word-break:break-word;padding:3px 0}
.meter{height:5px;border-radius:6px;background:var(--raised,#353841);overflow:hidden}.meter i{display:block;height:100%;background:var(--brand);min-width:0}
#cache-limit{width:104px}
.settings .language{gap:14px;flex-wrap:wrap}.language .row{gap:14px}.language .segment button{padding-inline:14px}
.settings{max-width:1020px;gap:27px}
.block{background:var(--panel);border:var(--line);border-radius:8px;gap:0;overflow:hidden}
.group{padding:15px 20px;border-bottom:var(--line)}
.group:last-child{border:0}
.group b{font-weight:535}
.group code{font-size:.88rem;color:var(--muted)}
.group label{color:var(--ink)}
.shortcuts{display:grid;grid-template-columns:1fr 1fr;column-gap:40px;font-size:.94rem;color:var(--body)}
.shortcuts>div{border-bottom:var(--line);padding:10px 2px}
.about{padding-top:14px}.about .hpr-mark{width:30px;color:var(--brand)}
@media(max-width:950px){.group{padding:14px}.shortcuts{column-gap:24px}}
</style>
