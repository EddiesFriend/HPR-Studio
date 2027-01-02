import type {PlateOptions} from './plateTemplates.ts'

// Dimensions are design units. Model ratios describe a full unit-square UV
// projection measured on the plate faces of the PC meshes, not texture pixels.
export function plateSize(id:string):[number,number]{
 if(id.startsWith('jp-'))return [330,165]
 if(id.startsWith('us-'))return [600,300]
 if(id==='cn-yellow-double')return [440,220]
 if(id==='cn-green'||id==='cn-heavy')return [480,140]
 return [440,140]
}

export function modelRatio(key:string){
 if(key==='p1')return 2
 if(key==='p5'||key==='p9')return 3.916
 if(['p12','p13','p14','p15','p16','p17'].includes(key))return 4.916
 return 4.8
}

export function platePlacement(o:PlateOptions,key:string){
 const w=key==='p1'?512:1024,h=256
 if(!o.mount)return {x:0,y:0,w,h}
 const [pw,ph]=plateSize(o.template)
 // The shared short plate has a thin side lip. Use the full flat face for
 // long designs while keeping clearance above and below the 2:1 plates.
 const maxW=w*(key==='p1'?.984375:.925),maxH=h*(key==='p1'?.90:.94)
 const aspect=pw/ph*(w/h)/modelRatio(key)
 if(o.mount==='fill')return {x:(w-maxW)/2,y:(h-maxH)/2,w:maxW,h:maxH}
 const custom=o.mount==='custom'
 const height=Math.min(maxH,maxW/aspect)*(custom?(o.mountZoom??100)/100:1)
 const width=height*aspect
 return {x:(w-width)/2+(custom?(o.mountX??0)*w/200:0),
  y:(h-height)/2+(custom?(o.mountY??0)*h/200:0),w:width,h:height}
}
