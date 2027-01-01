<script setup lang="ts">
import {tr,english} from '../locale'
import {computed,ref} from 'vue'
import {ArrowUpRight,ArrowRight,Sticker,Image,Film,ScanSearch,Route,Layers3,ChevronRight,Inbox} from 'lucide-vue-next'
import {assets,index,db,recentFiles,img,drafts,navigate,openAsset,videoSettings} from '../studio'
import {type Asset,type Kind,type Page,versionName,kindName,title,fileOf,secondaryRef,details} from '../model'
import Shot from './Shot.vue'
const hidden=ref<string[]>([])
function missing(id:string){if(!hidden.value.includes(id))hidden.value=[...hidden.value,id]}
const group=(k:Kind)=>assets.value.filter(a=>a.kind===k)
const featured=(k:Kind,ids:string[])=>ids.map(id=>index.value.get(id)).find(a=>a&&!fileOf(a).error)||group(k).find(a=>!fileOf(a).error)
const needsRad=computed(()=>!db.value?.rad&&group('video').some(a=>fileOf(a).info.codec==='KB2j'))
const heroMovie=computed(()=>needsRad.value?group('video').find(a=>fileOf(a).info.codec==='BIKi'&&!fileOf(a).error):featured('video',['v1254884','v1254887']))
const sections=computed(()=>[
 {kind:'loading' as const,label:english.value?'RACE ART':'LOADING SCREENS',icon:Image,photo:featured('loading',['l1259209','l1259213'])},
 {kind:'decal' as const,label:'WRAP EDITOR',icon:Sticker,photo:featured('decal',['d1273701'])},
 {kind:'video' as const,label:'CINEMATICS',icon:Film,photo:heroMovie.value}
].map(s=>({...s,n:group(s.kind).length})).filter(s=>s.n))
const decals=computed(()=>['d1273761','d1273749','d1273729','d1273759','d1286748','d1273731','d1286355','d1273721','d1273717'].map(id=>index.value.get(id)).filter(Boolean) as Asset[])
const routes=computed(()=>['v1254891','v1254889','l1259204','d1286748','v1254115','v1254910'].flatMap(k=>{
 const asset=index.value.get(k)
 if(!asset)return []
 if(asset.kind==='decal')return [{asset,name:tr('数字 5'),detail:'WRAP EDITOR'}]
 return [{asset,name:title(asset),detail:details(secondaryRef(asset),asset.category)}]
}))
const recent=computed(()=>recentFiles.value.slice(0,6))
const actions=[
 {name:tr('按赛事查找'),sub:tr('查看赛道与共用加载图'),icon:Route,page:'map' as Page},
 {name:tr('匹配游戏截图'),sub:tr('从加载画面查找原图'),icon:ScanSearch,page:'research' as Page},
 {name:tr('管理方案'),sub:tr('一起切换多份素材'),icon:Layers3,page:'schemes' as Page}
]
const count=computed(()=>assets.value.filter(a=>a.kind!=='extra').length)
</script>
<template>
 <section class="page home">
  <div class="page-inner">
   <div class="head">
    <div class="titleline"><h1>{{tr("素材总览")}}</h1><span>{{count.toLocaleString()}} {{tr("项",count)}}</span></div>
    <button v-if="needsRad" class="link" data-rad-link @click="videoSettings" :title="tr('预览 Bink 2 需要 RAD Video Tools')"><Film/>{{tr("配置视频预览")}}<ChevronRight/></button>
    <div v-else class="game-label race">Need for Speed <i></i> Hot Pursuit Remastered</div>
   </div>
   <button v-if="drafts.length" class="continue spread" @click="navigate('pending')">
    <span class="row"><Inbox class="accent"/>{{drafts.length}} {{tr("份素材待应用",drafts.length)}}</span><span class="row small">{{tr("检查变更")}}<ArrowRight/></span>
   </button>
   <div v-if="sections.length" class="panels">
    <button v-for="s of sections" :key="s.kind" :class="['feature',s.kind]" :data-enter="s.kind" @click="navigate(s.kind)">
     <div v-if="s.kind==='decal'&&decals.length>2" class="collage">
      <div v-for="a of decals" :key="a.key"><img v-if="!hidden.includes(a.key)" :src="img(fileOf(a),320)" @error="missing(a.key)" alt=""/></div>
     </div>
     <img v-else-if="s.photo&&!hidden.includes(s.photo.key)" :key="s.photo.key" :src="img(fileOf(s.photo),s.kind==='loading'?1280:720)" class="backdrop" alt="" @error="missing(s.photo.key)"/>
     <div v-else class="absent"><component :is="s.icon"/></div>
     <div class="feature-tag row"><component :is="s.icon"/>{{s.label}}</div>
     <div class="feature-title"><h2>{{kindName[s.kind]}}</h2><span class="race">{{s.n}}</span><span class="grow"/><ArrowUpRight/></div>
    </button>
   </div>
   <section v-if="recent.length" class="stack gap12">
    <h3>{{tr("最近打开")}}</h3>
    <div class="strip">
     <button v-for="{a,file:f} of recent" :key="f.rel" :data-recent="a.key+'.'+f.variant" :title="f.rel" class="recent" @click="openAsset(a.key,f.variant)">
      <Shot :f="f" :width="360"/><span class="row gap6"><b class="ellipsis grow">{{title(a,f.variant)}}</b><small class="muted" v-if="a.kind==='video'">{{versionName[f.variant]}}</small></span>
     </button>
    </div>
   </section>
   <section v-if="routes.length" class="stack gap12">
    <div class="spread"><h3>{{tr("常用场景")}}</h3><button class="link" @click="navigate('favorites')">{{tr("查看收藏")}}<ChevronRight/></button></div>
    <div class="routes">
     <button v-for="{asset,name,detail} of routes" :key="asset.key" class="jump" :data-key="asset.key" @click="openAsset(asset.key)">
      <Shot :f="fileOf(asset)" :width="240" eager/>
      <div class="stack gap4 grow"><b class="ellipsis">{{name}}</b><small class="ellipsis race">{{detail}}</small></div>
      <ChevronRight/>
     </button>
    </div>
   </section>
   <section class="stack gap12">
    <h3>{{tr("常用工具")}}</h3>
    <div class="actions">
     <button v-for="a of actions" :key="a.name" @click="navigate(a.page)">
      <i><component :is="a.icon"/></i>
      <div class="stack gap4 grow"><b>{{a.name}}</b><small class="ellipsis">{{a.sub}}</small></div>
      <ArrowUpRight/>
     </button>
    </div>
   </section>
   <div v-if="!count" class="empty"><h3>{{tr("未发现可用的素材")}}</h3><p>{{tr("请检查游戏路径和扫描结果。")}}</p><button class="btn" @click="navigate('settings')">{{tr("检查设置")}}</button></div>
  </div>
 </section>
</template>
<style scoped>
.home{padding:clamp(20px,3.6vh,54px) clamp(19px,3vw,70px) 42px;container-type:inline-size}
.home .page-inner{max-width:1540px;gap:clamp(22px,3.2vh,42px)}
.game-label{color:var(--quiet);display:flex;align-items:center;gap:9px;letter-spacing:.02em;font-size:.95rem}
.game-label i{width:2px;height:11px;transform:skew(-20deg);background:var(--brand)}
.panels{display:grid;grid-template-columns:1.37fr 1fr 1fr;gap:clamp(11px,1vw,18px)}
.feature{isolation:isolate;position:relative;display:flex;flex-direction:column;align-items:stretch;justify-content:space-between;min-width:0;height:clamp(183px,20.4cqi,329px);border-radius:9px;background:#23272b;overflow:hidden;text-align:left;color:white;padding:clamp(14px,1.5vw,28px)}
.feature.decal{background:#43474c}
.absent{position:absolute;inset:0;display:grid;place-items:center;color:#ffffff29;background:repeating-linear-gradient(-65deg,#ffffff03 0 20px,transparent 20px 22px);z-index:-2}
.absent svg.lucide{width:64px;height:64px;stroke-width:1.35}
.feature .backdrop,.feature:before,.feature:after{content:"";position:absolute;inset:0;width:100%;height:100%;z-index:-2;object-fit:cover;transition:transform .55s var(--easing)}
.feature:hover .backdrop{transform:scale(1.044)}
.feature:before{background:linear-gradient(180deg,#08090c55,transparent 32%,transparent 46%,#08090cd4 100%);z-index:-1}
.feature.decal:before{background:linear-gradient(175deg,#1415188a,transparent 30%,transparent 51%,#101114ee 97%)}
.feature:after{box-shadow:inset 0 0 0 1px #ffffff21;border-radius:inherit;z-index:1}
.feature:hover:after{box-shadow:inset 0 0 0 1.5px #ffffff55}
.feature-tag{font:530 .8rem var(--race);letter-spacing:.12em;text-shadow:0 1px 5px #0008;gap:8px}
.feature-title{display:flex;align-items:center;gap:10px}.feature-title h2{font-size:clamp(18px,1.94cqi,30px);letter-spacing:.005em}
.feature-title span{color:#fffd;margin-top:4px;font-size:1.04rem}
.feature-title svg.lucide{width:22px;height:22px;transition:transform var(--time)}
.feature:hover .feature-title svg{transform:translate(2px,-2px)}
.collage{position:absolute;top:-38%;left:-1%;width:105%;height:160%;display:grid;grid-template-columns:repeat(3,1fr);grid-template-rows:repeat(3,1fr);transform:rotate(-11deg);gap:7px;z-index:-2;transition:transform .45s var(--easing);opacity:.91}
.collage>div{padding:13%;background:#292d31;border-radius:8px;overflow:hidden;min-height:0}
.collage>div:nth-child(5){background:#f0903d}.collage>div:nth-child(5) img{object-fit:contain}
.collage>div:not(:nth-child(5)) img{filter:grayscale(1) brightness(1.22);opacity:.9}
.collage img{width:100%;height:100%;object-fit:contain}
.feature:hover .collage{transform:rotate(-9deg) scale(1.05)}
.actions,.routes,.strip{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px 20px}
.routes{border-top:var(--line);gap:0 24px}
.jump,.actions button{justify-content:flex-start;text-align:left;min-width:0;gap:15px}
.jump{padding:13px 9px 13px 0;border-bottom:var(--line)}
.jump .shot{aspect-ratio:16/9;width:clamp(82px,8.4cqi,131px);border-radius:5px}
.jump small,.actions small{color:var(--muted)}
.jump b,.actions b{color:var(--ink);font-weight:510;font-size:1.01rem}
.jump small{font-size:.8rem;letter-spacing:.04em}
.jump>svg,.actions button>svg{width:15px;color:var(--quiet)}
.jump:hover b,.jump:hover>svg,.actions button:hover>svg{color:var(--accent)}
.actions button{text-align:left;padding:15px 16px;background:var(--panel);border:var(--line);border-radius:7px;gap:13px}
.actions button:hover{background:var(--plate);border-color:var(--rim)}
.actions i{display:grid;place-items:center;width:29px}
.actions i svg{height:22px;width:22px;stroke-width:1.55}
.strip{grid-template-columns:repeat(6,minmax(0,1fr));gap:14px}
.recent{min-width:0;align-items:stretch;text-align:left;flex-direction:column;font-size:.95rem}
.recent .shot{aspect-ratio:16/9}
.recent b{font-weight:500}
.recent small{white-space:nowrap}
.recent:hover b{color:var(--accent)}
.continue{padding:11px 16px;color:var(--body);background:var(--glow);border-radius:6px}
@media(min-height:1110px) and (min-width:1860px){
 .home .page-inner{max-width:min(1960px,148vh);gap:clamp(30px,3.35vh,55px)}
 .feature{height:clamp(326px,min(20cqi,29vh),452px);padding:clamp(25px,1.5vw,36px)}
 .feature-title h2{font-size:clamp(30px,1.65cqi,38px)}.feature-tag{font-size:.9rem}
 .home h1{font-size:2rem}.home h3{font-size:1.18rem}
 .jump .shot{width:clamp(131px,8.4cqi,180px)}
 .jump{padding-block:clamp(13px,1.3vh,20px)}
 .jump,.actions button{gap:22px}
 .jump b,.actions b{font-size:1.12rem}.jump small{font-size:.9rem}
 .actions button{padding:21px 23px}
}
@container(max-width:870px){
 .jump{gap:10px;padding:10px 0}.jump .shot{width:70px}.jump>svg{display:none}
 .actions,.routes{column-gap:12px}.actions button{padding:11px;gap:8px}
 .feature{padding:13px;height:164px}.feature-tag{font-size:10px}
 .home .page-inner{gap:20px}
}
@media(max-height:615px){.home{padding-top:16px}.feature{height:140px}.home .page-inner{gap:16px}.jump{padding-block:8px}}
</style>
