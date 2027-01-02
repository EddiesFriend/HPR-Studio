import type {HudStyles,Images,Simulation} from './dashboard'
import type {Layout,Rect} from './dashboardScene'

export type Race='pursuit'|'race'|'time'
export const regions=['dial','weapon','map','left','right','mirror'] as const
export type Region=typeof regions[number]
export const isText=(id:string)=>['hudRoadName','hudBountyText','hudTimeText','hudWeaponText','hudWeaponNumber'].includes(id)
export const weaponSlots=(cop:boolean)=>cop?['hudHeli','hudEMP','hudSpike','hudBlock']:['hudTurbo','hudEMP','hudSpike','hudJammer']
export const weaponArt=['hudTurbo','hudEMP','hudSpike','hudJammer','hudHeli','hudBlock']
export const isWeaponArt=(id:string)=>weaponArt.includes(id)
export const iconsEnabled=(color?:string)=>!!color&&color!=='stock'
export function regionOf(k:string):Region{
 if(!k.startsWith('hud'))return 'dial'
 if(isWeaponArt(k)||/^hud(Weapon|Count)/.test(k))return 'weapon'
 if(/^hud(Arrow|CopArrow|Route)/.test(k))return 'map'
 if(/^hud(Mirror|Chase|RoadName)/.test(k))return 'mirror'
 if(/^hud(Bounty|Messages)/.test(k))return 'left'
 return 'right'
}
// Reference layout units are 1/720 of scene height. Preserve side and centre
// anchors even on wider displays. Isolate uses the identical positioning.
export function boxes(width:number,cop=false):Record<Region,Rect>{
 return {left:[64,36,204,72],right:[width-268,36,204,167],mirror:[width/2-180,29,360,102],
  weapon:[65.5,573,175,92],map:[cop?81:87,399,146,146],dial:[width-268,504,217,166]}
}
export function isolated(w:number,h:number,area:Region,zoom:number,x:number,y:number):Layout{
 const [ax,ay,aw,ah]=boxes(1280)[area],s=Math.min(w/(aw+30),h/(ah+30))*zoom
 return {x:w/2+x-(ax+aw/2)*s,y:h/2+y-(ay+ah/2)*s,scale:s}
}
function coords(l:Layout){
 if(!l.scene)return [l.x,l.y,l.scale,1280]
 const [x,y,w,h]=l.scene
 return [x,y,h/720,w*720/h]
}
const slotPositions=[[86.5,29],[30.5,53],[86.5,60],[144.5,53]] as const
export function hitHud(l:Layout,x:number,y:number,s:Simulation,r:Race,only?:Region,icons=false){
 const [px,py,k,w]=coords(l)
 for(const area of regions){
   if(area==='dial'||only&&area!==only)continue
   const [bx,by,bw,bh]=boxes(w,s.cop)[area],u=(x-px)/k-bx,v=(y-py)/k-by
   if(u<0||u>bw||v<0||v>bh)continue
   if(area==='weapon'){
     if(!only&&r!=='pursuit')continue
     for(const [i,[cx,cy]] of slotPositions.entries()){
       if(Math.abs(u-cx)>20)continue
       if(Math.abs(v-cy)<8)return Math.abs(u-cx)<7?'hudWeaponNumber':'hudCount'
       if(Math.abs(v-cy-(i===2?18:-18))<9)return icons?weaponSlots(s.cop)[i]:'hudWeaponText'
     }
     return v<4?'hudWeaponTrim':'hudWeapon'
   }
   if(area==='map')return Math.hypot(u-73,v-91)<16?s.cop?'hudCopArrow':'hudArrow':'hudRoute'
   if(area==='mirror')return v<18&&Math.abs(u-180)<60?'hudRoadName':r==='pursuit'?'hudChase':'hudMirror'
   if(area==='left')return u<81?'hudBountyText':'hudBounty'
   return v<36?r==='race'?'hudBounty':'hudGoal':v>106?'hudSpeedwall':r==='time'?'hudPenalty':'hudTime'
 }
}
export function hudSize(id:string):[number,number]{
 const [,,w,h]=boxes(1280)[regionOf(id)]
 if(['hudArrow','hudCopArrow'].includes(id))return [18,25]
 if(id==='hudCount'||isWeaponArt(id))return [27,18]
 if(id==='hudMirror'||id==='hudChase')return [180,id==='hudMirror'?92:101]
 if(id==='hudTimer')return [27,27]
 return [w,({hudGoal:52,hudTime:51,hudPenalty:69,hudBounty:36,hudSpeedwall:61} as Record<string,number>)[id]||h]
}

// Match the game's 90 × 60 slot cells using the same local coverage masks
// as the encoder. Keep a single recent swatch per strip while dragging.
const painted=new WeakMap<Images[string],{color:string,strip:HTMLCanvasElement}>()
function equipment(parts:Images,cop:boolean,color?:string){
 const prefix=cop?'cop':'racer',ink=parts[prefix+'Ink'],edge=parts[prefix+'Edge']
 if(!ink||!edge||!color||color==='stock')return
 const ready=painted.get(ink)
 if(ready?.color===color)return ready.strip
 const r=parseInt(color.slice(1,3),16),g=parseInt(color.slice(3,5),16),b=parseInt(color.slice(5),16)
 function coat(mask:Images[string],tint:string){
   const c=document.createElement('canvas')
   c.width=360;c.height=60
   const m=c.getContext('2d')!
   m.drawImage(mask,0,0);m.globalCompositeOperation='source-in'
   m.fillStyle=tint;m.fillRect(0,0,360,60);m.globalCompositeOperation='source-over'
   return c
 }
 const strip=coat(edge,3*r+6*g+b>880?'rgba(8,15,22,.9)':'rgba(245,250,255,.9)')
 strip.getContext('2d')!.drawImage(coat(ink,color),0,0)
 painted.set(ink,{color,strip})
 return strip
}

// An empty cell reuses the built-in symbol. Each edit produces a new
// image surface, so animation frames do not need to sample pixels again.
const alphaCache=new WeakMap<Images[string],boolean>()
export function hasPixels(image?:Images[string]){
 if(!image)return false
 const known=alphaCache.get(image)
 if(known!==undefined)return known
 const c=document.createElement('canvas')
 c.width=90;c.height=60
 const p=c.getContext('2d')!
 p.drawImage(image,0,0,90,60)
 const visible=p.getImageData(0,0,90,60).data.some((v,i)=>i%4===3&&v!==0)
 alphaCache.set(image,visible)
 return visible
}
export function weaponPreview(parts:Images,key:string,color:string){
 const cop=key==='hudHeli'||key==='hudBlock',index=weaponSlots(cop).indexOf(key)
 const c=document.createElement('canvas')
 c.width=90;c.height=60
 const p=c.getContext('2d')!
 const strip=equipment(parts,cop,color)
 if(hasPixels(parts[key]))p.drawImage(parts[key],0,0)
 else if(strip&&index>=0)p.drawImage(strip,index*90,0,90,60,0,0,90,60)
 return c
}

export function drawHud(p:CanvasRenderingContext2D,l:Layout,parts:Images,s:Simulation,styles:HudStyles,
 race:Race,only?:Region,highlight='',time=0){
 const [px,py,scale,width]=coords(l),rects=boxes(width,s.cop)
 p.save();p.translate(px,py);p.scale(scale,scale)
 function pic(id:string,x:number,y:number,w:number,h:number,flip=false){
   if(!parts[id])return
   p.save();p.translate(x+(flip?w:0),y);if(flip)p.scale(-1,1)
   p.drawImage(parts[id],0,0,w,h);p.restore()
 }
 const team=s.cop?'#68c6ff':'#ff8b55'
 function label(id:string,str:string,x:number,y:number,size:number,max:number,color='white',align:CanvasTextAlign='center',layer:'color'|'active'|'empty'='color'){
   const st=styles[id]
   p.save();p.shadowColor='#000';p.shadowBlur=2*scale;p.shadowOffsetY=scale
   p.font='italic 700 '+size*(st?.size??100)/100+'px "Segoe UI", sans-serif'
   p.textBaseline='middle';p.textAlign=align;p.fillStyle=st?.[layer]&&st[layer]!=='stock'?st[layer]:color
   p.fillText(str,x,y,max);p.restore()
 }
 function region(key:Region,render:(w:number,h:number)=>void){
   if(only&&only!==key)return
   const [x,y,w,h]=rects[key]
   p.save();p.translate(x,y);render(w,h)
   if(highlight&&!isWeaponArt(highlight)&&regionOf(highlight)===key){
     p.lineWidth=1.5/scale;p.strokeStyle='#ffad60';p.setLineDash([5/scale,4/scale]);p.strokeRect(-4,-4,w+8,h+8)
   }
   p.restore()
 }
 region('left',(w)=>{
   pic('hudBounty',0,0,w,36,true)
   label('hudBountyText',String(4200+Math.floor(time*10)*5),68,19,25,67,'white','right')
   label('','BOUNTY',77,20,14,110,'#edf2fa','left')
   label('','+ 100   '+(s.cop?'TAKEDOWN':'DRIFT'),8,52,16,180,'white','left')
 })
 region('right',w=>{
   const trial=race==='time'
   pic(race==='race'?'hudBounty':'hudGoal',0,0,w,race==='race'?36:52)
   label('',race==='race'?'2 / 8':trial?'DISTINCTION    2:00.00':s.cop?'SUSPECTS   4':'POSITION   2 / 6',w-16,18,16,180,'white','right')
   pic(trial?'hudPenalty':'hudTime',0,40,w,trial?69:51)
   pic('hudTimer',w-37,52,27,27)
   label('hudTimeText','0:'+ (24+time%30).toFixed(2),w-45,65,27,145,'white','right')
   label('',trial?'+ 0:02.00':'20.6 km',w-19,89,12,114,trial?'#ff8062':'#def4ff','right')
   pic('hudSpeedwall',0,106,w,61)
   label('','SPEEDWALL',w-21,122,14,162,'white','right')
   label('','01     1:48.50',w-21,142,14,160,'white','right')
 })
 region('mirror',w=>{
   const chase=race==='pursuit',k=chase?'hudChase':'hudMirror',h=chase?101:92
   p.save();p.beginPath();p.moveTo(3,5);p.quadraticCurveTo(180,-2,357,5);p.lineTo(323,h-7);p.quadraticCurveTo(180,h+4,37,h-7);p.closePath();p.clip()
   const grad=p.createLinearGradient(0,0,0,h)
   grad.addColorStop(0,'#35465b');grad.addColorStop(.47,'#8fa0ac');grad.addColorStop(.48,'#24303b');grad.addColorStop(1,'#131d29')
   p.fillStyle=grad;p.fillRect(0,0,w,h)
   p.fillStyle='#35404a';p.beginPath();p.moveTo(165,46);p.lineTo(197,46);p.lineTo(322,h);p.lineTo(40,h);p.fill()
   p.fillStyle='#91a5b5';p.fillRect(179,52,2,6);p.fillRect(178,68,4,16);p.restore()
   pic(k,0,0,180,h,true);pic(k,180,0,180,h)
   label('hudRoadName','WESTBEACH FREEWAY',180,10,13,250,'#cdcdcd')
 })
 region('map',()=>{
   p.save();p.translate(73,91);p.rotate(.18*Math.sin(time*.7))
   p.beginPath();p.rect(-66,-88,132,137);p.clip()
   p.beginPath();p.moveTo(-5,63);p.bezierCurveTo(5,0,-16,-29,20,-52);p.lineTo(52,-87)
   p.strokeStyle='#0b121eac';p.lineWidth=12;p.stroke()
   const road=parts.hudRoute
   if(road){
     // Sample across the ribbon, with the path tangent along the v axis.
     let x=-5,y=63
     for(let i=1;i<=56;i++){
       const t=i/40,q=1-t
       const nx=i<=40?-5*q*q*q+15*q*q*t-48*q*t*t+20*t*t*t:20+(i-40)*2
       const ny=i<=40?63*q*q*q-87*q*t*t-52*t*t*t:-52-(i-40)*35/16
       p.save();p.translate(x,y);p.rotate(Math.atan2(y-ny,x-nx)+Math.PI/2)
       p.drawImage(road,-5,-.45,10,Math.hypot(nx-x,ny-y)+.9);p.restore()
       x=nx;y=ny
     }
   }else{p.strokeStyle='#cdd5e4';p.lineWidth=8;p.stroke()}
   pic(s.cop?'hudCopArrow':'hudArrow',-9,-12,18,25)
   p.restore()
 })
 if(race==='pursuit'||only==='weapon')region('weapon',()=>{
   pic('hudWeapon',0,0,175,92);pic('hudWeaponTrim',0,0,175,92)
   const strip=equipment(parts,s.cop,styles.hudWeaponText?.icons)
   const ids=weaponSlots(s.cop)
   const names=s.cop?['HELI','EMP','SPIKE','BLOCK']:['TURBO','EMP','SPIKE','JAM']
   slotPositions.forEach(([x,y],i)=>{
    const name=names[i]
    const active=time>0&&Math.floor(time/4)%4===i
    const qty=time>0?Math.max(0,3-Math.floor((time+3*i)%16/4)):3
    if(!active&&qty&&time>0){p.save();p.globalAlpha=.46;p.fillStyle=team;p.fillRect(x-21,y+7,42*(time%4)/4,2);p.restore()}
    const layer=!qty?'empty':active?'active':'color'
    if(active&&qty){p.save();p.fillStyle=team;p.globalAlpha=.85;p.fillRect(x-22,y-(i===2?10:25),44,36);p.restore()}
    p.save();if(!qty)p.globalAlpha=.5
    pic('hudCount',x-13.5,y-9,27,18)
    const ink=!qty?'#FFFFFF':active?'#000000':team
    if(strip){
      p.save();p.globalAlpha=1
      const cy=y+(i===2?9:-27),id=ids[i],im=parts[id]
      if(hasPixels(im))p.drawImage(im,x-13.5,cy,27,18)
      else p.drawImage(strip,i*90,0,90,60,x-13.5,cy,27,18)
      if(highlight===id){
        p.lineWidth=1.5/scale;p.strokeStyle='#ffad60';p.setLineDash([4/scale,3/scale]);p.strokeRect(x-14.5,cy-1,29,20)
      }
      p.restore()
    }else label('hudWeaponText',name,x,y+(i===2?17:-16),11,45,ink,'center',layer)
    label('hudWeaponNumber',qty?String(qty):'–',x,y+1,14,24,ink,'center',layer)
    p.restore()
   })
 })
 p.restore()
}
