<script setup lang="ts">
import {computed} from 'vue'
import {jpColours} from '../plateJP'
import {plateSize} from '../plateFit'
import {ImagePlus,EyeOff,Eye,Trash2,Dices,RotateCcw,Scan,FlipHorizontal2,FlipVertical2,ChevronDown,Check} from 'lucide-vue-next'
import {text as t} from '../locale'
import {hexInput} from '../dashboard'
import {getTemplate,plateOrigin,jpFields,plateImageSettings,randomNumber,provinces,plateText,type PlateOptions} from '../plateTemplates'
import Dial from './Dial.vue'
import Choice from './Choice.vue'

const p=defineProps<{o:PlateOptions}>()
const emit=defineEmits<{choose:[],drag:[v:boolean]}>()
const theme=computed(()=>getTemplate(p.o.template))
const china=computed(()=>theme.value.section==='CN')
const jp=computed(()=>p.o.layout==='jdm')
const originalLayout=computed(()=>p.o.mount&&p.o.layout===(theme.value.defaults.layout??'regular'))
const sizes=computed(()=>plateSize(p.o.template).join(' × '))
const mounts=computed(()=>[
 {value:'actual',label:t('保持真实比例','Actual proportions')},
 {value:'fill',label:t('拉伸填满','Stretch to fill')},
 {value:'custom',label:t('自定义缩放与位置','Custom scale & position')}
])
const types=computed(()=>[
 {value:'private',label:t('普通自用 · 白底绿字','Private · Green on white')},
 {value:'business',label:t('普通营业 · 绿底白字','Commercial · White on green')},
 {value:'kei',label:t('轻型自用 · 黄底黑字','Private kei · Black on yellow')},
 {value:'kei-business',label:t('轻型营业 · 黑底黄字','Commercial kei · Yellow on black')}
])
function setType(type:string){
 const o=p.o,key=type as keyof typeof jpColours
 if(o.jpType===key)return
 const office=theme.value.defaults,stock=office.jpType??'private'
 const last=jpFields(o,o.jpType??stock),next=jpFields(o,key)
 if(o.series===last.series)o.series=next.series
 if(o.kana===last.kana)o.kana=next.kana
 Object.assign(o,jpColours[key],{jpType:key})
 if(key===stock&&office.accent)o.accent=office.accent
}
const layouts=computed(()=>[
 {value:'regular',label:t('标准 · 地区与标语','Standard · Region & motto')},
 {value:'split',label:t('双行号码','Two rows')},
 {value:'cn',label:p.o.template==='cn-yellow-double'?t('黄牌 · 上二下五','Yellow · 2 + 5'):t('大号单行','Large single row')},
 {value:'jdm',label:t('日本 · 地区与假名','Japan · Region & kana')}
])
const fonts=computed(()=>[
 ...(p.o.mount?[{value:'regional',label:originalLayout.value?t('地区专用字形','Regional lettering'):t('标准字体','Standard lettering')}]:[]),
 {value:'road',label:t('公路体','Road')},{value:'block',label:t('粗黑体','Block')},
 {value:'mono',label:t('等宽体','Mono')},{value:'slab',label:t('复古衬线','Classic serif')},
 {value:'race',label:t('运动斜体','Sport italic')}
])
const borders=computed(()=>[
 {value:'single',label:t('单线','Single')},{value:'double',label:t('双线','Double')},
 {value:'cut',label:t('切角','Cut corners')},{value:'off',label:t('无边框','None')}
])
const colourFields=['paper','ink','accent','trim','strokeInk'] as const
type Colour=typeof colourFields[number]
const colourLabels=computed(()=>({paper:t('底色','Base'),ink:t('号码','Number'),accent:t('装饰','Accent'),trim:t('边框','Border'),strokeInk:t('描边','Stroke')}))
function colour(k:Colour,e:Event){
 const input=e.target as HTMLInputElement
 const value=hexInput(input.value)
 if(value)p.o[k]=value
 input.value=p.o[k]
}
function resetPicture(){
 const {off,imageOnly}=p.o
 Object.assign(p.o,plateImageSettings,{off,imageOnly})
}
function removePicture(){
 delete p.o.source
 Object.assign(p.o,plateImageSettings)
 emit('drag',false)
}
function province(e:Event){
 const prefix=(e.target as HTMLSelectElement).value
 if(prefix)p.o.number=prefix+(provinces.includes(p.o.number[0])?p.o.number.slice(1):p.o.number).slice(0,13)
}
const bare=computed(()=>!!p.o.source&&!p.o.off&&p.o.imageOnly)
const empty=computed(()=>!bare.value&&p.o.showNumber&&!p.o.number.trim())
const invalid=computed(()=>![p.o.number,p.o.line2,p.o.header,p.o.footer,p.o.kana].every(s=>plateText.test(s))||!/^[0-9]{0,3}$/.test(p.o.series))
const unusual=computed(()=>{
 const o=p.o
 if(!o.showNumber||!o.number)return false
 if(jp.value)return !/^(?:[0-9·・•.]{1,4}|[0-9·・•.]{2}-[0-9·・•.]{2})$/.test(o.number)
 if(china.value&&o.layout==='cn'){
   if(!provinces.includes(o.number[0]))return true
   const part=o.number.slice(1).replace('·','').toUpperCase()
   if(o.template==='cn-green')return !/^[A-Z][DF][0-9A-Z][0-9]{4}$/.test(part)
   if(o.template==='cn-heavy')return !/^[A-Z][0-9]{5}[DF]$/.test(part)
   return !/^[A-Z][A-Z0-9]{5}$/.test(part)
 }
 return false
})
</script>
<template>
 <div class="plate-inspector">
  <section v-if="!bare" class="stack gap8">
   <div class="spread">
    <b>{{t('牌照号码','Plate number')}}</b>
    <button class="icon small" data-plate-number-toggle :title="o.showNumber?t('关闭号码','Hide number'):t('显示号码','Show number')" :aria-pressed="o.showNumber" @click="o.showNumber=!o.showNumber">
     <Eye v-if="o.showNumber"/><EyeOff v-else/>
    </button>
   </div>
   <template v-if="o.showNumber">
    <div class="row gap4">
     <select v-if="china" class="province" :value="provinces.includes(o.number[0])?o.number[0]:''" :aria-label="t('省级简称','Province')" @change="province">
      <option value="" disabled>省</option><option v-for="c in provinces" :key="c">{{c}}</option>
     </select>
     <input class="text plate-number grow" :maxlength="14" v-model="o.number" spellcheck="false" data-plate-number :aria-label="t('牌照号码','Plate number')"/>
     <button class="icon" data-plate-shuffle :title="t('随机虚构号码','Generate a fictional number')" @click="o.number=randomNumber(o)"><Dices/></button>
     <button class="icon" :title="t('恢复模板号码','Default number')" @click="o.number=plateOrigin(o).number"><RotateCcw/></button>
    </div>
    <input v-if="o.layout==='split'" class="text plate-number" v-model="o.line2" maxlength="14" :placeholder="t('第二行号码','Second line')" :aria-label="t('第二行号码','Second line')"/>
    <span class="hint" v-if="empty">{{t('请输入号码，或关闭号码显示。','Enter a number or turn it off.')}}</span>
    <span class="hint" v-if="unusual">{{t('已保留自定义号码。点骰子可生成此地区的示例格式。','Kept your custom text. Roll the dice for this region’s format.')}}</span>
    <Choice v-model="o.face" :options="fonts" :label="t('号码字体','Number font')"/>
   </template>
   <Choice v-if="o.jpType&&jp" :model-value="o.jpType" :options="types" @update:model-value="setType" :label="t('日本号牌类型','Japanese plate class')" data-plate-class/>
   <Choice v-model="o.layout" :options="layouts" :label="t('版式','Layout')"/>
   <div class="row gap6" v-if="o.layout!=='cn'">
    <input class="text grow" v-model="o.header" maxlength="28" :placeholder="t('地区名称','Region')" :aria-label="t('地区名称','Region')"/>
    <input v-if="jp" class="text series" v-model="o.series" maxlength="3" inputmode="numeric" :aria-label="t('分类编号','Class code')"/>
    <input v-if="jp&&o.showNumber" class="text kana" v-model="o.kana" maxlength="3" :aria-label="t('假名','Kana')"/>
   </div>
   <input v-if="o.layout==='regular'||o.layout==='split'" v-model="o.footer" class="text" maxlength="28" :placeholder="t('底部标语','Motto')" :aria-label="t('底部标语','Motto')"/>
   <p class="hint" v-if="originalLayout&&jp">{{t('输入 1 至 4 位数字，短号自动补圆点。','Use 1–4 digits. Short numbers gain leading dots.')}}</p>
   <p class="hint" v-else-if="!o.mount&&theme.section!=='Studio'&&theme.section!=='NFS'">{{t('保留旧版排版。选择新模板即可使用新版字形和比例。','Legacy layout retained. Select a new template for regional lettering and fit.')}}</p>
   <p class="hint accent" role="alert" v-if="invalid">{{t('请使用中日文、字母、数字和常用标点。分类编号只接受数字。','Use CJK text, letters, numbers and simple punctuation. Class codes take digits only.')}}</p>
   <details v-if="o.showNumber">
    <summary><ChevronDown/>{{t('字号、间距与位置','Size, spacing & position')}}</summary>
    <div class="stack gap8">
     <Dial v-model="o.size" :label="t('字号','Type size')" :min="35" :max="145" :default="100" unit="%"/>
     <Dial v-model="o.gap" :label="t('间距','Tracking')" :min="-6" :max="18" :default="4"/>
     <Dial v-model="o.tx" :label="t('水平','Horizontal')" :min="-200" :max="200" :default="0"/>
     <Dial v-model="o.ty" :label="t('垂直','Vertical')" :min="-110" :max="110" :default="0"/>
     <Dial v-model="o.stroke" :label="t('描边','Outline')" :min="0" :max="9" :default="0"/>
     <Dial v-model="o.shadow" :label="t('阴影','Shadow')" :min="0" :max="12" :default="1"/>
     <button class="btn small" @click="o.tx=o.ty=0"><Scan/>{{t('居中','Centre')}}</button>
     <span class="hint">{{t('长号码会自动缩小。调整位置时留意边缘。','Long numbers shrink to fit. Check the edges when moving text.')}}</span>
    </div>
   </details>
  </section>
  <section class="stack gap8" v-if="o.mount">
   <div class="spread"><b>{{t('牌面适配','Plate fit')}}</b><small class="muted">{{theme.section==='US'?'12 × 6 in':sizes+' mm'}}</small></div>
   <Choice v-model="o.mount" :options="mounts" :label="t('适配方式','Fit mode')" data-plate-mount/>
   <span class="hint" v-if="o.mount==='fill'">{{t('会改变整块牌面及字符比例。','Stretches the whole plate, including its letters.')}}</span>
   <template v-if="o.mount==='custom'">
    <Dial v-model="o.mountZoom!" :label="t('牌面缩放','Plate scale')" :min="40" :max="140" :default="100" unit="%"/>
    <Dial v-model="o.mountX!" :label="t('水平位置','Offset X')" :min="-100" :max="100" :default="0"/>
    <Dial v-model="o.mountY!" :label="t('垂直位置','Offset Y')" :min="-100" :max="100" :default="0"/>
    <button class="btn small" @click="o.mountX=o.mountY=0;o.mountZoom=100"><Scan/>{{t('还原缩放并居中','Reset & centre')}}</button>
   </template>
   <label class="row gap8 hint mount-colour">
    <input type="color" :value="o.backing" @input="o.backing=($event.target as HTMLInputElement).value.toUpperCase()"/>
    {{t('支架颜色','Holder colour')}} <span class="grow"></span><span>{{o.backing}}</span>
   </label>
  </section>
  <section class="stack gap8">
   <b>{{t('自定义背景','Background artwork')}}</b>
   <div class="row gap4">
    <button class="btn grow" data-plate-image @click="emit('choose')"><ImagePlus/>{{o.source?t('更换图片','Replace image'):t('添加图片','Add image')}}</button>
    <template v-if="o.source">
     <button class="icon" @click="o.off=!o.off;emit('drag',!o.off)" :aria-pressed="!o.off" :title="o.off?t('显示图片','Show image'):t('隐藏图片','Hide image')"><EyeOff v-if="o.off"/><Eye v-else/></button>
     <button class="icon" @click="removePicture" :title="t('移除图片','Remove image')"><Trash2/></button>
    </template>
   </div>
   <template v-if="o.source&&!o.off">
    <label class="row gap6"><input type="checkbox" v-model="o.imageOnly" data-plate-raw @change="emit('drag',true)"/>{{t('仅图片，保留文字参数','Artwork only, keep text settings')}}</label>
    <div class="spread">
     <div class="segment">
      <button :class="{active:o.fit==='contain'}" @click="o.fit='contain';o.x=o.y=0;o.zoom=100">{{t('适应','Fit')}}</button>
      <button :class="{active:o.fit==='cover'}" @click="o.fit='cover';o.x=o.y=0;o.zoom=100">{{t('填满','Fill')}}</button>
      <button :class="{active:o.fit==='stretch'}" @click="o.fit='stretch';o.x=o.y=0;o.zoom=100">{{t('拉伸','Stretch')}}</button>
     </div>
     <button class="icon" :title="t('重置构图','Reset framing')" @click="resetPicture"><RotateCcw/></button>
    </div>
    <Dial v-model="o.zoom" :label="t('缩放','Zoom')" :min="10" :max="500" :default="100" unit="%"/>
    <Dial v-model="o.angle" :label="t('旋转','Rotate')" :min="-180" :max="180" :default="0" unit="°"/>
    <Dial v-model="o.imageOpacity" :label="t('不透明度','Opacity')" :min="0" :max="100" :default="100" unit="%"/>
    <div class="spread">
     <button class="btn small" @click="o.x=o.y=0"><Scan/>{{t('居中','Centre')}}</button>
     <div class="row gap4">
      <button class="icon" :class="{on:o.flipX}" @click="o.flipX=!o.flipX" :title="t('水平翻转','Flip horizontally')"><FlipHorizontal2/></button>
      <button class="icon" :class="{on:o.flipY}" @click="o.flipY=!o.flipY" :title="t('垂直翻转','Flip vertically')"><FlipVertical2/></button>
     </div>
    </div>
    <details>
     <summary><ChevronDown/>{{t('色调与位置','Tone & position')}}</summary>
     <div class="stack gap6">
      <Dial v-model="o.brightness" :label="t('亮度','Brightness')" :min="0" :max="200" :default="100" unit="%"/>
      <Dial v-model="o.contrast" :label="t('对比度','Contrast')" :min="0" :max="200" :default="100" unit="%"/>
      <Dial v-model="o.saturation" :label="t('饱和度','Saturation')" :min="0" :max="200" :default="100" unit="%"/>
      <Dial v-model="o.x" :label="t('水平','Horizontal')" :min="-250" :max="250" :default="0" unit="%"/>
      <Dial v-model="o.y" :label="t('垂直','Vertical')" :min="-250" :max="250" :default="0" unit="%"/>
     </div>
    </details>
   </template>
   <span v-else-if="o.source" class="hint">{{t('背景已隐藏，草稿中保留原图。','Hidden. The saved design keeps the image.')}}</span>
   <span v-else class="hint">{{t('拖入 PNG、JPG、WebP 或 DDS。','Drop a PNG, JPG, WebP or DDS.')}}</span>
  </section>
  <section class="stack gap8" v-if="!bare">
   <b>{{t('配色与边框','Colour & trim')}}</b>
   <div class="swatches">
    <label v-for="k in colourFields.filter(k=>k!=='strokeInk'||o.stroke)" :key="k" class="stack gap4">
     {{colourLabels[k]}}
     <span class="row gap4">
      <input type="color" :value="o[k]" @input="o[k]=($event.target as HTMLInputElement).value.toUpperCase()" :aria-label="colourLabels[k]"/>
      <input type="text" :value="o[k]" @change="colour(k,$event)" maxlength="7" :aria-label="colourLabels[k]+' HEX'" @keydown.enter="($event.target as HTMLInputElement).blur()"/>
     </span>
    </label>
   </div>
   <Choice v-model="o.border" :options="borders" :label="t('边框','Border')"/>
   <div class="row gap8">
    <button class="btn small grow" :class="{on:o.decoration}" :aria-pressed="o.decoration" @click="o.decoration=!o.decoration"><Check v-if="o.decoration"/>{{t('图案','Graphic')}}</button>
    <button class="btn small grow" :class="{on:o.fasteners}" :aria-pressed="o.fasteners" @click="o.fasteners=!o.fasteners"><Check v-if="o.fasteners"/>{{t('螺丝','Bolts')}}</button>
   </div>
  </section>
 </div>
</template>
<style scoped>
section{padding:14px;border-bottom:var(--line)}
.mount-colour input{width:28px;height:21px;cursor:pointer}
.plate-number{font:600 1.22rem var(--race);letter-spacing:.04em}
.province,.series,.kana{width:52px;text-align:center;padding:4px;height:33px;border:var(--rimline);border-radius:5px;background-color:var(--plate)}
.province{width:45px;cursor:pointer}
.province option{background:var(--plate)}
details summary{cursor:pointer;padding:5px 0;font-size:.93rem;color:var(--body);display:flex;gap:6px;align-items:center}
details summary svg{width:14px;transform:rotate(-90deg)}
details[open] summary svg{transform:rotate(0)}
details[open] summary{margin-bottom:6px}
.swatches{display:grid;grid-template-columns:1fr 1fr;gap:7px}
.swatches label{font-size:.85rem;color:var(--muted)}
.swatches span{padding:3px;border:var(--rimline);border-radius:5px}
.swatches input[type=text]{width:0;flex:1;font:12px var(--mono);color:var(--ink)}
.swatches input[type=color]{width:28px}
@media(max-width:1080px){section{padding:11px}.swatches input[type=color]{width:24px}}
</style>
