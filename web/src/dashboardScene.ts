import {digitCenters,clamp,canvas,ctx,type Images,type HudStyles,type Simulation,type Surface} from './dashboard'
import {dials,visual} from './dashboardPaint'
import {gearText,odometerText,paintReadout,type FontBook} from './dashboardFonts'

export function speedColour(speed:number,top:number,team:string,style?:HudStyles[string]){
 if(speed<top)return style?.color??'#FFFFFF'
 const alert=style?.overspeed
 return alert&&alert!=='stock'?alert:team
}

export type View='studio'|'day'|'night'|'custom'
export type Layout={x:number,y:number,scale:number,scene?:[number,number,number,number]}
export type Rect=[number,number,number,number]
// The 1280x720 layout places the plate at (1123,513), top-centred,
// and samples 648x468 pixels. Only its 612x464 safe regions are editable.
const unitX=648/194,unitY=468/140
function layoutRect(x:number,y:number,w:number,h:number,centred=false):Rect {
 return [(x-1123-(centred?w/2:0))*unitX+324,(y-513-(centred?h/2:0))*unitY,w*unitX,h*unitY]
}
const rects:Record<string,Rect>={
 healthBase:layoutRect(1196,578,45,122,true),health:layoutRect(1200,580,52,111,true),
 boost:layoutRect(1053,579,58,115,true),redline:layoutRect(1123,511,115,118),
 bottle:layoutRect(1043,637,29,29),wrench:layoutRect(1184,655,32,32,true),
 needle:[-2*unitX,-80*unitY,4*unitX,80*unitY]
}
const cx=322,cy=290,needleX=324,needleY=(598-513)*unitY
export const degree=(n:number)=>n*Math.PI/180
export const tachAngle=(rpm:number)=>degree(-112.3+237.1*clamp(rpm,0,9500)/9500)
export const redlineAngle=(rpm:number)=>degree(112.3*(clamp(rpm,4500,9000)-4500)/4500)
export const barAngle=(fill:number)=>degree(66.1+79.1*clamp(fill,0,1))

export function dimensions(w:number,h:number,ratio:number,zoom:number,panX:number,panY:number):Layout{
 const a=w/h
 if(ratio===0){
   const scale=Math.min(w/720,h/580)*zoom
   return {scale,x:w/2-cx*scale+panX,y:h/2-255*scale+panY}
 }
 const width=(a>ratio?h*ratio:w)*zoom,height=width/ratio
 const sx=(w-width)/2+panX,sy=(h-height)/2+panY
 const scale=height/(720*unitX)
 return {scale,x:sx+width-157*height/720-324*scale,y:sy+513*height/720,scene:[sx,sy,width,height]}
}
export function artMovement(id:string,rpm:number,dx:number,dy:number):[number,number]{
 // Invert the preview transform before changing the artwork's local offset.
 const [, ,width,height]=rects[id]||[0,0,612,464]
 const angle=id==='needle'?tachAngle(rpm):0
 const cos=Math.cos(angle),sin=Math.sin(angle)
 return [(dx*cos+dy*sin)*100/width,(dy*cos-dx*sin)*100/height]
}
export function partAt(x:number,y:number,rpm:number,masks:Images,readouts=false){
 // x and y are local to the unscaled face. Narrow lines receive a slightly
 // enlarged hit area. The editing clips are never enlarged.
 const sx=x-cx,sy=y-cy
 const radius=Math.hypot(sx,sy),angle=Math.atan2(sx,-sy)
 if(readouts&&x>=224&&x<=420){
   if(y>=151&&y<=210&&x>295&&x<354)return 'gear'
   if(y>=246&&y<=332)return 'speed'
   if(y>=364&&y<=409)return 'odo'
 }
 if(radius>155&&radius<266&&Math.abs(angle-tachAngle(rpm))*radius<16)return 'needle'
 if(y>=412&&y<518&&x>45&&x<170)return 'bottle'
 if(y>=412&&y<535&&x>457&&x<595)return 'wrench'
 if(radius>293&&radius<336&&y>13&&y<422)return x<cx?'boost':'health'
 if(x>=0&&y>=0&&x<612&&y<464){
   for(const id of ['ticks','panels','numbers','inner','outer']){
     if(masks[id]&&alphaAt(masks[id],x,y))return id
   }
 }
 if(digitCenters.some(([u,v])=>Math.abs(x-u)<21&&Math.abs(y-v)<18))return 'numbers'
 if(x>=184&&x<461&&y>=221&&y<358||x>=273&&x<370&&y>=141&&y<220)return 'panels'
 if(radius>265&&radius<293&&Math.abs(angle)<2.02)return 'outer'
 if(radius>154&&radius<183)return 'inner'
 if(radius>180&&radius<266&&Math.abs(angle)<2.03){
   if(Math.abs((angle/degree(1)+112)/(224/9)-Math.round((angle/degree(1)+112)/(224/9)))<.10)return 'ticks'
   if(angle>degree(69))return 'redline'
 }
 if(x<0||y<0||x>=612||y>=464)return ''
 return masks.face?alphaAt(masks.face,x,y)?'face':'':radius<289?'face':''
}
const channels=new WeakMap<Surface,Uint8ClampedArray>()
function alphaAt(im:Surface,x:number,y:number){
 let data=channels.get(im)
 if(!data){
   const p=ctx(canvas(im.width,im.height))
   p.drawImage(im,0,0)
   data=p.getImageData(0,0,im.width,im.height).data;channels.set(im,data)
 }
 return data[(Math.floor(y)*im.width+Math.floor(x))*4+3]
}
// Resolve disjoint pixel masks before resampling the plate. Scaling them
// separately would leave visible seams at the boundaries.
const plates=new WeakMap<Images,HTMLCanvasElement>()
function plate(parts:Images){
 let c=plates.get(parts)
 if(!c){
   c=canvas(612,464)
   const p=ctx(c)
   for(const id of dials)if(parts[id])p.drawImage(parts[id],0,0)
   plates.set(parts,c)
 }
 return c
}
export function drawGauge(p:CanvasRenderingContext2D,parts:Images,s:Simulation,styles:HudStyles={},fonts?:FontBook){
 p.save()
 if(parts.healthBase)p.drawImage(parts.healthBase,...rects.healthBase)
 const bar=(id:string,color:string,amount:number)=>{
  if(!parts[id]||amount<=0)return
  const [x,y,w,h]=rects[id]
  p.save()
  if(id==='redline'){
    p.beginPath()
    p.moveTo(cx,cy);p.arc(cx,cy,350,redlineAngle(s.maxRpm)-Math.PI/2,degree(22.3));p.closePath();p.clip()
    p.globalAlpha=s.rpm>=s.maxRpm?.88:.62
  }else if(id==='boost'||id==='health'){
    const sign=id==='boost'?1:-1
    p.beginPath();p.moveTo(cx,cy)
    p.arc(cx,cy,390,Math.PI/2+sign*barAngle(0),Math.PI/2+sign*barAngle(amount),sign<0)
    p.closePath();p.clip()
  }
  p.drawImage(visual(id,parts[id],color),x,y,w,h)
  p.restore()
 }
 const red='#ED311C',blue='#B2FDFF',team=s.cop?'#33BBFF':red
 // Above the driving scene but below the plate. An opaque background
 // obscures this sector in game, including at the upper end of the dial.
 bar('redline',team,1)
 p.drawImage(plate(parts),0,0)
 bar('boost',blue,s.nos/100)
 bar('health',red,s.damage?.27:1)
 bar('bottle',styles.bottle?.tint==='off'?'#FFFFFF':s.nos>0?blue:'#648292',1)
 bar('wrench',styles.wrench?.tint==='off'?'#FFFFFF':s.damage?'#FF2418':red,1)
 // The local layout centres speed in an 88-unit box ending at x=1165.
 // These are top anchors, so font bearing and size affect the baseline.
 function text(key:string,value:string,x:number,y:number,w:number,h:number,font:string,color:string){
   const style=styles[key],ratio=(style?.size??100)/100
   if(fonts){
     const top=key==='gear'?560:key==='odo'?624:588
     p.save()
     p.globalAlpha=(style?.opacity??100)/100
     p.translate(324+((style?.x??0)+(key==='speed'?-2:0))*unitX,(top-513+(style?.y??0))*unitY)
     p.scale(unitX,unitY)
     const painted=paintReadout(p,fonts,key,style?.font,value,color,ratio)
     p.restore()
     if(painted)return
   }
   // Approximate only unavailable local faces. This is labelled in the picker.
   x+=(style?.x??0)*unitX;y+=(style?.y??0)*unitY;w*=ratio;h*=ratio
   if(style?.font==='alternate'){
    const bold=key==='gear'
    font=font.replace(/^\d+/,bold?'600':'400')
    w*=bold?1.25:.96;h*=bold?1.15:.87;y+=bold?-4:6
   }
   p.save();p.globalAlpha=(style?.opacity??100)/100;p.font=font;p.textAlign='left';p.textBaseline='alphabetic'
   const m=p.measureText(value)
   const width=m.actualBoundingBoxRight+m.actualBoundingBoxLeft
   const height=m.actualBoundingBoxAscent+m.actualBoundingBoxDescent
   p.translate(x,y);p.scale(w/Math.max(1,width),h/Math.max(1,height))
   p.fillStyle=color
   p.fillText(value,m.actualBoundingBoxLeft-width/2,m.actualBoundingBoxAscent-height/2)
   p.restore()
 }
 const speed=String(Math.round(s.speed))
 const gear=gearText(s.speed,s.gear)
 const chosen=styles.gear?.palette
 text('gear',gear,324,182,gear==='1'?14:28,34,'400 52px Bahnschrift, "Segoe UI", sans-serif',chosen&&chosen!=='stock'?chosen:team)
 text('speed',speed,318,290,speed==='1'?44:73*speed.length-8,80,'600 108px Bahnschrift, "Segoe UI", sans-serif',speedColour(s.speed,s.top,team,styles.speed))
 const odo=odometerText(fonts?.locale)
 text('odo',odo,323,386,Math.round(179*odo.length/8),30,'500 42px Bahnschrift, "Segoe UI", sans-serif',styles.odo?.color??'#979797')
 if(parts.needle){
   p.translate(needleX,needleY);p.rotate(tachAngle(s.rpm))
   p.drawImage(visual('needle',parts.needle,styles.needle?.tint==='off'?'#FFFFFF':team),...rects.needle)
 }
 p.restore()
}
export function selection(p:CanvasRenderingContext2D,selected:string,s:Simulation,scale:number){
 p.save();p.strokeStyle='#ffac61';p.lineWidth=1.35/scale;p.setLineDash([4/scale,4/scale]);p.beginPath()
 if(selected==='speed')p.roundRect(187,230,270,122,16)
 else if(selected==='gear')p.roundRect(277,140,95,81,12)
 else if(selected==='odo')p.roundRect(210,360,225,52,10)
 else if(selected==='panels'){
  p.roundRect(177,215,290,151,17);p.roundRect(269,136,107,91,15)
 }else if(selected==='numbers'){
  for(const [x,y] of digitCenters)p.roundRect(x-21,y-18,42,36,6)
 }else if(['face','outer','inner','ticks'].includes(selected)){
  if(selected==='inner')p.arc(cx,cy,185,0,2*Math.PI)
  else {
   p.arc(cx,cy,selected==='face'?295:selected==='outer'?287:252,degree(-203),degree(23))
   if(selected==='face'){p.lineTo(455,409);p.arc(cx,cy,181,degree(41),degree(139));p.closePath()}
  }
 }else if(selected==='needle'){
  p.translate(needleX,needleY);p.rotate(tachAngle(s.rpm));p.roundRect(-15,-271,30,274,7)
 }else if(selected==='redline'){
  const angle=redlineAngle(s.maxRpm)-Math.PI/2
  p.arc(cx,cy,275,angle,degree(22.3));p.arc(cx,cy,171,degree(22.3),angle,true);p.closePath()
 }else if(['health','healthBase','boost'].includes(selected)){
  const left=selected==='boost'
  p.arc(cx,cy,330,degree(left?-204:-55),degree(left?-125:24))
  p.arc(cx,cy,294,degree(left?-125:24),degree(left?-204:-55),true);p.closePath()
 }else if(rects[selected])p.roundRect(...rects[selected],7)
 p.stroke();p.restore()
}

// Self-contained, illustrative road scenes. They provide light and dark
// contrast references and never become a layer of the exported texture.
export function road(view:'day'|'night',aspect:number){
 const out=canvas(Math.round(720*aspect),720),p=ctx(out)
 const night=view==='night',w=out.width,h=720,X=w*.46
 function path(points:number[][],color:string){
   p.beginPath();for(const [x,y] of points)p.lineTo(x,y)
   p.closePath();p.fillStyle=color;p.fill()
 }
 const sky=p.createLinearGradient(0,0,0,388)
 sky.addColorStop(0,night?'#07112A':'#568AB6')
 sky.addColorStop(.8,night?'#42647E':'#DEC5A3')
 sky.addColorStop(1,night?'#B98273':'#FFEBD0')
 p.fillStyle=sky;p.fillRect(0,0,w,h)
 const sun=p.createRadialGradient(X,290,5,X,290,300)
 sun.addColorStop(0,night?'#df8f7e33':'#fff5dff0')
 sun.addColorStop(1,'#ffeec000')
 p.fillStyle=sun;p.fillRect(0,0,w,600)
 if(!night){p.fillStyle='#fff8dc';p.beginPath();p.arc(X,280,29,0,2*Math.PI);p.fill()}
 for(let j=0;j<3;j++){
   const ridge=[[0,380]]
   for(let i=0;i<=w+8;i+=8){
    const edge=Math.abs(i/w-.47)*2
    const offset=Math.sin(i/45+j*4)*14+Math.sin(i/116+j)*28+Math.sin(i*.105)*4+Math.sin(i*.89)*2
    ridge.push([i,325+j*19-edge*(140+offset-j*28)+offset])
   }
   ridge.push([w,450],[0,450])
   path(ridge,(night?['#273E57','#192A3B','#121F2C']:['#A6A6A3','#7C898D','#4F636B'])[j])
 }
 p.fillStyle=night?'#131F2D':'#9E8C68';p.fillRect(0,375,w,h-375)
 path([[X-8,371],[X+8,371],[w*1.35,h],[-w*.35,h]],night?'#172433':'#787471')
 for(const dir of [-1,1]){
  const boundary=X+dir*1.22*720
  path([[X,371],[boundary,720],[boundary+dir*43,720]],night?'#384553':'#E2DDD2')
  for(let i=0;i<17;i++){
    const under=(12/Math.max(1,i+6))**2
    const top=under*.80
    function line(k:number,d:number){return [X+dir*k*(172+d),371+346*k]}
    path([line(top,0),line(top,21),line(under,21),line(under,0)],night?'#536071':'#DED9D0')
    const x=X+dir*(12+under*940),y=371+under*344
    p.fillStyle=night?'#263D4D':'#DFD6C6';p.fillRect(x,y-under*500,6*under,under*500)
    p.fillRect(x-(dir>0?95*under:0),y-under*500,100*under,6*under)
    if(night){
      const lamp=p.createRadialGradient(x-dir*95*under,y-under*500,.1,x-dir*95*under,y-under*500,65*under)
      lamp.addColorStop(0,'#ffedd6');lamp.addColorStop(.1,'#f6b884');lamp.addColorStop(1,'#ffab6000')
      p.fillStyle=lamp;p.fillRect(x-dir*95*under-65*under,y-under*565,130*under,130*under)
    }
   }
  }
 return out
}
