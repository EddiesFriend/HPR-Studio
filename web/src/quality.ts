import type {FileItem,Info} from './model'
import {text} from './locale'

export const surfaces = {
 standard: {width:2048,height:2048,format:'BC1',bytes:2048*2048/2},
 qhd: {width:2560,height:1440,format:'BGRA8',bytes:2560*1440*4},
 hd: {width:3840,height:2160,format:'BGRA8',bytes:3840*2160*4},
} as const
export type Quality = keyof typeof surfaces
export type QualityChoice = Quality|'auto'|'keep'
export const qualities = Object.keys(surfaces) as Quality[]
export type GameDisplay={width:number,height:number,source:'manual'|'game'|'desktop'|'estimate'}
export type QualityRow={
 width:number,height:number,format:string,bytes:number,size:number,fixed:boolean,archive:boolean,
 quality:Quality|null,auto:null|{
   quality:Quality,original:[number,number],effective:{width:number,height:number,pixels:number,coverage:number},
   display:GameDisplay,limit:'source'|'display'
 }
}
export type QualityPlan={
 outputs:Record<string,QualityRow>,display:GameDisplay|null,bytes:number,
 space:{candidates:number,temporary:number,backup:number,history:number,transaction:number,
        shared:boolean,workspaceFree:number,gameFree:number,workspaceNeed:number,gameNeed:number,enough:boolean,unlinked:boolean}
}
export const qualityLabel=(value:QualityChoice)=>({
 auto:text('自动推荐','Auto'),keep:text('沿用目标','Keep target'),standard:text('标准','Standard'),qhd:'1440p',hd:'4K'
})[value]
export function resolutionLabel(d:GameDisplay){
 const name={manual:text('手动指定','Manual'),game:text('游戏设置','Game settings'),
  desktop:text('桌面估计','Desktop estimate'),estimate:text('默认估计','Fallback estimate')}
 return name[d.source]+' · '+d.width+' × '+d.height
}
export function memoryLabel(bytes:number){
 const gib=bytes>=1024**3
 return (bytes/(gib?1024**3:1024**2)).toFixed(2)+(gib?' GiB':' MiB')
}
export function distribution(outputs:QualityRow[]){
 const counts={standard:0,qhd:0,hd:0}
 for(const row of outputs)if(row.quality)counts[row.quality]++
 return qualities.filter(k=>counts[k]).map(k=>qualityLabel(k)+' × '+counts[k]).join(' · ')
}
export const pairId=(key:string,input:string)=>key+'/'+input

export function currentQuality(info:Info){
 return qualities.find(k=>{
  const s=surfaces[k]
  return info.width===s.width&&info.height===s.height&&info.format===s.format
 })
}

// Undefined lets the engine preserve each target individually. Never convert a
// resource package imported verbatim or an unfamiliar third-party layout.
export function outputQuality(f:FileItem,choice?:QualityChoice,passthrough=false){
 return !passthrough&&choice!=='keep'&&f.key.startsWith('l')&&f.info.switchable!==false&&currentQuality(f.info)?choice:undefined
}

export function summary(files:FileItem[],choice?:Quality){
 const existing=new Set<Quality>()
 let bytes=0,fixed=0
 for(const f of files){
  const current=currentQuality(f.info)
  if(!current||f.info.switchable===false){fixed++;continue}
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
