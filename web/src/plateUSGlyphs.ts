// Original serial dies, in a 56 × 132 em. The cap, shoulder, waist and
// punch geometry vary independently of the physical pitch on the blank.
import type {PlateOptions} from './plateTemplates.ts'

type Pen=CanvasRenderingContext2D
type Die={
 width:number; height:number; pitch:number; space:number; x:number; y:number
 stem:number; bar:number; shoulder:number; waist:number; arch:number
 one:'foot'|'flag'|'slant'; seven:'bow'|'sickle'|'rake'
 four:'open'|'closed'|'steep'; flat?:boolean
}

const dies:Record<string,Die>={
 'us-ca':{width:60,height:133,pitch:75,space:1,x:300,y:184,
  stem:13,bar:14,shoulder:25,waist:65,arch:26,one:'slant',seven:'sickle',four:'open'},
 'us-black':{width:68,height:133,pitch:86,space:31,x:300,y:181,
  stem:10,bar:12,shoulder:26,waist:63,arch:29,one:'foot',seven:'bow',four:'open'},
 'us-ny':{width:49,height:141,pitch:63,space:55,x:300,y:151,
  stem:16,bar:13,shoulder:33,waist:60,arch:36,one:'flag',seven:'sickle',four:'closed'},
 'us-fl':{width:49,height:132,pitch:67,space:125,x:300,y:160,
  stem:13,bar:13,shoulder:24,waist:63,arch:22,one:'foot',seven:'rake',four:'open'},
 'us-tx':{width:50,height:127,pitch:69,space:48,x:297,y:171,
  stem:18,bar:14,shoulder:21,waist:64,arch:31,one:'flag',seven:'bow',four:'steep',flat:true},
 'us-nv':{width:54,height:132,pitch:83,space:68,x:300,y:163,
  stem:14,bar:13,shoulder:21,waist:61,arch:25,one:'foot',seven:'rake',four:'open'},
 'us-az':{width:52,height:130,pitch:69,space:4,x:320,y:140,
  stem:16,bar:14,shoulder:20,waist:61,arch:30,one:'flag',seven:'rake',four:'closed',flat:true},
 'us-hi':{width:63,height:150,pitch:80,space:67,x:300,y:151,
  stem:14,bar:15,shoulder:37,waist:59,arch:55,one:'slant',seven:'sickle',four:'closed'},
 'us-wa':{width:55,height:137,pitch:76,space:2,x:300,y:181,
  stem:12,bar:11,shoulder:25,waist:66,arch:25,one:'foot',seven:'bow',four:'open'},
 'us-or':{width:64,height:149,pitch:78,space:79,x:300,y:150,
  stem:13,bar:15,shoulder:23,waist:63,arch:54,one:'foot',seven:'rake',four:'closed'}
}

const cache=new Map<string,Path2D>()
function makeGlyph(id:string,c:string,d:Die){
 const {stem:s,bar:t,shoulder:r,waist:m,arch:a}=d
 const ca=id==='us-ca',old=id==='us-black',wa=id==='us-wa',or=id==='us-or'
 const tx=id==='us-tx',ny=id==='us-ny',hi=id==='us-hi',az=id==='us-az',fl=id==='us-fl'
 const path=new Path2D()
 const shape=(data:string)=>path.addPath(new Path2D(data))
 const loop=(y:number,h:number,ry:number,rx=28)=>{
  const r=Math.min(ry,h/2)
  path.roundRect(0,y,56,h,{x:rx,y:r})
  path.roundRect(s,y+t,56-2*s,h-2*t,{x:rx-s,y:Math.max(3,r-t*.75)})
 }
 const hole=(y:number,h:number)=>{
  const k=Math.min(r*.57,h/2)
  shape(`M${s} ${y} H${46-s} Q${56-s} ${y} ${56-s} ${y+k} V${y+h-k} Q${56-s} ${y+h} ${46-s} ${y+h} H${s}Z`)
 }
 // Short chamfers on the Florida narrow die, unlike the round bowls
 // used on the later Sunshine State run.
 if(fl){
  const corners:Record<string,string>={
   '0':'M8 0H48L56 14V118L48 132H8L0 118V14ZM16 14V118H40V14Z',
   '2':'M0 27V14L8 0H48L56 14V53L16 91V118H56V132H0V85L40 46V14H16V27Z',
   '3':'M0 26V14L8 0H48L56 14V56L49 66L56 76V118L48 132H8L0 118V106H16V118H40V78L33 72H23V60H33L40 54V14H16V26Z',
   '6':'M56 26H40V14H16V54H48L56 68V118L48 132H8L0 118V14L8 0H48L56 14ZM16 68V118H40V68Z',
   '8':'M8 0H48L56 14V56L49 66L56 76V118L48 132H8L0 118V76L7 66L0 56V14ZM16 14V59H40V14ZM16 73V118H40V73Z',
   '9':'M0 106H16V118H40V78H8L0 64V14L8 0H48L56 14V118L48 132H8L0 118ZM16 14V64H40V14Z',
   P:'M0 0H48L56 14V62L48 76H16V132H0ZM16 14V62H40V14Z',
   R:'M0 0H48L56 14V62L48 76H39L56 132H40L23 76H16V132H0ZM16 14V62H40V14Z',
   Q:'M8 0H48L56 14V115L50 122L56 132H40L34 124H8L0 110V14ZM16 14V110H27L21 96H35L40 105V14Z'
  }
  if(corners[c])return new Path2D(corners[c])
 }
 switch(c){
  case 'Q':
   // Keep the tail within the same closed contour. A separate cross-stroke
   // would punch a hole where it crosses the bowl under even-odd filling.
   shape(`M28 0Q56 0 56 ${a}V${132-a}Q56 113 48 122L56 132H41L37 130Q33 132 28 132Q0 132 0 ${132-a}V${a}Q0 0 28 0ZM28 ${t}Q${s} ${t} ${s} ${a}V${132-a}Q${s} ${132-t} 28 ${132-t}H30L21 97H34L${56-s} 108V${a}Q${56-s} ${t} 28 ${t}Z`)
   break
  case '0':case 'O':
   if(id==='us-nv'&&c==='0'){loop(0,132,13,15);break}
   loop(0,132,c==='O'?Math.min(64,a+5):a,az?24:28)
   break
  case '1':
   if(d.one==='foot')shape(`M5 16L23 0H${29+s/2}V${132-t}H52V132H3V${132-t}H${29-s/2}V21L12 28Z`)
   else if(d.one==='flag')shape(`M8 9L25 0H${26+s}V132H26V19H8Z`)
   else shape(`M4 21L25 0H${25+s}V132H25V24L12 35Z`)
   break
  case '2':
   if(old||ca||wa||fl)
    shape(`M0 24Q3 0 28 0C50 0 56 13 56 30C56 56 20 82 ${s} ${132-t}H56V132H0V121C0 85 ${56-s} 51 ${56-s} 29Q${56-s} ${t} 28 ${t}Q17 ${t} ${s} 29Z`)
   else
    shape(`M0 31C0 10 11 0 28 0Q56 0 56 31C56 59 ${s} 88 ${s} ${132-t}H56V132H0V121C0 84 ${56-s} 49 ${56-s} 31Q${56-s} ${t} 28 ${t}Q${s} ${t} ${s} 31Z`)
   break
  case '3':
   if(az||tx||or)shape(`M1 0H55V15L34 ${m-8}Q56 ${m-6} 56 92V99Q56 132 27 132Q0 132 0 102H${s}Q${s} ${132-t} 28 ${132-t}Q${56-s} ${132-t} ${56-s} 99V90Q${56-s} ${m+6} 17 ${m+6}V${m-5}L38 ${t}H1Z`)
   else shape(`M0 18Q6 0 27 0Q55 0 55 32Q55 54 42 ${m}Q56 70 56 98Q56 132 27 132Q7 132 0 112L12 104Q18 ${132-t} 27 ${132-t}Q${56-s} ${132-t} ${56-s} 97Q${56-s} ${m+7} 21 ${m+7}V${m-7}Q${55-s} ${m-7} ${55-s} 33Q${55-s} ${t} 27 ${t}Q18 ${t} 12 26Z`)
   break
  case '4':{
   const x=tx?48:46
   const y=wa?85:tx?84:88
   if(d.four==='open')shape(`M23 0H${23+s}L${s} ${y}H${x-s}V48H${x}V${y}H56V${y+t}H${x}V132H${x-s}V${y+t}H0V${y}Z`)
   else shape(`M${d.four==='steep'?21:28} 0H${x}V${y}H56V${y+t}H${x}V132H${x-s}V${y+t}H0V${y}ZM${s} ${y}H${x-s}V22Z`)
   break
  }
  case '5':{
   const bottom=wa||ca||or||fl
    ?`Q56 132 28 132Q0 132 0 102H${s}Q${s} ${132-t} 28 ${132-t}`
    :`Q56 132 26 132Q10 132 0 123L7 ${117-t/2}Q16 ${132-t} 26 ${132-t}`
   const outer=`M55 0V${t}H${1+s}V${m-16}Q${s+8} ${m-19} 31 ${m-19}Q56 ${m-19} 56 ${m+13}V98`
   return new Path2D(outer+bottom+`Q${56-s} ${132-t} ${56-s} 98V${m+12}Q${56-s} ${m-5} 28 ${m-5}Q${s+4} ${m-5} ${s+1} ${m+5}H1V0Z`)
  }
  case '6':case '9':{
   const y=ca||wa?56:m-10
   const six=new Path2D(`M56 30H${56-s}Q${56-s} ${t} 28 ${t}Q${s} ${t} ${s} 34V${y+5}Q21 ${y} 30 ${y}Q56 ${y} 56 ${y+31}V100Q56 132 28 132Q0 132 0 100V34Q0 0 28 0Q56 0 56 30Z`)
   six.roundRect(s,y+t,56-2*s,132-y-2*t,{x:28-s,y:17})
   path.addPath(six,c==='9'?{a:-1,d:-1,e:56,f:132}:{})
   break
  }
  case '7':
   if(old)shape('M0 0H56V15Q34 45 19 132H5Q14 62 40 14H0Z')
   else if(d.seven==='rake')shape(`M0 0H56V${t}L18 132H${18-s}L${56-s} ${t}H0Z`)
   else if(d.seven==='bow')shape(`M0 0H56V${t}Q${22+s} 65 ${14+s} 132H14Q16 80 ${56-s} ${t}H0Z`)
   else shape(`M0 0H56V${t}C38 58 ${s+16} 91 ${s+14} 132H14Q14 72 ${56-s} ${t}H0Z`)
   break
  case '8':{
   const k=tx?39:43
   shape(`M28 0Q55 0 55 31V${Math.max(31,m-24)}Q55 ${m-4} ${k} ${m}Q56 ${m+5} 56 ${m+25}V101Q56 132 28 132Q0 132 0 101V${m+25}Q0 ${m+5} ${56-k} ${m}Q1 ${m-4} 1 ${m-24}V31Q1 0 28 0Z`)
   path.roundRect(s,t,56-2*s,m-t*1.5,{x:28-s,y:hi?26:15})
   path.roundRect(s,m+t/2,56-2*s,132-m-t*1.5,{x:28-s,y:hi?29:16})
   break
  }
  case 'A':{
   const left=wa?17:old?18:tx?16:21
   const y=wa?88:or?85:82
   shape(`M0 132L${left} 0H${56-left}L56 132H${56-s}L${53-s} ${y+t}H${s+3}L${s} 132ZM${s+5} ${y}H${51-s}L28 ${wa?28:22}Z`)
   break
  }
  case 'B':
   shape(`M0 0H${or?36:27}Q55 0 55 ${r}V${m-r}Q55 ${m-6} 46 ${m}Q56 ${m+6} 56 ${m+r}V${132-r}Q56 132 ${or?36:27} 132H0Z`)
   hole(t,m-1.5*t);hole(m+t/2,132-m-1.5*t);break
  case 'C':case 'G':{
   const k=hi||or?56:r+5
   shape(`M56 37H${56-s}Q${56-s} ${t} 28 ${t}Q${s} ${t} ${s} ${k}V${132-k}Q${s} ${132-t} 28 ${132-t}Q${56-s} ${132-t} ${56-s} 96`+
    (c==='C'?'H56':`V${m+t}H29V${m}H56V96`)+`Q56 132 28 132Q0 132 0 ${132-k}V${k}Q0 0 28 0Q56 0 56 37Z`)
   break
  }
  case 'D':
   shape(`M0 0H${tx?20:26}Q56 0 56 ${r+4}V${128-r}Q56 132 ${tx?20:26} 132H0Z`)
   hole(t,132-2*t);break
  case 'E':case 'F':
   shape(`M0 0H56V${t}H${s}V${m-t/2}H${old?44:49}V${m+t/2}H${s}`+(c==='E'?`V${132-t}H56V132`:'V132')+'H0Z')
   break
  case 'H':
   shape(`M0 0H${s}V${m-t/2}H${56-s}V0H56V132H${56-s}V${m+t/2}H${s}V132H0Z`);break
  case 'I':
   if(ca||old||wa)path.rect(28-s/2,0,s,132)
   else shape(`M5 0H51V${t}H${28+s/2}V${132-t}H51V132H5V${132-t}H${28-s/2}V${t}H5Z`)
   break
  case 'J':
   shape(`M56 0V100Q56 132 28 132Q0 132 0 99V89H${s}V99Q${s} ${132-t} 28 ${132-t}Q${56-s} ${132-t} ${56-s} 99`+
    (ny||az||tx?`V${t}H15V0Z`:'V0Z'));break
  case 'K':
   shape(`M0 0H${s}V${m-11}L${56-s} 0H56L${s+12} ${m-5}L56 132H${56-s}L${s+4} ${m+9}L${s} ${m+17}V132H0Z`);break
  case 'L':
   shape(`M0 0H${s}V${132-t}H56V132H0Z`);break
  case 'M':case 'W':{
   const v=wa?32:hi?37:old?44:52
   const w=Math.min(s,14)
   const legs=new Path2D(`M0 132V0H${w}L28 ${v}L${56-w} 0H56V132H${56-w}V${v+10}L31 ${v+44}H25L${w} ${v+10}V132Z`)
   path.addPath(legs,c==='W'?{d:-1,f:132}:{})
   break
  }
  case 'N':
   shape(`M0 132V0H${s}L${56-s} ${ca||hi?77:82}V0H56V132H${56-s}L${s} ${ca||hi?55:50}V132Z`);break
  case 'P':case 'R':{
   const b=m+9
   shape(`M0 0H29Q56 0 56 ${r}V${b-r}Q56 ${b-6} ${c==='P'?32:39} ${b}`+
    (c==='P'?'':`L56 132H${56-s}L${38-s} ${b}`)+`H${s}V132H0Z`)
   hole(t,b-2*t);break
  }
  case 'S':{
   const long=ca||ny||hi
   const l=ca?27:long?35:28, h=ca?104:long?98:104
   shape(`M56 ${l}H${56-s}Q${56-s} ${t} 28 ${t}Q${s} ${t} ${s} 31C${s} 49 56 76 56 ${h}Q56 132 28 132Q0 132 0 101H${s}Q${s} ${132-t} 28 ${132-t}Q${56-s} ${132-t} ${56-s} 101C${56-s} 81 0 55 0 ${l-2}Q0 0 28 0Q56 0 56 ${l}Z`)
   break
  }
  case 'T':
   shape(`M0 0H56V${t}H${28+s/2}V132H${28-s/2}V${t}H0Z`);break
  case 'U':
   shape(`M0 0H${s}V${132-a}Q${s} ${132-t} 28 ${132-t}Q${56-s} ${132-t} ${56-s} ${132-a}V0H56V${132-a}Q56 132 28 132Q0 132 0 ${132-a}Z`);break
  case 'V':
   shape(`M0 0H${s}L28 94L${56-s} 0H56L${28+s/2} 132H${28-s/2}Z`);break
  case 'X':
   shape(`M0 0H${s}L28 44L${56-s} 0H56L${28+s/2} ${m}L56 132H${56-s}L28 86L${s} 132H0L${28-s/2} ${m}Z`);break
  case 'Y':
   shape(`M0 0H${s}L28 52L${56-s} 0H56L${28+s/2} ${m+8}V132H${28-s/2}V${m+8}Z`);break
  case 'Z':
   shape(`M0 0H56V${t}L${s} ${132-t}H56V132H0V${132-t}L${56-s} ${t}H0Z`);break
  case '-':path.rect(5,66-t/2,46,t);break
  case '·':case '•':path.arc(28,66,c==='·'?8:11,0,Math.PI*2)
 }
 return path
}

function dieGlyph(id:string,c:string){
 const key=id+c
 let glyph=cache.get(key)
 if(!glyph){
  glyph=makeGlyph(id,c,dies[id])
  cache.set(key,glyph)
 }
 return glyph
}

// Coordinates relative to the centre of the gap. No separators are
// imposed on freeform text, only a space in a matching number group.
const dividers:Record<string,string>={
 'us-ny':'M-28 7L-23 3L-25 -3L-17 -4L-15 -2L-6 -5L-4 -10L-6 -11L1 -18L4 -17L12 -25L20 -25L22 -13L21 -10L23 -3L21 3L22 19L19 23L16 16L9 12L8 9L-28 9ZM18 24L26 20L33 19L26 23Z',
 'us-tx':'M-23 0H-10V-20H1V-13L4 -11L9 -11L10 -9L15 -10L17 -8L21 -9L22 -4L24 -1L24 7L17 10L12 15L12 23L14 26L6 24L1 18L-2 11L-6 9L-10 13L-17 10L-19 5Z',
 'us-nv':'M-14 -20H14V20L-14 -2Z'
}

const fonts:Record<PlateOptions['face'],string>={
 regional:'bold 100px Bahnschrift,Arial',
 road:'600 100px Bahnschrift,"Arial Narrow",Arial',
 block:'900 100px "Arial Black",Impact,Arial',
 mono:'bold 100px Consolas,"Courier New"',
 slab:'bold 100px Georgia,"Times New Roman"',
 race:'italic 900 100px Bahnschrift,"Arial Black",Arial'
}
export const sans='bold 100px Arial'
export const serif='bold 100px "Times New Roman"'
const fallback=',"Microsoft YaHei UI","Yu Gothic UI",sans-serif'

function shade(p:Pen,depth:number){
 const {a,b}=p.getTransform()
 const size=depth*Math.hypot(a,b)
 p.shadowOffsetX=.58*size;p.shadowOffsetY=1.25*size
 p.shadowBlur=1.65*size;p.shadowColor='#12151b7a'
}

type TextStyle={font?:string; track?:number; curve?:number; edge?:string; stroke?:number; shadow?:number}
// Fit measured ink rather than the declared em box. Curved words use a
// separate local tangent per letter so their baselines remain editable.
export function caption(p:Pen,value:string,x:number,y:number,w:number,h:number,color:string,style:TextStyle={}){
 if(!value.trim())return
 p.save()
 p.font=(style.font??sans)+fallback
 p.textAlign='left';p.textBaseline='alphabetic';p.lineJoin='round'
 const chars=Array.from(value)
 const metrics=chars.map(c=>p.measureText(c))
 const ascent=Math.max(...metrics.map(s=>s.actualBoundingBoxAscent))
 const descent=Math.max(...metrics.map(s=>s.actualBoundingBoxDescent))
 const widths=metrics.map(s=>s.width)
 const gap=style.track??0
 const total=widths.reduce((a,b)=>a+b,0)+gap*(chars.length-1)
 const sy=h/Math.max(1,ascent+descent)
 const sx=Math.min(sy*2.55,w/Math.max(1,total))
 let left=-total/2
 if(style.shadow)shade(p,style.shadow)
 p.fillStyle=color
 p.strokeStyle=style.edge??color
 p.lineWidth=(style.stroke??0)*2/Math.max(.01,sx)
 for(let i=0;i<chars.length;i++){
  const mid=(left+widths[i]/2)*sx
  const u=2*mid/w
  const curve=style.curve??0
  p.save()
  p.translate(x+mid,y+curve*u*u)
  if(curve)p.rotate(Math.atan(4*curve*u/w))
  p.scale(sx,sy)
  const dx=-widths[i]/2,dy=(ascent-descent)/2
  if(style.stroke)p.strokeText(chars[i],dx,dy)
  p.fillText(chars[i],dx,dy)
  p.restore()
  left+=widths[i]+gap
 }
 p.restore()
}

function print(p:Pen,path:Path2D,ink:string,flat:boolean,stroke:number,edge:string,shadow:number,round=0){
 p.lineJoin='round'
 if(!flat){
  // A narrow, unpainted bevel catches the light on a stamped plate.
  p.save()
  p.lineWidth=3.6+round
  p.translate(.85,1.25);p.strokeStyle='#1217263d';p.stroke(path)
  p.translate(-1.55,-2.65);p.strokeStyle='#ffffffb3';p.stroke(path)
  p.restore()
 }
 if(stroke){
  p.lineWidth=stroke*2+round;p.strokeStyle=edge;p.stroke(path)
 }
 if(shadow)shade(p,shadow)
 p.fillStyle=ink;p.fill(path,'evenodd')
 p.shadowColor='transparent'
 if(!flat){
  p.lineWidth=.9+round;p.strokeStyle=ink;p.stroke(path)
 }
}

// The 1963 header and FL slogan were themselves die-stamped.
export function pressedLabel(p:Pen,id:string,text:string,x:number,y:number,w:number,h:number,ink:string){
 if(!/^[A-Z ]+$/.test(text))return caption(p,text,x,y,w,h,ink)
 const chars=Array.from(text)
 const pitch=Math.min(w/(chars.length-.23),h*.82)
 const start=x-pitch*(chars.length-.23)/2
 const path=new Path2D()
 for(let i=0;i<chars.length;i++){
  const c=chars[i]
  if(c!==' ')path.addPath(dieGlyph(id,c),{a:pitch*.77/56,d:h/132,e:start+pitch*i,f:y-h/2})
 }
 p.save();print(p,path,ink,false,0,ink,.45);p.restore()
}

function row(p:Pen,o:PlateOptions,text:string,x:number,y:number,h:number,ratio=1){
 if(!text.trim())return
 const id=o.template,d=dies[id]
 // Older studio defaults split these unbroken series for readability.
 if((id==='us-ca'&&/^\d[A-Z]{3} \d{3}$/i.test(text))||
    ((id==='us-wa'||id==='us-az')&&/^[A-Z]{3} \d{4}$/i.test(text)))text=text.replace(' ','')
 const px=x+o.tx*600/512,py=y+o.ty*300/256
 const size=o.size/100
 const chars=Array.from(text)
 const pitch=(d.pitch+o.gap-4)*ratio
 const grouped=/^[A-Z0-9]{3} [A-Z0-9]{3,4}$/i.test(text)
 const space=(grouped?Math.max(1,d.space):24)*ratio
 const width=d.width*ratio
 const max=(o.layout==='jdm'?400:id==='us-az'&&o.decoration?471:546)-2*o.stroke
 if(o.face!=='regional'||!/^[A-Za-z0-9 ·•-]+$/.test(text)){
  caption(p,text,px,py,Math.min(max,chars.length*pitch*size),h*size,o.ink,{
   font:fonts[o.face],track:o.gap,stroke:o.stroke,edge:o.strokeInk,shadow:o.shadow
  })
  return
 }
 let total=0
 const positions=chars.map(c=>{
  const x=total
  total+=c===' '?space:pitch
  return x
 })
 total-=pitch-width
 const sx=Math.min(size,max/Math.max(1,total)),sy=Math.min(size,sx*1.5)
 const divider=o.decoration&&o.layout==='regular'&&grouped&&dividers[id]
 const path=new Path2D()
 for(let i=0;i<chars.length;i++){
  const c=chars[i].toUpperCase(),at=positions[i]-total/2
  if(c===' '){
   if(divider)path.addPath(new Path2D(divider),{e:at+(space-pitch+width)/2})
  }else path.addPath(dieGlyph(id,c),{e:at,f:-h/2,a:width/56,d:h/132})
 }
 p.save();p.translate(px,py);p.scale(sx,sy)
 print(p,path,o.ink,!!d.flat,o.stroke,o.strokeInk,o.shadow,id==='us-black'?2.2:id==='us-ca'||id==='us-wa'?1.3:0)
 p.restore()
}

export function drawSerial(p:Pen,o:PlateOptions){
 if(!o.showNumber)return
 const d=dies[o.template]
 if(o.layout==='split'){
  // Leave room for California's low script descender and Florida's tall slogan.
  const ca=o.template==='us-ca',y=ca?142:o.template==='us-wa'?130:120,h=ca?52:58
  row(p,o,o.number,300,y,h,.76)
  row(p,o,o.line2,300,y+68,h,.76)
 }else if(o.layout==='cn'){
  // Protect the tall desert silhouette and the skyline at the lower edge.
  if(o.template==='us-az'&&o.decoration)row(p,o,o.number,324,134,164)
  else if(o.template==='us-ny'&&o.decoration)row(p,o,o.number,300,145,166)
  else row(p,o,o.number,300,150,190)
 }else if(o.layout==='jdm'){
  const az=o.template==='us-az'&&o.decoration
  caption(p,o.kana,az?116:73,161,65,62,o.ink)
  row(p,o,o.number,az?365:346,158,112,.8)
 }else row(p,o,o.number,d.x,d.y,d.height)
}
