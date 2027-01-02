<script setup lang="ts">
import {tr,text} from '../locale'
import {ref,computed,watch} from 'vue'
import {Download,CheckCircle2,FolderOpen,HardDrive,LoaderCircle} from 'lucide-vue-next'
import {db,index,exportItems,run,reveal,cancelJob,session} from '../studio'
import {title,onlyIcon,originName,versionName,prettyBytes,files,spec,secondaryRef} from '../model'
import Modal from './Modal.vue'

const requested=exportItems.value!
const both=ref(false),format=ref('kit'),size=ref(0),busy=ref(false),id=ref(''),error=ref('')
const availablePairs=requested.every(x=>x.from==='current')&&requested.some(x=>x.key.startsWith('v')&&files(index.value.get(x.key)!).length>1)
const targets=computed(()=>{
 const entries=requested.slice()
 if(both.value&&availablePairs){
  const seen=new Set(requested.map(x=>x.key+'.'+x.variant))
  for(const v of requested.filter(x=>x.key.startsWith('v'))){
   for(const f of files(index.value.get(v.key)!)){
    const key=f.key+'.'+f.variant
    if(!seen.has(key)){seen.add(key);entries.push({...spec(f),sha:f.sha256})}
   }
  }
 }
 return entries
})
const result=ref<{manifest:string,folder:string,count:number,files:number,bytes:number,notes:string[]}>()
const job=computed(()=>session.value.jobs.find(j=>j.id===id.value))
const views=computed(()=>targets.value.map(s=>{
 const a=index.value.get(s.key)!,f=a.files[s.variant]!
 const t=s.from==='history'&&db.value?.details.history.find(t=>t.id===s.id)
 return {s,a,f,icon:!!(t&&onlyIcon(t,f)),name:title(a)}
}))
const hud=computed(()=>views.value.some(x=>x.a.kind==='dashboard'||x.a.kind==='plate'))
const formats=computed(()=>{
 const v=views.value,icons=v.some(x=>x.icon),img=v.every(x=>x.a.kind!=='video')
 const variants=[['kit',tr('完整素材包'),tr('包含可用的资源文件、图像、分离通道及校验清单')]]
 if(!icons&&!hud.value)variants.push(['source',tr('游戏资源文件'),tr('直接导出 BIN、BNDL 或 BIK，保留完整结构')])
 if(!icons&&img)variants.push(['png',tr('合成 PNG'),tr('贴图合并颜色与遮罩，加载图按 16∶9 输出')])
 if(v.every(x=>x.a.kind==='loading'))variants.push(['raw.png',text('纹理 PNG','Texture PNG'),text('保留真实纹理尺寸，不做画面比例校正','Keep the native texture size without aspect correction')],['dds','DDS',tr('保留纹理数据及原有尺寸')])
 if(v.every(x=>x.a.kind==='decal')){
  const roles=icons?[['CAT',tr('选择页图标')]]:[['D',tr('颜色纹理')],['M',tr('控制图')],['I',tr('包内缩略图')],['CAT',tr('选择页图标')]]
  for(const [k,title] of roles)variants.push([k+'.png',title+' · PNG',tr('解码此通道的像素')],[k+'.dds',title+' · DDS',tr('保留压缩数据和所有纹理层')])
 }
 return variants
})
const description=computed(()=>formats.value.find(x=>x[0]===format.value)?.[2])
watch(format,()=>size.value=0)
async function save(){
 busy.value=true;error.value=''
 try{
  result.value=await run('export',{items:targets.value,format:format.value,size:size.value},{onId:v=>id.value=v})
 }catch(e){error.value=(e as Error).message}
 finally{busy.value=false}
}
function close(){if(!busy.value)exportItems.value=undefined}
</script>
<template>
 <Modal :title="result?tr('已导出素材'):tr('导出素材')" :width="530" :locked="busy" @close="close">
  <template #icon><CheckCircle2 v-if="result"/><Download v-else/></template>
  <div v-if="result" class="stack gap16" data-exported>
   <div class="row gap12"><b>{{result.count}} {{tr("份素材",result.count)}}</b><span class="sep"/><span>{{result.files}} {{tr("个文件",result.files)}}</span><span class="sep"/><span>{{prettyBytes(result.bytes)}}</span></div>
   <code class="wrap">{{result.folder}}</code>
   <p class="small">{{tr("校验清单 manifest.json 包含来源、尺寸和每个输出文件的 SHA-256。")}}</p>
   <p class="small" v-for="n in result.notes" :key="n">{{n}}</p>
  </div>
  <div v-else class="stack gap16">
   <div class="stack gap6">
    <div class="spread"><b>{{tr("已选")}} {{targets.length}} {{tr("份",targets.length)}}</b><small class="muted">{{tr("仅写入本地工作区")}}</small></div>
    <div class="versions scroll">
     <div v-for="{s,a,name,icon} of views.slice(0,30)" class="row gap12 small">
      <code v-if="secondaryRef(a)">{{a.ref}}</code><span class="grow ellipsis">{{name}}{{icon?tr(' · 图标'):''}}</span>
      <span v-if="a.kind==='video'" class="muted">{{versionName[s.variant]}}</span>
      <small class="muted">{{originName[s.from]}}</small>
     </div>
     <small v-if="targets.length>30" class="muted">{{tr("以及其他")}} {{targets.length-30}} {{tr("份",targets.length-30)}}</small>
    </div>
    <p v-if="hud" class="small">{{tr('仪表盘只导出合成预览 PNG。如需单个组件，请在设计器中导出。')}}</p>
    <label class="check" v-if="availablePairs"><input type="checkbox" v-model="both" :disabled="busy"/>{{tr("同时导出所选视频的普通和 4K 版本")}}</label>
   </div>
   <div class="stack gap8">
    <div class="row">
     <label class="grow"><span>{{tr("输出格式")}}</span>
      <select data-export-kind class="field" v-model="format" :disabled="busy">
       <option v-for="entry in formats" :key="entry[0]" :value="entry[0]">{{entry[1]}}</option>
      </select>
     </label>
     <label v-if="format==='png'"><span>{{tr("长边")}}</span>
      <select data-longest class="field" v-model="size" :disabled="busy">
       <option :value="0">{{tr("原有尺寸")}}</option>
       <option v-for="v of [128,256,512,1024,2048,4096]" :value="v">{{v}} px</option>
      </select>
     </label>
    </div>
    <p class="small">{{description}}{{tr("。保留游戏和编辑副本。")}}</p>
   </div>
   <div class="hint"><HardDrive/><span>{{tr("保存到工作区的 exports 新目录，可用")}} {{prettyBytes(db!.details.free)}}。</span></div>
   <div v-if="busy" class="stack gap6">
    <progress max="1" :value="job?.progress||0"></progress>
    <small>{{job?.detail||tr('正在准备导出')}}</small>
   </div>
   <div v-if="error" class="callout error wrap">{{error}}</div>
  </div>
  <template #actions>
   <template v-if="result">
    <button class="btn" @click="reveal(result.manifest)" data-reveal-export><FolderOpen/>{{tr("在文件夹中查看")}}</button>
    <button class="btn primary" @click="close" data-export-close>{{tr("完成")}}</button>
   </template>
   <template v-else>
    <button class="btn" @click="busy?cancelJob(id):close()" :disabled="busy&&!job?.canCancel">{{tr("取消")}}</button>
    <button class="btn primary" data-save-export @click="save" :disabled="busy"><LoaderCircle class="spin" v-if="busy"/><Download v-else/>{{busy?tr('正在导出'):tr('开始导出')}}</button>
   </template>
  </template>
 </Modal>
</template>
<style scoped>
.versions{max-height:142px;background:#0002;border:var(--line);border-radius:7px;padding:5px 14px}
.versions .row{padding:6px 0}.versions code{font-size:.83rem;color:var(--muted)}
.wrap{word-break:break-word}.field{width:100%;min-width:124px}
progress{width:100%;height:6px;accent-color:var(--brand)}
</style>
