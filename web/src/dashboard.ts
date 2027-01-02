// The same component-sized canvases drive both the preview and the encoder.
// The editable document contains only user-supplied art and adjustments.
export interface ComponentInfo {
  width:number; height:number; zh:string; en:string; group:string; mask?:string
}
export type Components = Record<string,ComponentInfo>
export type FontFaceKey='speed'|'gear'|'zh'|'ja'|'east'
export type ReadoutFontKey='stock'|'alternate'|FontFaceKey
export type GlyphStrip<T>={strip:T,em:number,glyphs:Record<string,[number,number,number,number,number,number]>}
export type ReadoutStyle={color?:string,active?:string,empty?:string,icons?:string,opacity?:number,size?:number,x?:number,y?:number,palette?:string,overspeed?:string,tint?:'off'|'stock',font?:ReadoutFontKey}
export type HudStyles=Record<string,ReadoutStyle>
export const isReadout=(id:string)=>['speed','gear','odo'].includes(id)
export type DashboardAssets = {pictograms?:Record<string,string>,textKinds?:Record<string,[string,string,string]>,styles:HudStyles,supportedStyles:string[],sha:string,group:string,members:number,different:string[],supported:string[],components:Record<string,string>,metadata:Components,
  fonts?:Partial<Record<FontFaceKey,GlyphStrip<string>>>,fontLocale?:string}
export type Surface = HTMLImageElement | HTMLCanvasElement
export type Images = Record<string,Surface>
export type Fit = 'contain'|'cover'|'stretch'
export interface Layer {
  hud?:ReadoutStyle
  typeface:string; profile:string; blend:boolean; shade:boolean; restore:boolean; hidden:boolean; tint:string; opacity:number
  contrast:number; brightness:number; saturation:number; hue:number
  glow:number; outline:number; shadow:number
  source?:number; off:boolean; fit:Fit; imageOpacity:number
  zoom:number; x:number; y:number; angle:number; flipX:boolean; flipY:boolean
}
export type Layers = Record<string,Layer>
export type Design = {version:1,styles?:HudStyles,layers:Layers,sources:Record<string,string>}
export type SavedDesign = {sha:string,group:string, revision:string, updated:string, design:Design}

export const identity:Layer={
  typeface:'original',profile:'original',blend:false,shade:false,restore:false,hidden:false,tint:'',opacity:100,contrast:100,brightness:100,saturation:100,hue:0,
  glow:0,outline:0,shadow:0,off:false,fit:'cover',imageOpacity:100,
  zoom:100,x:0,y:0,angle:0,flipX:false,flipY:false
}
export function resetLayer():Layer{return {...identity}}
export function fitImage(l:Layer,fit:Fit){
  Object.assign(l,{x:0,y:0,zoom:100,fit})
}
export function removeImage(l:Layer){
  delete l.source
  fitImage(l,'cover')
  Object.assign(l,{angle:0,flipX:false,flipY:false,imageOpacity:100,off:false,shade:false})
}
export function hasEffect(l:Layer){
  // Disabling an imported layer temporarily keeps its composition available.
  const keys=['typeface','profile','blend','hidden','tint','opacity','contrast','brightness','saturation','hue','glow','outline','shadow'] as const
  return !!l.source&&!l.off||keys.some(k=>l[k]!==identity[k])
}
export function freshLayers(ids:string[]):Layers{
  return Object.fromEntries(ids.map(id=>[id,resetLayer()]))
}
export function snapshot(layers:Layers):Layers {
  return Object.fromEntries(Object.entries(layers).map(([k,v])=>[k,v.hud?{...v,hud:{...v.hud}}:{...v}]))
}
export function serialize(layers:Layers,sources:Record<string,string>):Design{
  const used:Record<string,string>={}
  for(const l of Object.values(layers))if(l.source){
    if(!sources[l.source])throw new Error('Missing artwork')
    used[l.source]=sources[l.source]
  }
  const clean=snapshot(layers),styles=styleChanges(clean)
  for(const layer of Object.values(clean))delete layer.hud
  return {version:1,layers:clean,sources:used,...(Object.keys(styles).length?{styles}:{})}
}
export function styleChanges(layers:Layers):HudStyles{
 return Object.fromEntries(Object.entries(layers).flatMap(([key,l])=>l.hud&&Object.keys(l.hud).length?[[key,l.hud]]:[]))
}
export function withStyles(layers:Layers,styles:HudStyles={}):Layers{
 for(const [id,hud] of Object.entries(styles))if(layers[id])layers[id].hud={...hud}
 return layers
}
export function resolvedStyles(current:HudStyles,baseline:HudStyles,layers:Layers):HudStyles{
 const out={...current}
 for(const [id,l] of Object.entries(layers)){
   const base=l.restore?baseline[id]:current[id]
   if(base)out[id]={...base,...l.hud}
 }
 return out
}
export function clamp(n:number,min:number,max:number){return Math.min(max,Math.max(min,n))}
export function hexInput(v:string){
  const s=v.trim().replace(/^#/,'')
  if(!/^([\da-f]{3}|[\da-f]{6})$/i.test(s))return ''
  return '#'+(s.length===3?s.split('').map(ch=>ch+ch).join(''):s).toUpperCase()
}
export function rgb(hex:string){
  return [1,3,5].map(i=>parseInt(hex.slice(i,i+2),16))
}
export function hex(rgb:number[]){
  return '#'+rgb.map(v=>clamp(Math.round(v),0,255).toString(16).padStart(2,'0')).join('').toUpperCase()
}
export function imageBox(layer:Layer,w:number,h:number,iw:number,ih:number) {
  const k=(layer.fit==='contain'?Math.min:Math.max)(w/iw,h/ih)
  const z=layer.zoom/100
  return {x:w*(.5+layer.x/100),y:h*(.5+layer.y/100),
    width:(layer.fit==='stretch'?w:k*iw)*z,height:(layer.fit==='stretch'?h:k*ih)*z}
}
export const digitCenters=[[121,369],[99,275],[127,182],[184,114],[273,72],[370,72],[458,114],[517,182],[543,275],[521,367]]
export const copScene=(key:string)=>['h2','h4','h6','h13','h15'].includes(key)
export type Simulation={cop:boolean,speed:number,rpm:number,gear:number,nos:number,damage:boolean,top:number; maxRpm:number}
export const startState=(cop=false):Simulation=>({cop,speed:186,rpm:5800,gear:4,nos:79,damage:false,top:300,maxRpm:7400})
// A driving illustration only. No memory access or telemetry.
export function acceleration(seconds:number):Simulation{
  const time=seconds%18
  const gear=Math.min(7,1+Math.floor(time/2.2))
  const phase=(time%2.2)/2.2
  const speed=Math.round(time<15?332*(1-(1-time/15)**1.34):332*(18-time)/3)
  const rpm=time>=15?8100*(18-time)/3+850:gear===7?4850+3900*(time-13.2)/1.8:
    phase<.8?(gear===1?1000:4750)+(gear===1?7500:3750)*phase/.8:8500-3750*(phase-.8)/.2
  return {cop:false,speed,rpm:Math.round(rpm),gear:time>=15?Math.max(1,Math.ceil(speed*7/332)):gear,
          nos:Math.round(time<8?100:time<=15?100*(15-time)/7:(time-15)*100/3),
          damage:time>=14,top:300,maxRpm:7400}
}
export function canvas(w:number,h:number){
  const result=document.createElement('canvas')
  result.width=w;result.height=h
  return result
}
export function ctx(c:HTMLCanvasElement){
  const p=c.getContext('2d')!
  p.imageSmoothingQuality='high'
  return p
}
export async function decode(url:string){
  const image=new Image()
  image.src=url
  await image.decode()
  return image
}
export async function decodeMap(urls:Record<string,string>):Promise<Images>{
  return Object.fromEntries(await Promise.all(Object.entries(urls).map(async ([key,url])=>[key,await decode(url)])))
}
