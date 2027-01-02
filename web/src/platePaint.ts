// 512 × 256 and 1024 × 256 plate art. The compositor is shared by editing, staging and pack
// previews. Fonts are resolved on the local machine, never embedded in a pack.
import {drawCN} from './plateCN'
import {drawJP} from './plateJP'
import {drawUS} from './plateUS'
import {platePlacement,plateSize} from './plateFit'
import {canvas,ctx} from './dashboard'
import {expandPlate,getTemplate,type PlateRecipe,type PlateOptions} from './plateTemplates'

type Pen=CanvasRenderingContext2D
type Point=[number,number]
function line(p:Pen, points:Point[], color:string, weight:number) {
 p.beginPath()
 points.forEach(([x,y],i)=>i?p.lineTo(x,y):p.moveTo(x,y))
 p.strokeStyle=color;p.lineWidth=weight;p.stroke()
}
function shape(p:Pen, points:Point[], color:string) {
 p.beginPath()
 points.forEach(([x,y],i)=>i?p.lineTo(x,y):p.moveTo(x,y))
 p.closePath();p.fillStyle=color;p.fill()
}
function disc(p:Pen,x:number,y:number,r:number,color:string) {
 p.beginPath();p.arc(x,y,r,0,Math.PI*2);p.fillStyle=color;p.fill()
}
function rect(p:Pen,x:number,y:number,w:number,h:number,color:string) {
 p.fillStyle=color;p.fillRect(x,y,w,h)
}
function gradient(p:Pen,x:number,y:number,a:string,b:string){
 const g=p.createLinearGradient(0,x,0,y)
 g.addColorStop(0,a);g.addColorStop(1,b);p.fillStyle=g;p.fillRect(0,0,512,256)
}
function star(p:Pen,x:number,y:number,r:number,color:string) {
 const points:Point[]=[]
 for(let n=0;n<10;n++){
  const a=n*Math.PI/5,radius=n%2===0?r:r*.4
  points.push([x+Math.sin(a)*radius,y-Math.cos(a)*radius])
 }
 shape(p,points,color)
}
function skyline(p:Pen,y:number,color:string,windows:string,seed:number){
 let x=-7
 for(let n=0;x<522;n++){
  const w=11+Math.floor((Math.sin(seed+n)+1)*9)
  const h=10+Math.floor((Math.cos(seed+n*2.7)+1)*18)+(n%6===0?17:0)
  rect(p,x,y-h,w,h,color)
  if(n%3===0)rect(p,x+w*.29,y-h-13,2,16,color)
  for(let j=1;j*10<h-2;j++){
   for(let k=0;k*7<w-7;k++){
    if((n*j+k)%3!==1)rect(p,x+4+k*7,y-h+j*10,3,4,windows)
   }
  }
  x+=w+1
 }
}
function palm(p:Pen,x:number,y:number,h:number,color:string){
 p.save();p.translate(x,y-h);p.scale(h/100,h/100)
 p.fillStyle=color;p.beginPath()
 p.moveTo(0,0);p.quadraticCurveTo(-2,66,25,100);p.lineTo(12,100);p.quadraticCurveTo(-10,50,-3,0);p.fill()
 for(const a of [-2.75,-2.1,-1.4,-.6,.18,.88]){
  p.save();p.rotate(a);p.beginPath();p.moveTo(0,0);p.quadraticCurveTo(18,-18,48,3)
  p.quadraticCurveTo(20,-6,6,5);p.fill();p.restore()
 }
 p.restore()
}
function fir(p:Pen,x:number,y:number,h:number,color:string) {
 rect(p,x-2,y-h,4,h,color)
 for(let k=0;k<3;k++){
  const w=h*(.14+k*.05),z=y-h+k*h*.24
  shape(p,[[x-w,z+h*.44],[x,z],[x+w,z+h*.44]],color)
 }
}

function scenery(p:Pen,o:PlateOptions){
 const {motif:m}=getTemplate(o.template)
 const {paper:a,ink:b,accent:c,trim:d}=o
 p.save()
 if(m==='mint'||m==='amber'){
  if(m==='amber'){rect(p,0,0,169,256,c)}
  else gradient(p,18,240,'#FFFFFF',a)
  p.globalAlpha=.28
  for(let n=0;n<82;n++){
   const i=n*3.2
   p.beginPath();p.moveTo(0,i);p.bezierCurveTo(180,i-50,330,i+70,516,i-10)
   p.lineWidth=.55;p.strokeStyle=m==='amber'?b:c;p.stroke()
  }
 }else if(m==='retro'||m==='star'||m==='minimal'){
  if(m==='star'){
   for(const x of [126,386])star(p,x,46,13,c)
   rect(p,25,67,231,3,c);rect(p,256,67,231,3,'#BC2C41')
  }else if(m==='retro'){
   for(const i of [0,1]){line(p,[[60,43+i*6],[126,43+i*6]],c,2);line(p,[[386,43+i*6],[452,43+i*6]],c,2)}
  }else{
   for(const i of [0,1])line(p,[[35,69+i*127],[477,69+i*127]],b,1.5)
  }
 }else if(m==='rainbow'){
  p.globalAlpha=.70
  for(const [i,color] of ['#F14646','#FD933D','#F7DA43','#77CA70','#4D93D7','#8B68C9'].entries()){
   p.beginPath();p.arc(256,325,249-i*10,Math.PI,Math.PI*2);p.lineWidth=10;p.strokeStyle=color;p.stroke()
  }
 }else if(m==='bridge'||m==='brick'||m==='lake'){
  p.globalAlpha=.24
  skyline(p,205,d,c,m.length)
  p.globalAlpha=.28
  if(m==='bridge'){
   for(const x of [99,413]){
    rect(p,x-5,119,10,93,c);rect(p,x-11,116,22,7,c)
   }
   for(let n=0;n<10;n++){
    const z=99+n*31.4,y=122+Math.sin(n*Math.PI/10)*52
    rect(p,z,y,2,190-y,c);line(p,[[z,y],[z+31.4,122+Math.sin((n+1)*Math.PI/10)*52]],c,3)
   }
   rect(p,0,190,512,6,c)
  }else if(m==='brick'){
   for(let i=0;i<6;i++)for(let x=-26;x<512;x+=52)rect(p,x+(i%2)*26,189+i*11,50,9,c)
  }else{
   for(let n=0;n<7;n++)line(p,[[0,206+n*5],[100+n*8,206+n*5],[174,209+n*5],[290,205+n*5],[520,208+n*5]],d,2)
  }
 }else if(['night','bay','lights','neon','matrix'].includes(m)){
  p.globalAlpha=.5
  gradient(p,35,225,a,d)
  p.globalAlpha=.8
  if(m!=='matrix'){
   disc(p,m==='night'?97:392,148,63,c)
   for(let n=0;n<9;n++)rect(p,315,110+n*12,157,2+n*.8,d)
   if(m==='night')skyline(p,218,d,c,6)
   skyline(p,209,a,c,m.length*7)
  }else{
   for(let i=-10;i<11;i++)line(p,[[256+i*12,63],[256+i*50,255]],d,1)
   for(let i=0;i<11;i++)rect(p,0,63+i*i*2,512,1,d)
  }
 }else if(['grid','rally'].includes(m)){
  p.globalAlpha=.87
  if(m==='rally'){
   for(let i=0;i<3;i++){
    const x=67+24*i
    shape(p,[[x,256],[x+88,0],[x+108,0],[x+20,256]],i===2?d:c)
   }
   rect(p,74,28,364,42,a)
  }else{
   for(let y=0;y<256;y+=18)for(let x=0;x<512;x+=18){
    if((x<70||x>429)&&(x+y)%36===0)rect(p,x,y,18,18,c)
   }
   line(p,[[110,70],[404,70]],c,2)
  }
 }else if(['west','palm','fruit','ocean','shore'].includes(m)){
  const sun=m==='west'?'#F69445':c
  p.globalAlpha=m==='west' ? .23 : m==='shore'||m==='fruit' ? .36 : .85
  disc(p,m==='fruit'?254:399,m==='fruit'?132:106,m==='fruit'?58:42,sun)
  if(m==='fruit'){
   p.beginPath();p.ellipse(280,71,27,10,-.55,0,Math.PI*2);p.fillStyle=d;p.fill()
   p.beginPath();p.ellipse(239,71,23,8,.55,0,Math.PI*2);p.fill()
  }else{
   for(let i=0;i<6;i++){
    const y=140+i*13
    p.beginPath();p.moveTo(-4,y)
    p.bezierCurveTo(132,y-39,355,y+63,516,y-10)
    p.lineWidth=6+i*.4;p.strokeStyle=i%2?d:c;p.stroke()
   }
   if(m==='ocean'){
    shape(p,[[0,170],[0,111],[90,75],[155,116],[225,89],[310,129],[470,124],[512,90],[512,175]],d)
   }else if(m==='west'||m==='palm'){
    palm(p,66,194,91,b);palm(p,112,220,82,b);palm(p,460,204,82,b)
   }
  }
 }else if(m!=='plain'){
  const high=m==='snow'||m==='fuji'||m==='fir'
  p.globalAlpha=high ? .32 : .62
  if(!high)disc(p,108,128,50,m==='red'?d:'#FF9C50')
  shape(p,[[0,181],[85,130],[113,147],[234,75],[273,75],[368,143],[430,117],[512,160],[512,221],[0,221]],c)
  if(high)shape(p,[[163,118],[234,75],[273,75],[343,126],[292,110],[270,123],[240,105],[223,121],[210,109]],'#FFFFFF')
  shape(p,[[0,215],[0,142],[100,181],[231,146],[286,159],[415,123],[512,156],[512,225]],d)
  if(m==='fir'||m==='snow')for(let i=0;i<17;i++)fir(p,6+i*32,220,i===8?132:25+Math.sin(i)*18,b)
  if(m==='cactus'||m==='desert'){
   for(const x of [55,443]){
    line(p,[[x,208],[x,131]],b,8);line(p,[[x-14,144],[x-14,164],[x,164],[x+14,164],[x+14,150]],b,6)
   }
  }
 }
 if(m!=='plain'&&m!=='mint'&&m!=='amber'&&m!=='retro'&&m!=='minimal'){
  const soft=['matrix','ocean','ridge','canyon','rally','grid','neon','lights','palm','night','bay','red'].includes(m)
  p.globalAlpha=soft ? .78 : .46
  p.beginPath();p.roundRect(22,77,468,111,8);p.fillStyle=a;p.fill()
  if(o.footer&&o.layout!=='jdm'&&o.layout!=='cn'){p.globalAlpha=.62;rect(p,114,197,284,38,a)}
 }
 p.restore()
}

function photo(p:Pen,o:PlateOptions,art:HTMLImageElement,width:number,height=256){
 const scale=(o.fit==='contain'?Math.min:Math.max)(width/art.width,height/art.height)
 const w=(o.fit==='stretch'?width:scale*art.width)*o.zoom/100
 const h=(o.fit==='stretch'?height:scale*art.height)*o.zoom/100
 p.save()
 p.translate(width*(.5+o.x/100),height*(.5+o.y/100))
 p.rotate(o.angle*Math.PI/180)
 p.scale(o.flipX?-1:1,o.flipY?-1:1)
 p.globalAlpha=o.imageOpacity/100
 if(o.brightness!==100||o.contrast!==100||o.saturation!==100)
  p.filter='brightness('+o.brightness+'%) contrast('+o.contrast+'%) saturate('+o.saturation+'%)'
 p.drawImage(art,-w/2,-h/2,w,h)
 p.restore()
}

function frame(p:Pen,o:PlateOptions,factor:number){
 if(o.border!=='off'){
  for(const inset of o.border==='double'?[13,21]:[14]){
   p.beginPath()
   if(o.border==='cut'){
    const m=inset,r=22
    p.moveTo(m+r,m);p.lineTo(512-m,m)
    p.lineTo(512-m,256-m-r);p.lineTo(512-m-r,256-m)
    p.lineTo(m,256-m);p.lineTo(m,m+r);p.closePath()
   }else p.roundRect(inset,inset,512-inset*2,256-inset*2,26-inset*.7)
   p.strokeStyle=o.trim;p.lineWidth=inset===21?1.5:5;p.stroke()
  }
 }
 if(o.fasteners)for(const x of [45,467])for(const y of [42,214]){
  p.save();p.translate(x,y);p.scale(1/factor,1);p.translate(-x,-y)
  disc(p,x,y+1,8,'#0006')
  disc(p,x,y,7,'#CAD0D2')
  disc(p,x,y-1,5,'#6C7579')
  line(p,[[x-3,y+2],[x+3,y-3]],'#283437',2)
  p.restore()
 }
}
const common='"Microsoft YaHei UI","Yu Gothic UI","Meiryo",sans-serif'
const faces:Record<PlateOptions['face'],string>={
 regional:'600 100px Bahnschrift,"Arial Narrow",'+common,
 road:'650 100px Bahnschrift,"Arial Narrow",'+common,
 block:'900 100px "Arial Black",Impact,'+common,
 mono:'700 100px Consolas,"Courier New",'+common,
 slab:'700 100px Georgia,"Times New Roman",'+common,
 race:'italic 800 100px Bahnschrift,"Arial Black",'+common
}
function lettering(p:Pen,value:string,x:number,y:number,w:number,h:number,color:string,font:string,gap=0,o?:PlateOptions){
 if(!value.trim())return
 p.save();p.translate(x,y)
 p.font=font;p.textAlign='left';p.textBaseline='alphabetic';p.lineJoin='round'
 const chars=Array.from(value),stats=chars.map(c=>p.measureText(c))
 let left=Infinity,right=-Infinity,ascent=0,descent=0,offset=0
 const steps=stats.map(m=>{
  const at=offset
  left=Math.min(left,at-m.actualBoundingBoxLeft)
  right=Math.max(right,at+m.actualBoundingBoxRight)
  ascent=Math.max(ascent,m.actualBoundingBoxAscent)
  descent=Math.max(descent,m.actualBoundingBoxDescent)
  offset+=m.width+gap
  return at
 })
 // Respect custom scale until the glyphs touch the safe area. Preserve the
 // condensed plate character and avoid thinning a short number.
 const size=(o?.size??100)/100
 const sy=h*size/Math.max(1,ascent+descent)
 const sx=Math.min(sy*(o?.face==='block' ? .75 : o?.face==='mono' ? .85 : .94),w/Math.max(1,right-left))
 p.scale(sx,Math.min(sy,sx*2.15))
 p.translate(-(left+right)/2,(ascent-descent)/2)
 p.fillStyle=color
 if(o?.shadow){
  p.shadowBlur=o.shadow*1.5;p.shadowColor='#0009';p.shadowOffsetX=o.shadow*.5;p.shadowOffsetY=o.shadow*1.2
 }
 if(o?.stroke){
  p.strokeStyle=o.strokeInk;p.lineWidth=o.stroke*2
  chars.forEach((c,i)=>p.strokeText(c,steps[i],0))
 }
 chars.forEach((c,i)=>p.fillText(c,steps[i],0))
 p.restore()
}
function labels(p:Pen,o:PlateOptions,factor:number){
 const regular=o.layout==='regular'
 const title=['us-ca','us-or','city-ventura','city-palm'].includes(o.template)
 const heading=title?'italic 700 100px "Segoe Script",Georgia,'+common:faces.road
 if(o.layout!=='cn'){
  if(o.layout==='jdm'){
   lettering(p,o.header+'  '+o.series,256*factor,60,353*factor,42,o.ink,faces.road,10)
  }else{
   const headWidth=o.template==='us-tx'?220:o.template==='us-black'?240:376
   lettering(p,o.header,256*factor,48,headWidth*factor,32,o.template==='us-fl'?o.trim:o.accent,heading,title?-4:3)
   lettering(p,o.footer,256*factor,212,361*factor,17,o.ink,faces.road,6)
  }
 }
 if(!o.showNumber)return
 const text=(value:string,x:number,y:number,w:number,h:number)=>
  lettering(p,value,(x+o.tx)*factor,y+o.ty,w*factor,h,o.ink,faces[o.face],o.gap,o)
 if(o.layout==='jdm'){
  lettering(p,o.kana,factor===2?190:75,147,63,43,o.ink,faces.road)
  text(o.number,284,149,factor===2?328:347,95)
 }else if(o.layout==='split'){
  text(o.number,256,100,431,51)
  text(o.line2,256,161,431,51)
 }else text(o.number,256,regular?132:128,435,regular?88:110)
}

function mountedPlate(o:PlateOptions,art:HTMLImageElement|undefined,key:string){
 const width=key==='p1'?512:1024
 const layer=canvas(width*3,768),p=ctx(layer)
 const [w,h]=plateSize(o.template)
 const at=platePlacement(o,key)
 p.scale(3,3)
 // The game's plate shader can display white for a transparent BC1 block.
 // Keep the whole mount opaque, with only a subdued top and bottom bevel.
 const backing=o.backing??'#1B1E23'
 rect(p,0,0,width,256,backing)
 const shade=p.createLinearGradient(0,0,0,256)
 shade.addColorStop(0,'#0007');shade.addColorStop(.054,'#FFFFFF09')
 shade.addColorStop(.30,'#FFFFFF03');shade.addColorStop(.94,'#0002');shade.addColorStop(1,'#0008')
 p.fillStyle=shade;p.fillRect(0,0,width,256)
 p.translate(at.x,at.y);p.scale(at.w/w,at.h/h)
 const drawPhoto=()=>{if(art&&!o.off)photo(p,o,art,w,h)}
 const layout=getTemplate(o.template).defaults.layout??'regular'
 if(art&&!o.off&&o.imageOnly){
  p.beginPath();p.rect(0,0,w,h);p.clip()
  rect(p,0,0,w,h,o.paper);drawPhoto()
 }else if(o.template.startsWith('us-'))drawUS(p,o,drawPhoto)
 else {
  const customLabels=layout===o.layout?undefined:()=>{
   p.save();p.scale(w/512,h/256);labels(p,o,1);p.restore()
  }
  if(o.template.startsWith('cn-'))drawCN(p,o,drawPhoto,customLabels)
  else drawJP(p,o,drawPhoto,customLabels)
 }
 const out=canvas(width,256),g=ctx(out)
 g.imageSmoothingEnabled=true;g.imageSmoothingQuality='high'
 g.drawImage(layer,0,0,width,256)
 return out
}

export function renderPlate(recipe:PlateRecipe,art?:HTMLImageElement,preview=false,wide=false,key=wide?'p2':'p1'){
 const o=expandPlate(recipe)
 if(o.mount)return mountedPlate(o,art,key)
 const w=wide?1024:512,k=wide?2:1,scale=preview?1:2
 const layer=canvas(w*scale,256*scale),p=ctx(layer)
 p.scale(scale,scale)
 rect(p,0,0,w,256,o.paper)
 p.save()
 const raw=art&&!o.off&&o.imageOnly
 if(o.decoration&&!raw){
  p.scale(k,1)
  scenery(p,o)
 }
 p.restore()
 if(art&&!o.off)photo(p,o,art,w)
 if(!raw){
  p.save();p.scale(k,1);frame(p,o,k);p.restore()
  labels(p,o,k)
 }
 if(preview)return layer
 const out=canvas(w,256)
 ctx(out).drawImage(layer,0,0,w,256)
 return out
}
