import type {FileItem,Info} from './model'

export const surfaces = {
 standard: {width:2048,height:2048,format:'BC1',bytes:2048*2048/2},
 qhd: {width:2560,height:1440,format:'BGRA8',bytes:2560*1440*4},
 hd: {width:3840,height:2160,format:'BGRA8',bytes:3840*2160*4},
} as const
export type Quality = keyof typeof surfaces
export const qualities = Object.keys(surfaces) as Quality[]

export function currentQuality(info:Info){
 return qualities.find(k=>{
  const s=surfaces[k]
  return info.width===s.width&&info.height===s.height&&info.format===s.format
 })
}

// Undefined lets the engine preserve each target individually. Never convert a
// resource package imported verbatim or an unfamiliar third-party layout.
export function outputQuality(f:FileItem,choice?:Quality,passthrough=false){
 return !passthrough&&f.key.startsWith('l')&&currentQuality(f.info)?choice:undefined
}

export function summary(files:FileItem[],choice?:Quality){
 const existing=new Set<Quality>()
 let bytes=0,fixed=0
 for(const f of files){
  const current=currentQuality(f.info)
  if(!current){fixed++;continue}
  existing.add(current)
  bytes+=surfaces[choice||current].bytes
 }
 const active=choice||(existing.size===1?[...existing][0]:undefined)
 return {active,bytes,fixed,mixed:existing.size>1,count:files.length-fixed}
}

export function proofWidth(info?:Info){
 const type=info&&currentQuality(info)
 return type?surfaces[type].width:2048
}
