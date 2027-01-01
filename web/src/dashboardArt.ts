import {canvas,ctx} from './dashboard'

// Original vector compositions. They enter the same editable art slot as a
// user image and never contain game pixels or screenshots.
export const backdrops=[
 {id:'dusk',zh:'落日',en:'Sunset'},
 {id:'alpine',zh:'冰峰',en:'Alpine'},
 {id:'aurora',zh:'极光',en:'Aurora'},
] as const
export type Backdrop=typeof backdrops[number]['id']

export function backdrop(id:Backdrop,width=1224){
 const c=canvas(width,Math.round(464*width/612)),p=ctx(c)
 p.scale(width/612,c.height/464)
 const night=id==='aurora',warm=id==='dusk'
 const sky=p.createLinearGradient(0,0,0,325)
 const palette=warm?['#251139','#8c357a','#ff8f5a']:night?['#060e2b','#0b3545','#80dfc6']:['#14243d','#285083','#ffcc9b']
 palette.forEach((v,i)=>sky.addColorStop(i/2,v))
 p.fillStyle=sky;p.fillRect(0,0,612,464)
 function path(d:string,fill:string|CanvasGradient,stroke=''){
   const shape=new Path2D(d)
   p.fillStyle=fill;p.fill(shape)
   if(stroke){p.lineWidth=1.5;p.strokeStyle=stroke;p.stroke(shape)}
 }
 for(let i=0;i<67;i++){
   const x=(i*131)%589+21,y=(i*i*43+21)%172+13
   p.fillStyle=i%4?'#eaf8ff72':'#ffe3a9aa'
   p.beginPath();p.arc(x,y,i%5?.82:1.48,0,Math.PI*2);p.fill()
 }
 if(warm){
   const sun=p.createLinearGradient(0,78,0,249)
   sun.addColorStop(0,'#ffed98');sun.addColorStop(1,'#fd5c4e')
   p.save();p.beginPath();p.arc(322,165,84,0,Math.PI*2);p.clip()
   p.fillStyle=sun;p.fillRect(227,78,184,62)
   for(let i=0;i<10;i++)p.fillRect(227,142+i*12,184,10-i*.8)
   p.restore()
   path('M0 195L92 146L147 190L188 173L257 212L285 203L334 229L447 160L499 189L581 143L612 172V314H0Z','#3c1c51','#ef8d88')
   path('M0 157L126 226L160 204L233 246L414 222L476 207L515 212L612 168V464H0Z','#180f2b')
   p.strokeStyle='#d05f9866';p.lineWidth=1.7
   p.beginPath()
   for(let i=-11;i<=11;i++){
     p.moveTo(322+i*4,241);p.lineTo(322+i*103,464)
   }
   for(let i=0;i<11;i++){
     const y=242+Math.pow(1.5,i)*3.7
     p.moveTo(0,y);p.lineTo(612,y)
   }
   p.stroke()
 }else if(night){
   for(let i=0;i<110;i++){
     const t=i/110
     p.strokeStyle='rgba(97,255,205,'+(.04+.48*t*t)+')'
     p.lineWidth=1.7
     p.beginPath()
     p.moveTo(62,115*t)
     p.bezierCurveTo(246,243*t,296,-32+95*t,384,5+124*t)
     p.bezierCurveTo(483,45+136*t,464,28+108*t,615,12+72*t)
     p.stroke()
   }
   path('M0 220Q112 149 223 203T480 186Q520 161 612 166V464H0Z','#143344')
   path('M0 178Q102 256 237 222T612 208V464H0Z','#071726')
   for(let i=0;i<104;i++){
     const x=i*6,y=219+11*Math.cos(i/11),h=13+(i*53)%42
     p.fillStyle='#071726';p.beginPath();p.moveTo(x-10,y)
     p.lineTo(x,y-h);p.lineTo(x+10,y);p.fill()
   }
 }else{
   path('M-20 176L86 99L164 149L206 110L244 119L280 94L313 115L406 79L473 124L585 143L639 136V464H-10Z','#7d9fc2')
   path('M-10 145L106 236L207 150L249 162L324 56L366 120L403 130L477 196L565 128L642 185V464H-10Z','#224163')
   path('M238 177L324 56L312 97L289 121L281 154L273 138Z M206 150L155 210L198 185L204 160L224 180Z M565 128L477 196L515 184L520 164Z','#d3eafb')
   path('M324 56L367 120L404 130L461 182L387 148L331 144L351 126Z','#577292')
   path('M-15 180L162 240L256 207L312 226L430 195L498 224L616 172V464H0Z','#0e1e37')
 }
 // Reserve contrast behind the readouts and damp the extreme edges.
 const shade=p.createRadialGradient(322,294,59,322,294,324)
 shade.addColorStop(0,'#010618b0');shade.addColorStop(.66,'#02061918');shade.addColorStop(1,'#060b1a73')
 p.fillStyle=shade;p.fillRect(0,0,612,464)
 return c
}
