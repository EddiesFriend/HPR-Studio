import {canvas,ctx} from './dashboard'
import {renderPlate} from './platePaint'
import {wideKeys,type PlateDesign,type PlateScope} from './plateTemplates'
import {index} from './studio'
import {text as t} from './locale'

export * from './plateTemplates'
export {renderPlate} from './platePaint'
export const plateScopes:PlateScope[]=['racer','cop','eu']
export type PlateAssets={sha:string,images:Partial<Record<PlateScope,string>>}
export type SavedPlate={revision:string,updated:string,sha:string,wideSha:Record<string,string>,design:PlateDesign}
export function plateFiles(keys:string[]){
 return keys.map(key=>{
  const f=index.value.get(key)?.files.file
  if(!f?.sha256||f.error)throw new Error(f?.error||t('车牌文件不可用，请重新扫描。','A plate file is unavailable. Rescan the game.'))
  return f
 })
}

export function renderPlates(design:PlateDesign,art:Record<string,HTMLImageElement>){
 const result:Partial<Record<PlateScope,HTMLCanvasElement>>={}
 for(const key of plateScopes){
  const o=design.targets[key]
  if(!o)continue
  const input=o.source?art[o.source]:undefined
  if(o.source&&!o.off&&!input)throw new Error(t('缺少车牌背景图片。','The plate background is missing.'))
  result[key]=renderPlate(o,input,false,key==='eu')
 }
 return result
}

export function plateKeys(components:PlateScope[],wide:string[]){
 const short=components.some(c=>c!=='eu')
 return [...(short?['p1']:[]),...(components.includes('eu')?wide:[])]
}
export function plateItems(design:PlateDesign,paints:ReturnType<typeof renderPlates>,restore:PlateScope[]=[]){
 const keys=plateKeys([...Object.keys(paints) as PlateScope[],...restore],design.wide??wideKeys)
 const wideImage=paints.eu?.toDataURL('image/png')
 let first=true
 return plateFiles(keys).map(f=>{
  const wide=f.key!=='p1'
  const images:Partial<Record<PlateScope,string>>={}
  if(wide&&wideImage){
   // This batch contains just one wide recipe. Expand the reference in memory
   // before validation instead of transmitting the same image up to 16 times.
   images.eu=first?wideImage:'same'
   first=false
  }else if(!wide){
   if(paints.racer)images.racer=paints.racer.toDataURL('image/png')
   if(paints.cop)images.cop=paints.cop.toDataURL('image/png')
  }
  return {kind:'plate' as const,key:f.key,variant:'file' as const,baseSha:f.sha256,draftRev:f.draftRev??null,
   params:{images,restore:restore.filter(k=>(k==='eu')===wide)}}
 })
}

export async function plateTransfer(design:PlateDesign,art:Record<string,HTMLImageElement>){
 const paints=renderPlates(design,art)
 const width=paints.eu?1024:512
 const preview=canvas(width,Object.keys(paints).length*256),p=ctx(preview)
 let y=0
 for(const key of plateScopes){
  const image=paints[key]
  if(image){
   p.drawImage(image,(width-image.width)/2,y)
   y+=256
  }
 }
 return {preview,items:plateItems(design,paints)}
}
