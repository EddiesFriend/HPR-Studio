<script setup lang="ts">
import {computed} from 'vue'
import {ArrowDownToLine,Eye,EyeOff,FlipHorizontal2,FlipVertical2,ImagePlus,RotateCcw,Scan,Trash2,Undo2} from 'lucide-vue-next'
import {text as t} from '../locale'
import {fitImage,hex,hexInput,removeImage,rgb,type ComponentInfo,type Layer} from '../dashboard'
import {backdrop,backdrops,type Backdrop} from '../dashboardArt'
import {isWeaponArt} from '../hudScene'
import {alphaParts,dynamic} from '../dashboardPaint'
import Dial from './Dial.vue'
import Choice from './Choice.vue'

const p=defineProps<{customIcon?:boolean,supportsTint:boolean,currentTint?:string,id:string,layer:Layer,info:ComponentInfo,src:string,art?:string,digits?:Layer,canRestore:boolean,restoreHint?:string}>()
const emit=defineEmits<{iconList:[],builtIn:[],import:[],reset:[],restore:[],export:[],unify:[tint:string],backdrop:[id:Backdrop]}>()
const cell=computed(()=>isWeaponArt(p.id))
const bg=computed(()=>p.id==='face')
const alpha=computed(()=>alphaParts.includes(p.id))
const binary=computed(()=>p.id==='redline')
const active=computed(()=>!!p.layer.source&&!p.layer.off)
const designs=computed(()=>backdrops.map(b=>({...b,url:backdrop(b.id,180).toDataURL()})))
const tint=computed(()=>p.layer.tint||'#FFFFFF')
const channels=computed(()=>rgb(tint.value))
const fonts=computed(()=>[
 {value:'original',label:t('当前数字','Current lettering')},
 {value:'technical',label:t('工程体','Technical')},
 {value:'sport',label:t('运动斜体','Sport italic')},
 {value:'mono',label:t('等宽体','Monospaced')}
])
const needles=computed(()=>[
 {value:'original',label:t('当前指针','Current needle')},
 {value:'blade',label:t('矢形','Arrowhead')},
 {value:'split',label:t('双线','Split tip')},
 {value:'long',label:t('长指针','Long needle')}
])
function colour(value:string){
 p.layer.tint=value
 if(!p.supportsTint)return
 if(value){p.layer.hud={tint:'off'};p.layer.restore=false}
 else delete p.layer.hud
}
function setHex(e:Event){
 const el=e.target as HTMLInputElement
 const value=hexInput(el.value);if(value)colour(value)
 el.value=tint.value
}
function channel(i:number,e:Event){
 const el=e.target as HTMLInputElement
 const c=[...channels.value]
 if(Number.isFinite(el.valueAsNumber)){c[i]=el.valueAsNumber;colour(hex(c))}
 el.value=String(channels.value[i])
}
function resetTransform(){
 const l=p.layer
 fitImage(l,bg.value?'cover':'contain')
 Object.assign(l,{angle:0,flipX:false,flipY:false,imageOpacity:100})
}
</script>
<template>
 <div class="db-properties scroll grow">
  <button v-if="cell" class="tool icon-list" data-weapon-back @click="emit('iconList')">‹ {{t('装备标识','Equipment labels')}}</button>
  <div class="head spread">
   <b class="ellipsis">{{t(info.zh,info.en)}}</b>
   <div class="row gap4">
    <button v-if="!cell" class="icon small" @click="layer.hidden=!layer.hidden" :title="layer.hidden?t('显示','Show'):t('隐藏','Hide')" :aria-pressed="!layer.hidden"><EyeOff v-if="layer.hidden&&!cell"/><Eye v-else/></button>
    <button class="icon small" :title="t('导出此组件为 PNG','Export this component as PNG')" @click="emit('export')" data-db-export><ArrowDownToLine/></button>
    <button class="icon small" :title="t('重置此组件','Reset component')" data-db-reset-layer @click="emit('reset')"><RotateCcw/></button>
   </div>
  </div>
  <section class="stack">
   <div class="row gap8">
    <img class="thumb" :src="art||src" :title="art?t('导入图片','Imported image'):t('游戏当前','Current in-game image')" :alt="t(info.zh,info.en)"/>
    <button class="btn grow" @click="emit('import')" data-db-import><ImagePlus/>{{art?t('更换','Replace'):bg?t('添加背景','Add background'):t('替换图片','Replace image')}}</button>
    <template v-if="art">
     <button class="icon small" :class="{on:layer.off}" @click="layer.off=!layer.off" data-db-art-toggle :title="layer.off?t('启用图片','Enable image'):t('停用图片','Disable image')"><EyeOff v-if="layer.off"/><Eye v-else/></button>
     <button class="icon small" @click="removeImage(layer)" data-db-art-remove :title="t('移除图片','Remove image')"><Trash2/></button>
    </template>
   </div>
   <template v-if="cell">
    <div class="hint">{{t('建议用透明 PNG。等比适配到 90 × 60，保留原图配色。完全透明时显示内置图标。','Try a transparent PNG. Fits 90 × 60 and keeps original colours. Empty cells use the built-in icon.')}}</div>
    <button class="btn small" v-if="customIcon||art" data-weapon-default @click="emit('builtIn')">{{t('改回这枚内置图标','Use built-in icon')}}</button>
   </template>
   <div class="hint" v-if="bg&&!art">{{t('导入或拖入 PNG、JPG、WebP 或 DDS。图片自动裁剪到底板，保留刻度与指针。','Drop a PNG, JPG, WebP or DDS here. The plate clips the picture, preserving marks and needle.')}}</div>
   <details v-if="bg" :open="!art">
    <summary>{{t('原创背景','Studio artwork')}}</summary>
    <div class="db-art">
     <button v-for="a in designs" :key="a.id" :title="t(a.zh,a.en)" @click="emit('backdrop',a.id)" :data-db-backdrop="a.id">
      <img :src="a.url" alt=""/>{{t(a.zh,a.en)}}
     </button>
    </div>
   </details>
   <div v-if="alpha" class="hint">{{binary?t('游戏按车辆红线绘制此区域。图片只保留可见或透明两种状态。','The car determines the redline. Pixels here are either visible or transparent.'):t('仅透明度和轮廓有效，游戏会动态填色。','Only shape and transparency are used. The game supplies colour.')}}</div>
   <template v-else-if="supportsTint">
    <label class="check"><input type="checkbox" :checked="currentTint==='off'" @change="layer.hud={tint:currentTint==='off'?'stock':'off'};layer.restore=false" data-db-neutral/>
     {{t('使用素材原色','Use artwork colours')}}
    </label>
    <div class="hint">{{currentTint==='off'?t('已关闭此组件的常态染色。警示和闪烁仍由游戏控制。','Normal tint is off for this part. Alerts and flashes still follow the game.'):t('当前叠加游戏配色。选色后会自动切换为素材原色。','Game tint is on. Picking a colour turns it off for this part.')}}</div>
   </template>
   <div v-else-if="dynamic.includes(id)" class="hint">{{t('游戏还会叠加状态颜色，预览为近似效果。','An in-game tint also applies. This preview is approximate.')}}</div>
   <div v-if="!cell&&id.startsWith('hud')" class="hint">{{id==='hudChase'||id==='hudMirror'?t('左右共用右半边框，仅修改外沿，镜面仍为实时画面。','Both sides use the right trim. Only the rim changes. The rear view stays live.'):id==='hudWeapon'?t('四个槽位共用底图。边线、名称与数量单独保留。','All four slots share this artwork. Trim, labels and counters remain separate.'):id==='hudCopArrow'?t('标记会叠加红蓝警灯。建议用白色或红蓝分量较高的浅色。','Red and blue lights tint this marker. Use white or a pale colour rich in red and blue.'):id==='hudRoute'?t('道路反复采样此条纹。导航范围和路线不变。','The road repeats this stripe. Navigation and map coverage stay unchanged.'):t('画面使用本地素材模拟。高亮和遮罩会随游戏状态而变化。','Preview uses local artwork. In-game highlights and masks depend on live state.')}}</div>
   <div class="hint" v-if="id==='panels'">{{t('速度、里程和挡位文字由游戏实时绘制。','The game draws speed, mileage and gear text.')}}</div>
   <div class="hint" v-if="layer.hidden">{{t('此组件已隐藏。','This component is hidden.')}} <button class="accent" @click="layer.hidden=false">{{t('显示','Show')}}</button></div>
   <template v-if="active">
    <label v-if="bg" class="check blend"><input v-model="layer.shade" type="checkbox" data-db-shade/>{{t('加深读数背景','Darken readout areas')}}</label>
    <label v-if="bg&&digits" class="check blend" :title="t('同时修改转速数字的小块底色，保留数字本身','Also edit the RPM digit backplates without replacing their lettering')">
      <input v-model="digits.blend" type="checkbox" data-db-blend/>{{t('融合转速数字底色','Blend RPM digit backing')}}
    </label>
    <div class="spread">
     <div class="segment">
      <button :class="{active:layer.fit==='contain'}" @click="fitImage(layer,'contain')">{{t('适应','Fit')}}</button>
      <button :class="{active:layer.fit==='cover'}" @click="fitImage(layer,'cover')">{{t('填满','Fill')}}</button>
      <button :class="{active:layer.fit==='stretch'}" @click="fitImage(layer,'stretch')">{{t('拉伸','Stretch')}}</button>
     </div>
     <button class="icon small" @click="resetTransform" :title="t('重置图片变换','Reset transform')"><RotateCcw/></button>
    </div>
    <Dial v-model="layer.zoom" :label="t('图片缩放','Image scale')" :min="10" :max="500" :default="100" unit="%"/>
    <Dial v-model="layer.angle" :label="t('旋转','Rotation')" :min="-180" :max="180" :default="0" unit="°"/>
    <div class="spread">
     <button class="btn small" @click="layer.x=layer.y=0"><Scan/>{{t('居中','Centre')}}</button>
     <div class="row gap4">
      <button class="icon" :class="{on:layer.flipX}" @click="layer.flipX=!layer.flipX" :title="t('水平翻转','Flip horizontally')"><FlipHorizontal2/></button>
      <button class="icon" :class="{on:layer.flipY}" @click="layer.flipY=!layer.flipY" :title="t('垂直翻转','Flip vertically')"><FlipVertical2/></button>
     </div>
    </div>
    <details>
     <summary>{{t('精确定位','Precise position')}}</summary>
     <div class="stack">
      <Dial v-model="layer.x" :label="t('水平','Horizontal')" :min="-250" :max="250" :step=".1" :default="0" unit="%"/>
      <Dial v-model="layer.y" :label="t('垂直','Vertical')" :min="-250" :max="250" :step=".1" :default="0" unit="%"/>
     </div>
    </details>
    <div v-if="bg" class="hint">{{t('不透明背景会盖住红线提示。降低图片不透明度可改善可见性。','An opaque image hides the redline. Reduce image opacity to reveal it.')}}</div>
    <Dial v-if="bg||id.startsWith('hud')" v-model="layer.imageOpacity" :label="t('图片不透明度','Image opacity')" :min="0" :max="100" :default="100" unit="%"/>
   </template>
  </section>
  <section v-if="!alpha&&(!cell||active)" class="stack">
   <Choice v-if="id==='needle'&&!active" v-model="layer.profile" :options="needles" :label="t('转速指针样式','Needle style')" data-db-needle/>
   <Choice v-if="id==='numbers'&&!active" v-model="layer.typeface" data-db-font :options="fonts" :label="t('转速数字样式','RPM lettering')"/>
   <div class="spread">
    <span>{{bg?t('底板颜色','Base colour'):t('组件颜色','Colour')}}</span>
    <button class="tool small" :class="{on:!layer.tint}" @click="colour('')">{{t('原色','Original')}}</button>
   </div>
   <div class="row gap8">
    <label class="swatch" :class="{unset:!layer.tint}" :style="{background:tint}" :title="t('选择颜色','Pick a colour')">
     <input type="color" :value="tint" @input="colour(($event.target as HTMLInputElement).value.toUpperCase())" aria-label="RGB" data-db-color/>
    </label>
    <input class="text hex" aria-label="HEX" :value="tint" @change="setHex" @keydown.enter="($event.target as HTMLInputElement).blur()" maxlength="7" data-db-hex/>
    <div class="row quick">
     <button v-for="c in ['#FFFFFF','#32E9D1','#FFA458','#ED311C']" :key="c" :title="c" :aria-label="c" :class="{picked:c===layer.tint}" :style="{background:c}" @click="colour(c)"/>
    </div>
   </div>
   <button v-if="layer.tint&&!cell&&!dynamic.includes(id)" class="btn small" :title="t('同步到内外圈、刻度、转速数字及读数框','Copy to rims, ticks, RPM digits and frames')" @click="emit('unify',layer.tint)" data-db-unify>{{t('统一表盘线条与字色','Match dial lines & digits')}}</button>
  </section>
  <section v-if="!binary&&(!cell||active)" class="stack">
   <Dial v-model="layer.opacity" :label="bg?t('底板与图片不透明度','Plate opacity'):t('不透明度','Opacity')" :min="0" :max="100" :default="100" unit="%"/>
   <details v-if="!alpha" :open="bg&&active">
    <summary>{{t('图像调整','Adjustments')}}</summary>
    <div class="stack">
     <div class="rgb">
      <label v-for="(c,i) in ['R','G','B']" :key="c">{{c}}<input type="number" :min="0" :max="255" :value="channels[i]" :aria-label="c" @change="channel(i,$event)" @keydown.enter="($event.target as HTMLInputElement).blur()"/></label>
     </div>
     <Dial v-model="layer.brightness" :label="t('亮度','Brightness')" :min="0" :max="200" :default="100" unit="%"/>
     <Dial v-model="layer.contrast" :label="t('对比度','Contrast')" :min="0" :max="200" :default="100" unit="%"/>
     <Dial v-model="layer.saturation" :label="t('饱和度','Saturation')" :min="0" :max="250" :default="100" unit="%"/>
     <Dial v-model="layer.hue" :label="t('色相','Hue')" :min="-180" :max="180" :default="0" unit="°"/>
    </div>
   </details>
   <details v-if="!alpha&&!bg">
    <summary>{{t('边缘效果','Edge effects')}}</summary>
    <div class="stack">
     <Dial v-model="layer.glow" :label="t('发光','Glow')" :min="0" :max="6" :step=".5" :default="0" unit="px"/>
     <Dial v-model="layer.outline" :label="t('描边','Outline')" :min="0" :max="3" :step=".5" :default="0" unit="px"/>
     <Dial v-model="layer.shadow" :label="t('阴影','Shadow')" :min="0" :max="100" :default="0" unit="%"/>
    </div>
   </details>
  </section>
  <section class="stack">
   <button class="btn" :disabled="!canRestore" :class="{on:layer.restore}" @click="emit('restore')" data-db-restore><Undo2/>{{t('取回备份中的组件','Use backed-up part')}}</button>
   <div class="hint" v-if="!canRestore">{{restoreHint||t('已有此场景的备份后可恢复。','A backup of this scene is required to restore.')}}</div>
   <div class="hint" v-else-if="layer.restore">{{t('设计已使用备份中的组件，生成后需应用才会写入游戏。','Using this part from backup. Stage and apply to change the game.')}}</div>
  </section>
 </div>
</template>
<style scoped>
.icon-list{margin:10px 12px 0;color:var(--accent)}
.db-properties{color:var(--body);font-size:.93rem}
.head{padding:12px 14px 0;gap:5px;color:var(--ink);font-size:1.05rem}
section{padding:13px 15px;border-bottom:var(--line)}
section:last-child{border-bottom:0}
.blend{font-size:.91rem}
.hint{font-size:.86rem;line-height:1.55;color:var(--muted)}
.thumb{width:40px;height:38px;object-fit:contain;border-radius:5px;background:repeating-conic-gradient(#33363b 0 25%,#25272b 0 50%) 0 0/12px 12px;border:var(--line)}
.swatch{display:block;width:32px;height:32px;border-radius:6px;position:relative;overflow:hidden;border:var(--rimline)}
.swatch.unset::before{content:'';position:absolute;inset:0;background:linear-gradient(-45deg,transparent 47%,#ef6658 48% 52%,transparent 53%);pointer-events:none}
.swatch input{width:100%;height:100%;opacity:0;cursor:pointer}
.hex{width:82px;min-width:0;font-variant-numeric:tabular-nums}
.quick{margin-left:auto;gap:6px}
.quick button{width:15px;height:15px;border-radius:50%}
.quick button.picked,.quick button:hover{outline:1px solid white;outline-offset:2px}
.rgb{display:flex;gap:8px}
.rgb label{display:flex;flex:1;align-items:center;justify-content:space-evenly;padding:4px;border-radius:5px;background:var(--bg);color:var(--quiet)}
.rgb input{width:29px;text-align:right;color:var(--body)}
.db-art{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;padding-top:4px}
.db-art button{display:flex;flex-direction:column;min-width:0;gap:5px;color:var(--muted);font-size:.86rem}
.db-art img{width:100%;height:auto;aspect-ratio:1.5;object-fit:cover;border-radius:5px}
.db-art button:hover img{outline:1px solid var(--accent);outline-offset:1px}
details>summary{cursor:pointer;line-height:2;color:var(--body)}details>summary:hover{color:var(--ink)}
details>.stack{margin:8px 0}
:deep(.choice){width:100%}
@container dashboard (max-width:920px){
 section{padding:11px}.head{padding-inline:11px}
 .thumb{width:32px;height:32px}.btn{padding-inline:8px}
 .quick button{width:13px;height:13px}
}
</style>
