import {isReadout,styleChanges,canvas,ctx,digitCenters,rgb,hasEffect,imageBox,type Images,type Surface,type Layer,type Layers} from './dashboard'

export const dials=['face','outer','inner','ticks','numbers','panels']
export const alphaParts=['boost','health','redline']
export const dynamic=['needle','bottle','wrench',...alphaParts]
export const accentParts=['outer','inner','ticks','numbers','panels']

export const themes=[
  {id:'ice',zh:'冰川',en:'Glacier',colors:['#76C6FF','#D6EBFF','#FFFFFF']},
  {id:'jade',zh:'碧潮',en:'Lagoon',colors:['#32E9D1','#AEFFF0','#FFFFFF']},
  {id:'tangerine',zh:'熔岩',en:'Magma',colors:['#FF6933','#FFC98E','#FFF6E8']},
  {id:'orchid',zh:'霓霞',en:'Orchid',colors:['#EB80D9','#B7ABFF','#FFF3FB']},
  {id:'circuit',zh:'赛道',en:'Circuit',colors:['#FFCA59','#FE9968','#FFF8DA']},
  {id:'steel',zh:'钛银',en:'Titanium',colors:['#B1BAC7','#F0F2F4','#FFFFFF']},
] as const
export type Theme = typeof themes[number]
export function palette(layers:Layers,colors:readonly string[]){
  const [trim,ticks,numbers]=colors
  for(const id of accentParts){
    const l=layers[id]
    if(!l)continue
    l.tint=id==='numbers'?numbers:id==='ticks'?ticks:trim
  }
}

// Leave room around the axis and the lower UV boundary. The geometry
// is painted white like the stock needle so runtime tints remain visible.
function drawNeedle(p:CanvasRenderingContext2D,l:Layer,w:number,h:number){
 p.save()
 p.scale(w/18,h/252)
 p.fillStyle='white'
 if(l.profile==='blade'){
   p.beginPath()
   p.moveTo(9,2);p.lineTo(17,79);p.lineTo(9,72);p.lineTo(1,79)
   p.closePath();p.fill()
 }else if(l.profile==='split'){
   for(const offset of [2,11])p.fillRect(offset,8,5,72)
   p.fillRect(2,2,14,6)
 }else{
   p.beginPath()
   p.moveTo(9,2);p.lineTo(15,187);p.lineTo(3,187)
   p.closePath();p.fill()
   p.fillRect(7,187,4,58)
 }
 p.restore()
}
function colored(source:Surface,tint:string){
  const c=canvas(source.width,source.height),p=ctx(c)
  p.drawImage(source,0,0)
  p.globalCompositeOperation='source-in'
  p.fillStyle=tint
  p.fillRect(0,0,c.width,c.height)
  return c
}
// The masks are wider than the markings. Separate the translucent dark
// backing so tint and glow target only printed strokes. The inputs are local
// copies of the part, never the game or image cache.
export function separateInk(d:Uint8ClampedArray,m:Uint8ClampedArray,tint:string,redraw:boolean){
  const [r,g,b]=rgb(tint||'#FFFFFF')
  for(let i=0;i<d.length;i+=4){
    if(!d[i+3])continue
    if(Math.max(d[i],d[i+1],d[i+2])<=12){
      m[i]=d[i];m[i+1]=d[i+1];m[i+2]=d[i+2];m[i+3]=d[i+3]
      d[i+3]=0
    }else if(redraw){
      m[i+3]=110;d[i+3]=0
    }else if(tint){
      d[i]=r;d[i+1]=g;d[i+2]=b
    }
  }
}
function strokes(id:string,c:HTMLCanvasElement,layer:Layer,backing:CanvasRenderingContext2D,under?:HTMLCanvasElement){
  const p=ctx(c),data=p.getImageData(0,0,c.width,c.height)
  const redraw=id==='numbers'&&layer.typeface!=='original'
  const matte=p.createImageData(c.width,c.height)
  separateInk(data.data,matte.data,layer.tint,redraw)
  if(under){
    // The user explicitly opted into editing the RPM cells. Only their
    // dark backing changes. The final mask still clips the whole result.
    const pixels=ctx(under).getImageData(0,0,c.width,c.height).data
    const m=matte.data
    for(let i=0;i<m.length;i+=4)if(m[i+3]&&pixels[i+3]){
      const a=pixels[i+3]/255,b=(1-a)*m[i+3]/255
      for(let k=0;k<3;k++)m[i+k]=(pixels[i+k]*a+m[i+k]*b)/(a+b)
      m[i+3]=(a+b)*255
    }
  }
  backing.putImageData(matte,0,0)
  p.putImageData(data,0,0)
  if(redraw){
    p.fillStyle=layer.tint||'#FFFFFF'
    p.font=layer.typeface==='sport'?'italic 900 33px Arial, sans-serif':
        layer.typeface==='mono'?'bold 35px Consolas, monospace':'600 34px Bahnschrift, sans-serif'
    p.textAlign='center';p.textBaseline='alphabetic'
    digitCenters.forEach(([x,y],i)=>{
      const m=p.measureText(String(i))
      p.fillText(String(i),x+(m.actualBoundingBoxLeft-m.actualBoundingBoxRight)/2,y+(m.actualBoundingBoxAscent-m.actualBoundingBoxDescent)/2,30)
    })
  }
  return c
}
function transformed(p:CanvasRenderingContext2D,layer:Layer,art:Surface,w:number,h:number){
  const box=imageBox(layer,w,h,art.width,art.height)
  p.save()
  p.translate(box.x,box.y);p.rotate(layer.angle*Math.PI/180)
  p.scale(layer.flipX?-1:1,layer.flipY?-1:1)
  p.globalAlpha=layer.imageOpacity/100
  p.drawImage(art,-box.width/2,-box.height/2,box.width,box.height)
  p.restore()
}
export function paintPart(id:string,original:Surface,layer:Layer,art?:Surface,mask?:Surface,under?:HTMLCanvasElement):HTMLCanvasElement{
  const w=original.width,h=original.height
  const out=canvas(w,h),p=ctx(out)
  if(layer.hidden)return out
  if(!hasEffect(layer)){
    p.drawImage(original,0,0)
    return out
  }
  const useArt=!!art&&!layer.off
  const raw=canvas(w,h),r=ctx(raw)
  if(id==='needle'&&!useArt&&layer.profile!=='original')drawNeedle(r,layer,w,h)
  else if(!useArt||id==='face')r.drawImage(id==='face'&&layer.tint?colored(original,layer.tint):original,0,0)
  if(useArt)transformed(r,layer,art,w,h)
  const color=layer.tint&&!alphaParts.includes(id)&&id!=='face'
  const preserve=!useArt&&(accentParts.includes(id)||id==='bottle')
  const styled=canvas(w,h),s=ctx(styled)
  const isolate=preserve&&(under||color||layer.typeface!=='original'||layer.shadow||layer.glow||layer.outline)
  const base=isolate?strokes(id,raw,layer,s,under):color?colored(raw,layer.tint):raw
  if(layer.shadow){
    const black=colored(base,'#030609')
    s.globalAlpha=layer.shadow/100
    s.filter='blur(2px)'
    s.drawImage(black,1,3)
  }
  if(layer.outline){
    const outline=colored(base,'#000000')
    s.globalAlpha=.92;s.filter='none'
    for(let i=0;i<12;i++){
      const angle=i*Math.PI/6
      s.drawImage(outline,Math.cos(angle)*layer.outline,Math.sin(angle)*layer.outline)
    }
  }
  if(layer.glow){
    s.globalAlpha=1;s.filter='blur('+layer.glow+'px)'
    s.drawImage(base,0,0);s.drawImage(base,0,0)
  }
  s.globalAlpha=1;s.filter='none';s.drawImage(base,0,0)
  p.globalAlpha=layer.opacity/100
  if(!alphaParts.includes(id)&&
      (layer.hue||layer.brightness!==100||layer.contrast!==100||layer.saturation!==100)){
    p.filter='hue-rotate('+layer.hue+'deg) saturate('+layer.saturation+'%) brightness('+
      layer.brightness+'%) contrast('+layer.contrast+'%)'
  }
  p.drawImage(styled,0,0)
  if(id==='face'&&useArt&&layer.shade){
    // Darken only the plate behind the live text. The final mask still
    // protects the frames and printed marks owned by different components.
    p.filter='none';p.fillStyle='rgba(3,8,20,.72)'
    p.beginPath()
    p.roundRect(279,144,89,74,11)
    p.roundRect(185,224,275,132,11)
    p.roundRect(211,362,224,46,12)
    p.fill()
  }
  if(mask){
    p.globalAlpha=1;p.filter='none'
    p.globalCompositeOperation='destination-in'
    p.drawImage(mask,0,0)
  }
  if(id==='redline'){
    const binary=p.getImageData(0,0,w,h)
    for(let i=3;i<binary.data.length;i+=4)binary.data[i]=binary.data[i]>=128?255:0
    p.putImageData(binary,0,0)
  }
  return out
}

// Calibrated on the solid interiors of the 11-colour reference strip.
// Keep the base texture and the renderer input separate for export.
export function multiplyTint(d:Uint8ClampedArray,color:string){
 const [r,g,b]=rgb(color)
 for(let i=0;i<d.length;i+=4){
   d[i]=d[i]*r/255;d[i+1]=d[i+1]*g/255;d[i+2]=d[i+2]*b/255
 }
}

// A runtime tint is simulated only AFTER producing the editable, untinted
// texture. It is never baked into the file. Black mask textures use alpha.
const visualCache = new WeakMap<Surface,Map<string,HTMLCanvasElement>>()
export function visual(id:string,im:Surface,color:string){
  let entries=visualCache.get(im)
  if(!entries){entries=new Map();visualCache.set(im,entries)}
  let image=entries.get(color)
  if(image)return image
  if(alphaParts.includes(id))image=colored(im,color)
  else{
    image=canvas(im.width,im.height)
    const p=ctx(image)
    p.drawImage(im,0,0)
    const raster=p.getImageData(0,0,im.width,im.height),d=raster.data
    multiplyTint(d,color)
    p.putImageData(raster,0,0)
  }
  entries.set(color,image)
  return image
}
export function asStage(layers:Layers,parts:Images){
  const images:Record<string,string>={},restore:string[]=[]
  for(const [id,l] of Object.entries(layers)){
    if(!isReadout(id)&&hasEffect(l)){
      const im=parts[id] as HTMLCanvasElement
      images[id]=im.toDataURL('image/png')
    }else if(l.restore&&!l.hud)restore.push(id)
  }
  const styles=styleChanges(layers)
  return {images,restore,...(Object.keys(styles).length?{styles}:{})}
}
