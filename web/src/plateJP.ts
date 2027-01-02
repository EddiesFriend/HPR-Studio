// Japanese medium plate, drawn in the 330 × 165 mm coordinate system of
// 道路運送車両法施行規則 第一号様式. Reference measurements are in research/plates/v133/JP.
import type {PlateOptions} from './plateTemplates.ts'
import {plateGlyph} from './plateGlyph.ts'
import {jpDie} from './plateJPGlyphs.ts'

type Pen=CanvasRenderingContext2D
type Kind=NonNullable<PlateOptions['jpType']>
export const jpColours:Record<Kind,Partial<PlateOptions>>={
 private:{paper:'#F4F5F1',ink:'#103E29',trim:'#E8EAE6',accent:'#B9D3D0'},
 business:{paper:'#084D30',ink:'#FAFAF2',trim:'#0A462E',accent:'#54A68B'},
 kei:{paper:'#FFC328',ink:'#151617',trim:'#F8B922',accent:'#FFDE71'},
 'kei-business':{paper:'#101315',ink:'#F8D12E',trim:'#14181A',accent:'#53636E'}
}
export const jpDefaults:Record<string,Partial<PlateOptions>>={}
for(const name of ['shinagawa','yokohama','shonan','nerima','tama','gunma','fuji','osaka','naniwa','kobe','kei']){
 const jpType=name==='kei'?'kei':name==='kobe'?'business':'private'
 jpDefaults['jp-'+name]={
  ...jpColours[jpType],jpType,face:'regional',border:'single',gap:4,shadow:1,
  ...(name==='fuji'?{accent:'#82CAE2'}:{})
 }
}

function gradient(p:Pen,x:number,y:number,dx:number,dy:number,...colours:string[]){
 const g=p.createLinearGradient(x,y,x+dx,y+dy)
 colours.forEach((c,i)=>g.addColorStop(i/(colours.length-1),c))
 return g
}

// An original red Fuji composition with stacked ribbons of cloud. The mountain
// and the snow channels are separate from the letters and optional artwork.
function fuji(p:Pen,o:PlateOptions){
 p.save()
 p.fillStyle=gradient(p,0,0,0,128,o.accent,o.accent+'98',o.accent+'00')
 p.fillRect(0,0,330,128)
 const clouds=new Path2D()
 for(let i=0;i<74;i++){
  const x=(i*89)%374-40,y=6+(i*17)%93
  const w=8+(i*11)%50
  clouds.roundRect(x,y,w,1.7,1)
  clouds.roundRect(x+w*.21,y-1.5,w*.54,2,1)
  clouds.roundRect(x+w*.33,y-2.4,w*.25,1.5,1)
 }
 p.fillStyle=o.paper+'9E';p.fill(clouds)
 p.fillStyle=gradient(p,0,32,0,123,'#CB655B','#EA9281DA','#F7B09E76','#FFCAAB00')
 p.fill(new Path2D('M-10 144C80 123 170 85 222 44L239 30L244 30L249 32L253 29L260 31L264 30Q294 58 340 87V165H-10Z'))
 p.fillStyle=o.paper+'DF'
 p.fill(new Path2D('M222 44L239 30L244 30L249 32L253 29L260 31L264 30L284 48L267 37L272 48L264 39L267 55L257 35L256 43L253 38L253 60L247 37L243 46L242 38L228 55L233 43L218 54L230 40Z'))
 p.fillStyle='#A34F4933'
 p.fill(new Path2D('M214 58L169 94L184 85L163 103L212 73L197 79ZM227 52L208 85L218 74L207 92L222 74ZM267 57L303 92L286 82L290 88L271 70Z'))
 p.fillStyle=gradient(p,0,132,0,33,'#6F9D8600','#66998835')
 p.fill(new Path2D('M0 136Q35 143 72 141T180 135T330 128V165H0Z'))
 p.restore()
}

// Fine, fixed paint stipple. A repeated tile keeps repeated exports identical.
let grain:OffscreenCanvas|undefined
function enamel(p:Pen,o:PlateOptions){
 p.fillStyle=o.paper;p.fillRect(0,0,330,165)
 if(o.decoration){
  if(o.template==='jp-fuji')fuji(p,o)
  else{
   p.fillStyle=gradient(p,0,0,40,165,o.accent+'14',o.accent+'00',o.accent+'09')
   p.fillRect(0,0,330,165)
  }
 }
 p.fillStyle=gradient(p,0,0,52,165,'#FFFFFF10','#FFFFFF00','#08101204','#FFFFFF04','#0E111308')
 p.fillRect(0,0,330,165)
 if(!grain){
  grain=new OffscreenCanvas(128,128)
  const tile=grain.getContext('2d')!
  const dots=tile.createImageData(128,128)
  let state=330165
  for(let j=0;j<dots.data.length;j+=4){
   state=(Math.imul(state,1664525)+1013904223)>>>0
   dots.data[j]=dots.data[j+1]=dots.data[j+2]=state>>>31?255:0
   dots.data[j+3]=(state>>>24)&7
  }
  tile.putImageData(dots,0,0)
 }
 p.save();p.scale(.45,.45)
 p.fillStyle=p.createPattern(grain,'repeat')!;p.fillRect(0,0,734,367)
 p.restore()
}

function rim(p:Pen,o:PlateOptions){
 if(o.border==='off')return
 const trace=(d:number,w:number,colour:string|CanvasGradient)=>{
  p.beginPath()
  if(o.border==='cut'){
   const c=14
   p.moveTo(c+d,d);p.lineTo(330-d,d);p.lineTo(330-d,165-c-d)
   p.lineTo(330-c-d,165-d);p.lineTo(d,165-d);p.lineTo(d,c+d);p.closePath()
  }else p.roundRect(d,d,330-2*d,165-2*d,Math.max(3,10-d*.72))
  p.strokeStyle=colour;p.lineWidth=w;p.stroke()
 }
 // Paint follows the raised roll in the aluminium. The inner lip reverses
 // the light direction of the outer lip.
 trace(3.8,6.5,o.trim)
 trace(1.4,1.8,gradient(p,0,0,38,165,'#FFFFFFA2','#FFFFFF1A','#050D103B'))
 trace(3,1.5,gradient(p,0,0,38,165,'#FFFFFF80','#FFFFFF24','#FFFFFF25'))
 trace(4.2,1.3,gradient(p,0,0,38,165,'#FFFFFF29','#FFFFFF18','#FFFFFF60'))
 trace(5.5,1.4,gradient(p,0,0,72,165,'#06111610','#16181205','#FFFFFFA3'))
 trace(6.7,1.3,gradient(p,0,0,72,165,'#06111620','#1618120A','#FFFFFF85'))
 trace(7.7,1,gradient(p,0,0,72,165,'#060F1615','#0B15150A','#FFFFFF52'))
 trace(.45,.9,'#0F161828')
 if(o.border==='double')trace(10.2,1.1,o.trim)
}

function fastener(p:Pen,x:number){
 p.save();p.translate(x,25)
 const disc=(y:number,r:number,fill:string|CanvasGradient)=>{
  p.beginPath();p.arc(0,y,r,0,Math.PI*2);p.fillStyle=fill;p.fill()
 }
 disc(.9,6.6,'#00000024')
 disc(0,5.9,'#172125')
 disc(-.1,5.7,gradient(p,0,-6,0,12,'#EDF0F0','#B7BCBC','#626669','#BBBBBC'))
 p.rotate(x===60?-.19:.27)
 const head=new Path2D('M-2.6 -4.5H2.6L5.2 0L2.6 4.5H-2.6L-5.2 0Z')
 p.strokeStyle='#343939';p.lineWidth=.64;p.stroke(head)
 p.fillStyle=gradient(p,-2,-4,4,8,'#666C70','#DDE1DC','#818780','#D8D8D2')
 p.fill(head)
 const slot=new Path2D('M-.7 -3H.7V-.7H3V.7H.7V3H-.7V.7H-3V-.7H-.7Z')
 p.translate(0,.35);p.fillStyle='#EBF0EA';p.fill(slot)
 p.translate(0,-.5);p.fillStyle='#343A3B';p.fill(slot)
 p.restore()
}

type Stamp=(colour:string,extra:number)=>void
function emboss(p:Pen,o:PlateOptions,draw:Stamp,serial=false){
 const stroke=serial?o.stroke*.95:0
 if(o.shadow){
  p.save()
  const depth=(serial ? .74 : .48)*o.shadow
  p.translate(.68*depth,depth*1.45)
  draw('#08132214',stroke+.82)
  p.restore()
  p.save()
  p.translate(.46*depth,depth)
  draw('#0D1B2347',stroke+.38)
  p.restore()
 }
 p.save();p.translate(-.2,-.45);draw('#FFFFFF70',stroke+.3);p.restore()
 if(stroke)draw(o.strokeInk,stroke)
 draw(o.ink,0)
}

const local='"Yu Gothic","Meiryo","Microsoft YaHei UI",sans-serif'
const font:Record<PlateOptions['face'],string>={
 regional:'600 100px Bahnschrift,'+local,
 road:'650 100px Bahnschrift,"Arial Narrow",'+local,
 block:'900 100px "Arial Black",Impact,'+local,
 mono:'700 100px Consolas,"Courier New",'+local,
 slab:'700 100px Georgia,"Times New Roman",'+local,
 race:'italic 800 100px Bahnschrift,"Arial Black",'+local
}

// Only the extra faces and unsupported characters use a local font. Keep
// narrow glyphs narrow by using the zero's metrics as the numeric em box.
function localMark(p:Pen,o:PlateOptions,ch:string,w:number,h:number,serial:boolean){
 p.font=font[serial?o.face:'road'];p.textBaseline='alphabetic';p.textAlign='left'
 const m=p.measureText(ch),em=p.measureText(/[0-9]/.test(ch)?'0':'H')
 const sy=h/Math.max(1,em.actualBoundingBoxAscent+em.actualBoundingBoxDescent,
                     m.actualBoundingBoxAscent+m.actualBoundingBoxDescent)
 const sx=Math.min(sy,w/Math.max(1,em.actualBoundingBoxLeft+em.actualBoundingBoxRight,
                                 m.actualBoundingBoxLeft+m.actualBoundingBoxRight))
 const x=(m.actualBoundingBoxLeft-m.actualBoundingBoxRight)/2
 const y=(m.actualBoundingBoxAscent-m.actualBoundingBoxDescent)/2
 emboss(p,o,(colour,extra)=>{
  p.save();p.scale(sx,sy)
  if(extra){p.lineWidth=extra/sx;p.strokeStyle=colour;p.strokeText(ch,x,y)}
  p.fillStyle=colour;p.fillText(ch,x,y);p.restore()
 },serial)
}

function mark(p:Pen,o:PlateOptions,ch:string,x:number,y:number,w:number,h:number,kind:'number'|'class'|'office'|'kana'){
 if(!ch.trim())return
 const serial=kind==='number'
 const die=serial&&o.face!=='regional'&&ch!=='-'&&ch!=='·'?undefined:jpDie(ch,kind)
 const symbol=die?.path??plateGlyph(ch,'JP')
 p.save();p.translate(x,y)
 if(symbol){
  const sourceWidth=die?(kind==='class'?23:40):100
  const sourceHeight=die?(serial?80:40):100
  const path=new Path2D()
  path.addPath(symbol,{a:w/sourceWidth,d:h/sourceHeight,e:-w/2,f:-h/2})
  const weight=die?.weight??0
  const spread=weight?weight*h/sourceHeight:die?0:Math.min(w,h)*(kind==='kana' ? .047 : .026)
  emboss(p,o,(colour,extra)=>{
   if(spread+extra>0){
    p.strokeStyle=colour;p.lineWidth=spread+extra;p.stroke(path)
   }
   if(!weight){
    p.fillStyle=colour;p.fill(path,die?'evenodd':'nonzero')
   }
  },serial)
 }else localMark(p,o,ch,w,h,serial)
 p.restore()
}

function heading(p:Pen,o:PlateOptions){
 const place=Array.from(o.header.trim()),code=Array.from(o.series.trim())
 const n=place.length,m=code.length
 const w=n<=2?40:n===3?30:n===4&&m===2?27:22
 const gap=n<=2?6:3.5,sep=m&&n?9:0
 const cw=m===3?23:n===4?27:30,cg=m===3?4:7
 const region=n?w*n+gap*(n-1):0
 const series=m?cw*m+cg*(m-1):0
 const width=region+sep+series
 const scale=Math.min(1,184/Math.max(width,1))
 const x=165-width*scale/2
 place.forEach((ch,i)=>{
  const small=n===3&&i===1&&ch==='ケ'
  mark(p,o,ch,x+(w/2+(w+gap)*i)*scale,35,(small?28:w)*scale,(small?33:40)*scale,'office')
 })
 code.forEach((ch,i)=>mark(p,o,ch,x+(region+sep+cw/2+(cw+cg)*i)*scale,35,cw*scale,40*scale,'class'))
}

function identifier(p:Pen,o:PlateOptions){
 const kana=Array.from(o.kana.trim())
 const kw=kana.length>1?46/kana.length:39
 kana.forEach((ch,i)=>mark(p,o,ch,40+(i-(kana.length-1)/2)*(kw+2),110,kw,kw,'kana'))
 const value=o.number.trim().normalize('NFKC').replace(/[•・.]/gu,'·')
 if(!value)return
 const tracking=(o.gap-4)*.75
 p.save();p.translate(o.tx*330/512,o.ty*165/256)
 // All four positions stay fixed on a short number. Only a complete four-
 // digit identifier carries the rectangular separator.
 if(/^[0-9·]{1,4}$|^[0-9·]{2}-[0-9·]{2}$/.test(value)){
  const cells=value.replace('-','').padStart(4,'·')
  const scale=Math.min(o.size/100,(54+tracking)/40)
  const stamp=(ch:string,x:number)=>mark(p,o,ch,x,110,40*scale,80*scale,'number')
  const centres=[95,150,235,290]
  Array.from(cells).forEach((ch,i)=>stamp(ch,centres[i]+(i-1.5)*tracking))
  if(!cells.includes('·'))stamp('-',192.5)
 }else{
  const chars=Array.from(value),step=50+tracking
  const scale=Math.min(o.size/100,240/((chars.length-1)*step+40))
  chars.forEach((ch,i)=>mark(p,o,ch,192.5+(i-(chars.length-1)/2)*step*scale,110,40*scale,80*scale,'number'))
 }
 p.restore()
}

export function drawJP(p:Pen,o:PlateOptions,photo:()=>void,customLabels?:()=>void):void{
 p.save()
 p.lineCap='round';p.lineJoin='round'
 p.beginPath();p.roundRect(0,0,330,165,10);p.clip()
 enamel(p,o)
 p.save();photo();p.restore()
 rim(p,o)
 if(o.fasteners){fastener(p,60);fastener(p,270)}
 if(customLabels)customLabels()
 else {
  heading(p,o)
  if(o.showNumber)identifier(p,o)
 }
 p.restore()
}
