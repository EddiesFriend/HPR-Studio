import {asStage,paintPart} from './dashboardPaint'
import {canvas,ctx,decodeMap,withStyles,resolvedStyles,startState,copScene,snapshot,identity,type DashboardAssets,type Design,type Images} from './dashboard'
import {decodeFonts} from './dashboardFonts'
import {drawGauge,dimensions,road} from './dashboardScene'
import {drawHud} from './hudScene'
import {assets,index,run} from './studio'
import {spec} from './model'
import {text as t} from './locale'

// A pack carries parameters, never baked game parts. Regenerate both the
// preview and the pending images using the recipient's verified installation.
export async function hudTransfer(key:string,design:Design,art:Record<string,HTMLImageElement>,keys:string[]){
 const file=index.value.get(key)?.files.file
 if(!file?.sha256||file.error)throw new Error(t('请先扫描游戏界面资源。','Scan the HUD resources first.'))
 const revisions=Object.fromEntries(assets.value.filter(a=>a.kind==='dashboard'&&a.files.file).map(a=>[a.key,a.files.file!.draftRev??null]))
 const a=await run<DashboardAssets>('dashboard',{...spec(file),sha:file.sha256})
 const [parts,masks,fonts]=await Promise.all([decodeMap({...a.components,...a.pictograms}),decodeMap(Object.fromEntries(
   Object.entries(a.metadata).filter(([,m])=>!!m.mask).map(([id,m])=>[id,m.mask!])
 )),decodeFonts(a)])
 const layers=withStyles(snapshot(Object.fromEntries(Object.entries(design.layers).map(([k,v])=>[k,{...identity,...v}]))),design.styles)
 const images:Images={}
 for(const [id,l] of Object.entries(layers)){
   if(l.source){
     const im=art[design.sources[l.source]]
     if(!im)throw new Error(t('缺少设计素材。','Missing artwork.'))
     images[id]=im
   }
 }
 const {face,numbers}=layers
 if(numbers?.blend&&(!face?.source||face.off||face.hidden||numbers.hidden||numbers.source&&!numbers.off))numbers.blend=false
 const original=parts.face
 for(const [id,l] of Object.entries(layers)){
   if(!parts[id])continue
   const under=id==='numbers'&&l.blend?paintPart('face',original,face,images.face):undefined
   parts[id]=paintPart(id,parts[id],l,images[id],masks[id],under)
 }
 const styles=resolvedStyles(a.styles,{},layers)
 const equipped=keys.filter(k=>(index.value.get(k)?.files.file?.info as {components?:string[]})?.components?.includes('hudWeaponText'))
 const team=(equipped.length?equipped:keys).find(k=>copScene(k)===copScene(key))??equipped[0]??keys[0]??key
 const preview=canvas(1600,900),g=ctx(preview),sim=startState(copScene(team))
 const l=dimensions(preview.width,preview.height,16/9,1,0,0)
 g.drawImage(road('day',16/9),0,0,preview.width,preview.height)
 drawHud(g,l,parts,sim,styles,'pursuit')
 g.translate(l.x,l.y);g.scale(l.scale,l.scale)
 drawGauge(g,parts,sim,styles,fonts)
 const params={...asStage(layers,parts),group:a.group,revisions,keys}
 return {preview,items:[{key,variant:'file',baseSha:a.sha,draftRev:file.draftRev??null,params}]}
}
