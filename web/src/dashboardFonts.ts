import type {InjectionKey,ShallowRef} from 'vue'
import {canvas,ctx,decode,type DashboardAssets,type FontFaceKey,type GlyphStrip,type ReadoutFontKey,type Surface} from './dashboard'

type Face=GlyphStrip<Surface>
export type FontBook={faces:Partial<Record<FontFaceKey,Face>>,locale:string}
export const fontKey:InjectionKey<ShallowRef<FontBook>>=Symbol('dashboard fonts')
export function emptyBook():FontBook{return {faces:{},locale:''}}

// Bound to one open editor, not a global cache, document or exported design.
export async function decodeFonts(data:DashboardAssets):Promise<FontBook>{
 const book=emptyBook()
 book.locale=data.fontLocale??''
 await Promise.all(Object.entries(data.fonts??{}).map(async ([key,face])=>{
   try{
     book.faces[key as FontFaceKey]={...face,strip:await decode(face.strip)}
   }catch{ /* A missing preview should never block other edits. */ }
 }))
 return book
}
export function localizedFace(locale:string):FontFaceKey|undefined{
 if(locale==='ja'||locale==='zh')return locale
 if(['ru','pl','cs','hu'].includes(locale))return 'east'
}
export function faceFor(part:string,choice:ReadoutFontKey='stock',locale=''):FontFaceKey{
 if(choice!=='stock'&&choice!=='alternate')return choice
 // Legacy "alternate" changes the base style only. Locales still take priority.
 return localizedFace(locale)??((part==='gear')!==(choice==='alternate')?'gear':'speed')
}
// PC build 10351285 can stop loading a race when multiple locale-only
// font families are forced into the same HUD, even if all glyphs exist.
export function conflictingFaces(styles:Record<string,{font?:ReadoutFontKey}>){
 const choices=['speed','gear','odo'].map(id=>styles[id]?.font)
 return new Set(choices.filter(v=>v==='zh'||v==='ja'||v==='east')).size>1
}
export function pointSize(part:string,locale:string){
 if(part==='odo')return ['pl','cs','hu'].includes(locale)?14:12
 const base=localizedFace(locale)?36:32
 return part==='gear'?base/2:base
}
export function gearText(speed:number,gear:number){
 return gear<0?'R':speed>0&&gear>0?String(gear):'N'
}
export function odometerText(locale='',picker=false){
 // Formatting follows the game language even when the face is overridden.
 // The observed decimal comma does not establish the grouping separator.
 if(locale==='ru'||locale==='pl')return picker?'456,7':'985,2'
 return picker?'123,456.7':'11,985.2'
}
// Never compress the text to fit a prescribed width. Use the font's own
// advance and bearing for every glyph, including separators and narrow ones.
export function glyphRun(face:Face,text:string){
 const glyphs=[...text].map(c=>face.glyphs[c])
 if(!glyphs.length||glyphs.some(g=>!g))return
 const width=glyphs.reduce((n,g)=>n+g[5],0)
 return {glyphs,width,text}
}
// Continuous colour dragging shouldn't retain a canvas for every HEX value.
const recentTints=new WeakMap<Surface,Map<string,HTMLCanvasElement>>()
function tinted(strip:Surface,color:string){
 if(color==='#FFFFFF')return strip
 let cache=recentTints.get(strip)
 if(!cache){cache=new Map();recentTints.set(strip,cache)}
 const saved=cache.get(color)
 if(saved)return saved
 const mask=canvas(strip.width,strip.height),g=ctx(mask)
 g.drawImage(strip,0,0)
 g.globalCompositeOperation='source-in'
 g.fillStyle=color;g.fillRect(0,0,mask.width,mask.height)
 if(cache.size>=6)cache.delete(cache.keys().next().value!)
 cache.set(color,mask)
 return mask
}
function draw(p:CanvasRenderingContext2D,face:Face,run:NonNullable<ReturnType<typeof glyphRun>>,color:string,slot=0){
 const strip=tinted(face.strip,color)
 // The HUD uses fixed pitch for digits only. Separators keep their own
 // width, and sit alongside the preceding digit. The picker uses natural
 // advances so each typeface can be inspected without a simulated layout.
 const numeric=(i:number)=>slot>0&&run.text[i]>='0'&&run.text[i]<='9'
 const width=slot?run.glyphs.reduce((n,g,i)=>n+(numeric(i)?slot:g[5]),0):run.width
 let pen=-width/2,inset=0
 for(const [i,[sx,w,h,dx,dy,advance]] of run.glyphs.entries()){
   const digit=numeric(i)
   if(digit)inset=(slot-advance)/2
   const shift=i===0?inset:digit?0:-inset
   p.drawImage(strip,sx,0,w,h,pen+dx+shift,dy,w,h)
   pen+=digit?slot:advance
 }
}
export function paintReadout(p:CanvasRenderingContext2D,book:FontBook,part:string,choice:ReadoutFontKey|undefined,
                           text:string,color:string,ratio:number){
 const face=book.faces[faceFor(part,choice,book.locale)]
 if(!face)return false
 const run=glyphRun(face,text)
 if(!run)return false
 const scale=pointSize(part,book.locale)*ratio/face.em
 p.save()
 p.scale(scale,scale)
 draw(p,face,run,color,(part==='speed'?23:part==='odo'?9:0)/scale)
 p.restore()
 return true
}
export function sampleURL(book:FontBook,part:string,choice:ReadoutFontKey,text:string){
 const face=book.faces[faceFor(part,choice,book.locale)]
 if(!face)return
 const run=glyphRun(face,text)
 if(!run)return
 const surface=canvas(400,88),p=ctx(surface)
 const top=Math.min(...run.glyphs.map(g=>g[4]))
 const bottom=Math.max(...run.glyphs.map(g=>g[4]+g[2]))
 const scale=Math.min(386/run.width,76/(bottom-top))
 p.translate(200,44);p.scale(scale,scale);p.translate(0,-(top+bottom)/2)
 draw(p,face,run,'#FFFFFF')
 return surface.toDataURL()
}
