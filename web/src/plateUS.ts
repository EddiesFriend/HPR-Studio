// USA passenger blanks. All coordinates refer to 12 × 6 inches at 50 units/in.
// Only editable recipe values go into a pack. Artwork is constructed offline.
import type {PlateOptions} from './plateTemplates.ts'
import {caption,drawSerial,pressedLabel,serif} from './plateUSGlyphs.ts'

type Pen=CanvasRenderingContext2D
type Paint=string|CanvasGradient|CanvasPattern

function blank(header:string,footer:string,paper:string,ink:string,accent:string,trim:string,shadow=1):Partial<PlateOptions>{
 return {header,footer,paper,ink,accent,trim,shadow,face:'regional',border:'single',gap:4}
}

export const usDefaults:Record<string,Partial<PlateOptions>>={
 'us-ca':blank('California','dmv.ca.gov','#F7F7F5','#142D5C','#C92A31','#C9CACB'),
 'us-black':blank('CALIFORNIA','','#121518','#FFBF20','#FFC426','#343630'),
 'us-ny':blank('NEW YORK','EXCELSIOR','#FAFBF8','#1C2D54','#1F3560','#1F345A'),
 'us-fl':blank('MYFLORIDA.COM','SUNSHINE STATE','#FFFEF5','#075345','#085640','#CFD0C6'),
 'us-tx':blank('TEXAS','The Lone Star State','#F9FAFA','#090A0B','#0D0E10','#D2D3D5',0),
 'us-nv':blank('NEVADA','THE SILVER STATE','#F8FAFB','#0B254D','#112647','#B7C4D4'),
 'us-az':blank('ARIZONA','GRAND CANYON STATE','#FFFDF9','#095D63','#06677A','#D8DEE1',0),
 'us-hi':blank('HAWAII','ALOHA STATE','#FAFBF9','#101319','#101319','#CACDCD'),
 'us-wa':blank('WASHINGTON','EVERGREEN STATE','#FAFAF6','#101F43','#AF1A27','#C6CACA'),
 'us-or':blank('Oregon','','#F6F7F3','#172641','#273551','#C2C8CA')
}

function paint(p:Pen,shape:string|Path2D,color:Paint,edge?:string,width=1){
 const path=typeof shape==='string'?new Path2D(shape):shape
 p.fillStyle=color;p.fill(path)
 if(edge){p.strokeStyle=edge;p.lineWidth=width;p.stroke(path)}
}
function line(p:Pen,path:string,color:Paint,w:number){
 p.strokeStyle=color;p.lineWidth=w;p.stroke(new Path2D(path))
}
function box(p:Pen,x:number,y:number,w:number,h:number,color:Paint){
 p.fillStyle=color;p.fillRect(x,y,w,h)
}
function disk(p:Pen,x:number,y:number,r:number,color:Paint,edge?:string,w=1){
 const path=new Path2D()
 path.arc(x,y,r,0,Math.PI*2);paint(p,path,color,edge,w)
}
function gradient(p:Pen,y1:number,y2:number,...stops:[number,string][]){
 const color=p.createLinearGradient(0,y1,0,y2)
 for(const [stop,ink] of stops)color.addColorStop(stop,ink)
 return color
}
function corners(inset:number,r:number){
 const path=new Path2D()
 path.roundRect(inset,inset,600-inset*2,300-inset*2,r)
 return path
}

// Short angle changes on the edge of each bough are fixed for every
// render. These also form the distant forest on the Excelsior artwork.
function fir(p:Pen,x:number,y:number,h:number,w:number,color:string,seed:number){
 const points:[number,number][]=[]
 const tree=new Path2D()
 for(const sign of [1,-1]){
  const side:[number,number][]=[]
  for(let n=1;n<=6;n++){
   const du=w*n/12*sign,tip=y-h+h*n/6.2+Math.sin(seed+n*sign)*h/40
   side.push([x+du*.4,tip-h*.12],[x+du*.85,tip-h*.02],
    [x+du,tip],[x+du*.78,tip],[x+du*.8,tip+h*.03],[x+du*.37,tip-.01*h])
  }
  points.push(...(sign>0?side:side.reverse()))
 }
 tree.moveTo(x,y-h)
 for(const [dx,dy] of points)tree.lineTo(dx,dy)
 tree.closePath()
 paint(p,tree,color)
}

function newYork(p:Pen,o:PlateOptions){
 const ink=o.accent
 // Paired rule, distant ridges and light across the water.
 for(const x of [0,453]){
  box(p,x,36,147,2.5,ink)
  box(p,x,41,147,10,'#E9AD36')
 }
 paint(p,'M0 249L51 238L72 248L94 246L106 249L136 239L151 243L168 250L177 250L202 262L232 262L256 268L285 267L306 274L324 272L379 284H0Z','#D8E6EF')
 paint(p,'M0 259L86 252L112 262L152 250L176 258L188 256L210 267L229 271L279 278L320 287H0Z','#BED3E4')
 paint(p,'M62 240Q69 235 77 237Q85 230 94 237L117 239ZM146 233L165 231Q176 222 191 231L217 234ZM381 243L397 239Q402 233 413 236Q422 230 434 238L447 241Z','#DAE6EF')
 box(p,0,281,600,19,gradient(p,281,299,[0,'#A6C5D9'],[.38,'#CFDFE9'],[1,'#9BBBCF']))
 for(let i=0;i<52;i++){
  const x=(i*113)%598
  box(p,x,282+i%8,6+(i*19)%28,.6,i%2?'#ffffff85':'#6588A44B')
 }
 // Niagara escarpment and descending curtains of spray.
 paint(p,'M0 216L15 221L19 218L27 224L31 223L40 230L55 232L67 236L81 270L102 268L125 269L156 278L172 284H0Z',ink)
 for(let i=0;i<34;i++){
  const x=7+i*4.55,y=x<60?237:285
  const h=x<60?(57-x)*.29+4:5+(162-x)*.23
  fir(p,x,y,h*(.54+.44*Math.abs(Math.cos(i*7))),6+i%8,ink,i)
 }
 paint(p,'M0 236C19 237 48 232 67 236L75 284H0Z','#79A3C3')
 paint(p,'M3 241Q29 241 65 236L70 273L64 267L59 243L60 273L55 268L51 249L50 281L45 253L40 269L36 243L34 271L30 256L26 285L21 252L17 273L14 253L10 261Z','#F5FAFB')
 for(let i=0;i<15;i++){
  const x=i*4.3
  line(p,'M'+x+' 244l'+(i/4)+' '+(21+i%4*5),i%3?'#eaf6fcab':ink,i%3?1:2.3)
  disk(p,x+7,283+Math.sin(i*3)*4,5+i%6,i%3===1?'#BCD8E9':'#ECF6FB')
 }
 // Harbour, Liberty Island pedestal, torch, robes, crown and tablet.
 paint(p,'M430 292L435 289H441V286H444V282H446V278H448V270H447V267H456V270H455V278H458V282H460V287H463V290L471 292Z',ink)
 paint(p,'M448 268L449 256L448 249L446 245L445 237L447 237L448 243L451 246L451 243L450 241H454L453 245L456 250L458 249L459 253L456 256L455 261L457 268Z',ink)
 line(p,'M444 237H448M446 237V233M449 241H455M450 238L451 241M452 237V241M454 238L453 241',ink,.8)
 paint(p,'M445 234L446 230L447 234Z',ink)
 line(p,'M450 266L452 255M454 257L454 265M450 271V275M453 271V275','#DDE8EF',.85)
 // Lower Manhattan, spires and windows at actual icon scale.
 paint(p,'M485 283L491 280L493 276L503 275L506 268H512L518 260L526 268L540 267L551 274L562 278L578 282L582 286H485Z',ink)
 const towers=[[497,6,275],[504,8,268],[513,5,263],[520,6,241],[528,5,259],[535,5,251],[542,5,264],[549,4,258],[556,7,270],[565,5,275]]
 for(const [x,w,y] of towers){
  box(p,x,y,w,282-y,ink)
  if(y<265)line(p,'M'+(x+w/2)+' '+y+'v-'+(y<250?7:4),ink,1.2)
  if(x===535||x===549)paint(p,'M'+x+' '+y+'l2 -6l3 6Z',ink)
  if(x===520)paint(p,'M522 275L523 244L525 275Z','#A5B8D1')
  for(let n=y+4;n<279;n+=3)if((n+x)%4)box(p,x+.8,n,.7,1,'#F1F6FC90')
 }
 paint(p,'M571 281L573 265H577L579 282Z','#F5F9FD',ink,.7)
 box(p,572.4,272,5.3,3,ink)
 line(p,'M572 265H578M574 264V261H576V264M573 261L575 259L577 261',ink,1)
}

function florida(p:Pen){
 // Panhandle and peninsula behind a two-fruit orange blossom sprig.
 paint(p,'M160 69L249 67L253 76L334 78L337 86L338 70L354 75L359 97L365 114L384 150L389 164L387 171L400 199L402 220L394 239L390 260L382 266L369 263L364 257L356 250L350 234L343 229L334 205L324 196L324 181L313 170L313 159L304 151L299 125L292 117L277 108L274 99L252 111L238 115L224 97L213 92L203 89L192 91L185 90L170 95L174 82Z M386 269L379 273L368 275L356 281L346 282L357 278L366 273L378 270Z','#91BDA6')
 const leaf=(x:number,y:number,angle:number,w:number,h:number)=>{
  p.save();p.translate(x,y);p.rotate(angle);p.scale(w/44,h/20)
  paint(p,'M0 0C11 -19 24 -5 44 -10C30 6 18 13 0 0Z','#154F3C','#25483B',1)
  line(p,'M2 0Q22 0 43 -9','#ADD2AE',1.1);p.restore()
 }
 const fruit=(x:number,y:number,r:number,left:boolean)=>{
  const g=p.createRadialGradient(x+(left?-10:9),y-11,2,x,y,r+2)
  g.addColorStop(0,'#FFAE28');g.addColorStop(.74,'#F88D16');g.addColorStop(1,'#E76912')
  disk(p,x,y,r,g,'#304C34',1.5)
  for(let i=0;i<63;i++){
   const a=i*2.4,radius=r*(.52+.34*Math.sin(i*.7))
   disk(p,x+Math.cos(a)*radius,y+Math.sin(a)*radius,.33+i%5*.12,i%3?'#FFDB62AE':'#D76318AE')
  }
 }
 fruit(326,135,34,false)
 paint(p,'M245 112L251 106Q293 128 322 165L317 167Q279 130 245 112Z','#946539','#364934',1.1)
 leaf(272,124,-.42,50,21);leaf(273,126,.33,42,19);leaf(277,128,2.48,44,23)
 fruit(287,192,42,true)
 for(let i=0;i<6;i++)leaf(321,185,i*1.04,31+i%2*9,15)
 line(p,'M286 158l11 -4l-3 7m-9 -6l18 4m-12 -10l5 10','#184F36',2)
 for(const [x,y] of [[311,176],[337,182],[323,200]]){
  p.save();p.translate(x,y)
  for(let i=0;i<5;i++){
   p.rotate(Math.PI*.4)
   paint(p,'M0 0C-5 -4 -9 -12 -4 -15Q0 -18 3 -15C9 -14 5 -4 0 0Z','#FFFEF3','#1E5644',1)
   line(p,'M0 -2L1 -11','#C7D9C3',.8)
  }
  disk(p,0,0,5,'#24634A')
  for(let i=0;i<7;i++)disk(p,3.6*Math.cos(i*2.4),3.6*Math.sin(i*2.4),1.35,'#F6921A')
  p.restore()
 }
}

function loneStar(p:Pen,ink:string){
 const star=new Path2D()
 const points=Array.from({length:10},(_,i)=>{
  const a=i*Math.PI*.2,r=i%2?13:34
  return [65+Math.sin(a)*r,66-Math.cos(a)*r]
 })
 for(let i=0;i<10;i++){
  const [x,y]=points[i]
  if(i===0)star.moveTo(x,y)
  else star.lineTo(x,y)
  if(i%2){
   const piece=new Path2D()
   piece.moveTo(65,66);piece.lineTo(x,y);piece.lineTo(points[i-1][0],points[i-1][1]);piece.closePath()
   paint(p,piece,ink)
  }
 }
 star.closePath()
 p.lineWidth=2;p.strokeStyle=ink;p.stroke(star)
}

function nevada(p:Pen,o:PlateOptions){
 const sky=gradient(p,9,84,[0,o.paper],[.25,'#FFE56B'],[.55,'#FFB656'],[.9,'#F5764A'])
 box(p,0,0,600,86,sky)
 paint(p,'M-2 66L61 25L71 32L85 19L128 39L139 35L171 54L208 50L233 58L272 42L285 47L318 41L334 47L372 42L392 55L416 45L453 68L474 47L488 49L503 35L540 50L558 29L602 62V98H0Z','#FCFDF7')
 paint(p,'M0 67L56 44L65 56L92 50L106 58L116 51L129 58L145 55L174 65L192 59L210 66L227 71L247 67L267 79L292 65L307 72L339 60L372 67L402 63L418 74L437 71L461 81L478 63L494 66L505 56L524 65L540 52L555 61L578 46L600 57V302H0Z',
  gradient(p,43,292,[0,'#688FBA'],[.21,'#B5CDE2'],[.47,o.paper],[.65,'#EBF1F6'],[.81,'#94B3D4'],[.96,'#28558D'],[1,'#143E73']))
 paint(p,'M87 80L132 66L146 69L165 65L151 78L131 72ZM175 78L218 60L253 81L217 70L199 76ZM324 79L341 83L355 76L365 79L378 72L413 86L379 80L368 87L354 82L343 89Z','#FDFDF9')
 paint(p,'M11 87L54 46L69 74L80 62L106 60L121 79L136 80L115 86L91 72L62 86L44 73L28 92Z','#6080A52C')
}

function saguaro(p:Pen,x:number,y:number,h:number,ink:string,lean=0){
 p.save()
 p.translate(x,y);p.scale(h/100,h/100);p.transform(1,0,lean,1,0,0)
 paint(p,'M-3 0L-4 -41Q-11 -41 -11 -46L-12 -81Q-10 -87 -8 -81L-7 -50Q-7 -46 -4 -46L-2 -97Q0 -103 2 -97L3 -46Q7 -44 8 -49L10 -73Q12 -78 14 -73L12 -48Q11 -38 4 -40L4 0Z',ink)
 if(h>100)line(p,'M2 -97L3 -45L3 -1M12 -69L11 -49M-8 -78L-7 -51','#E2A3BE',.45)
 p.restore()
}
function arizona(p:Pen,o:PlateOptions){
 box(p,0,0,600,300,gradient(p,9,289,[0,'#60B8D0'],[.17,'#D1EFF1'],[.27,o.paper],[.63,o.paper],[.76,'#FFE7A1'],[.89,'#FFBF37'],[1,'#F28F43']))
 disk(p,257,256,30,'#FFFEF5')
 paint(p,'M0 271L42 264L60 242L80 238L98 222L113 218L123 227L139 214L149 212L157 224L177 216L192 229L207 222L225 231L247 249L265 253L281 251L306 257L329 255L337 260L365 262L385 259L405 265L440 264L492 270L526 264L554 268L600 264V300H0Z',
  gradient(p,211,290,[0,'#A86194'],[.33,'#764887'],[.79,'#563270'],[1,'#412052']))
 paint(p,'M0 283L44 269L84 245L97 235L114 229L91 249L132 232L148 217L140 237L168 232L161 242L191 236L206 227L196 242L226 243L268 264L296 258L320 270L365 265L401 275L474 270L491 275L522 272L562 274L600 272V300H0Z','#4A245D87')
 for(const [x,y,h,lean] of [[274,256,26,0],[294,258,14,-.1],[305,257,43,.03],[313,258,21,-.06],[398,266,21,.06],[574,273,46,-.05],[47,294,174,-.024]]){
  saguaro(p,x,y,h,'#4C245F',lean)
 }
 for(let i=0;i<45;i++){
  const x=281+(i*19)%315,y=254+(x-281)*.05+Math.sin(i*3)*2
  paint(p,'M'+x+' '+(y+4)+'l-2 -6l3 3l1 -5l1 6l4 -2v6Z','#5A3268')
 }
}

function hawaii(p:Pen){
 // Elliptical, softly blended bands, with the crest behind the word HAWAII.
 p.save();p.translate(300,355);p.scale(1,.83)
 const rainbow=p.createRadialGradient(0,0,302,0,0,418)
 for(const [i,color] of ['#796AD800','#9E91CB90','#73B9E4B5','#7ACDAAB5','#F7E453CF','#FFCB46E8','#FF8564D6','#EC5E7FBF','#FF659600'].entries())
  rainbow.addColorStop(i/8,color)
 box(p,-295,-434,590,418,rainbow)
 p.restore()
 const tab=new Path2D()
 tab.rect(516,37,37,19);p.lineWidth=2;p.strokeStyle='#303944';p.stroke(tab)
}

function rainier(p:Pen,o:PlateOptions){
 const ridge='M-4 231L26 216L53 209L78 193L99 191L106 186L113 187L124 179L139 174L147 174L170 163L182 155L191 153L214 138L220 137L232 127L243 125L253 116L264 108L276 108L285 112L304 107L327 111L335 110L356 116L365 130L383 143L391 146L405 157L418 164L437 176L452 177L487 191L509 204L532 209L559 224L584 230L606 243V310H-4Z'
 paint(p,ridge,gradient(p,109,295,[0,'#8DB2D3'],[.60,'#A8C7DE'],[1,'#94BADC']))
 p.save();p.clip(new Path2D(ridge))
 const snow=[
  'M13 221L39 197L126 169L104 190L89 193L82 205L72 204L51 211L46 218L40 212L32 219Z',
  'M79 216L89 205L99 204L117 186L133 187L145 179L153 179L174 159L168 174L159 177L145 192L142 188L133 192L119 205L109 206L104 218L97 219L96 212Z',
  'M117 227L148 207L164 175L177 167L176 174L184 174L186 166L198 165L202 158L197 158L215 142L232 138L235 131L245 132L249 121L257 122L252 137L243 136L242 145L230 150L224 162L218 164L216 171L201 185L196 182L184 192L176 196L175 187L161 200L154 219L145 220Z',
  'M255 124L264 110L270 106L291 109L277 121L274 129L266 123L259 124L261 130L255 134Z',
  'M216 207L232 194L247 179L250 168L242 172L230 177L250 147L255 153L258 146L258 131L266 126L267 137L271 137L278 123L297 108L311 110L303 118L311 122L305 127L307 134L297 131L296 142L288 147L288 155L278 162L267 163L261 170L274 170L270 177L260 179L249 188L242 201L237 200L235 206Z',
  'M251 193L262 180L272 181L290 158L299 150L301 161L296 170L313 186L314 195L301 190L287 179L276 182L276 190L267 187L267 193Z',
  'M316 108L334 111L340 123L340 135L350 138L349 127L342 120L346 113L357 119L365 132L399 154L405 165L398 163L393 157L386 157L387 165L373 151L366 151L354 145L358 155L369 165L366 174L351 167L350 161L337 152L331 138L326 139L323 128L314 120L326 121Z',
  'M314 137L322 136L332 157L341 161L339 169L353 178L361 175L381 188L391 185L386 179L380 172L392 173L399 179L406 178L420 190L427 205L416 207L400 195L392 199L403 206L401 212L388 205L383 209L377 204L378 198L370 200L362 196L348 196L341 190L336 175L327 166L329 158L321 155L320 148Z',
  'M345 202L367 206L392 223L409 227L427 216L439 222L437 205L426 179L419 169L443 178L456 176L482 187L509 200L541 209L598 234L602 247L574 248L566 255L547 252L550 243L531 246L520 235L512 237L504 249L487 252L485 244L469 232L454 234L441 228L421 237L399 230L389 233L380 221L359 213Z',
  'M266 209L278 202L297 202L307 215L302 213L292 219L285 211L272 212Z'
 ]
 for(const shape of snow)paint(p,shape,o.paper)
 line(p,ridge,'#7C9FBE',3)
 p.restore()
}

function oregon(p:Pen,o:PlateOptions){
 box(p,0,0,600,300,gradient(p,10,255,[0,'#ACCEE1'],[.45,'#CCDDE9'],[1,o.paper]))
 const mountains='M0 157L27 106L57 86L68 65L92 52L123 25L155 38L171 51L182 53L199 66L231 78L253 93L280 99L309 125L343 139L370 123L394 104L415 103L438 88L459 81L472 72L493 75L517 71L542 91L566 97L600 128V306H0Z'
 paint(p,mountains,gradient(p,30,283,[0,'#B6B4CE'],[.68,'#C9C5D9'],[1,'#D7D4DE']),'#E4E9E9',3.7)
 for(const sign of [-1,1]){
  for(let i=0;i<16;i++){
   const x=300+sign*(62+8*i)
   const h=9+Math.sin(i*.21)*31+Math.cos(i*4)*8
   fir(p,x,290,h,Math.max(10,h*.67),'#293A52',i)
  }
 }
 // Douglas fir. Asymmetric, tiered leaders with short sprays along each
 // branch, tapered trunk and irregular openings through to the mountains.
 const tree=new Path2D()
 const branches=[[62,10,11],[75,20,21],[88,28,27],[104,37,43],[119,45,38],[135,34,46],[149,43,40],[164,42,48],[179,39,43],[196,45,43],[208,40,46],[231,61,65],[246,57,45],[261,38,52],[273,31,24]]
 branches.forEach(([y,left,right],i)=>{
  for(const sign of [-1,1]){
   const length=sign<0?left:right
   const slope=Math.sin(i*17.2+sign*3)*8+5
   const at=(f:number)=>y+slope*f+Math.sin(3.6*f)*4
   const arm=new Path2D();arm.moveTo(300,y-5)
   for(let n=1;n<=15;n++){
    const f=n/15,x=300+f*length,py=at(f)
    const needles=(4.7+Math.sin(i*3+n)*1.8)*(1.2-f*.44)
    arm.lineTo(x,py-needles)
    if(n%2)arm.lineTo(x+2,py-needles*2)
    arm.lineTo(x+.8,py-1.3)
   }
   for(let n=15;n>=1;n--){
    const f=n/15,x=300+f*length,py=at(f)
    arm.lineTo(x+.5,py+4+Math.cos(i+n)*2)
    if(n%3===1)arm.lineTo(x-2,py+5+Math.sin(i*9+n*4)*4)
   }
   arm.lineTo(300,y+7);arm.closePath()
   tree.addPath(arm,{a:sign,e:300*(1-sign),d:1})
  }
 })
 const green=gradient(p,30,293,[0,'#0D7951'],[.5,'#028445'],[1,'#138147'])
 paint(p,'M291 292L298 42L300 28L303 53L309 292Z',green)
 paint(p,tree,green)
}


// A brush wordmark built as independent downstrokes and thinner joins.
// Use the same editable colour for the title and the DMV address.
function california(p:Pen,ink:string){
 p.save();p.translate(126,23);p.scale(.975,.975)
 p.lineCap='round';p.lineJoin='round'
 // C
 paint(p,'M35 25C40 18 47 6 43 5C34 4 10 38 9 54Q8 70 42 38L45 40C31 57 16 69 7 66C-8 62 5 30 21 14Q39 -4 46 1C52 5 44 23 36 31Q31 32 35 25Z',ink)
 const a=(x:number,y:number)=>{
  p.save();p.translate(x,y)
  paint(p,'M24 5Q25 -1 29 3Q27 10 29 16Q31 22 43 11L44 14Q27 32 23 15Q9 29 2 26C-7 21 12 -4 24 5ZM21 9Q16 5 6 20Q13 17 21 9Z',ink)
  p.restore()
 }
 a(43,32)
 // Ascender and a lightly rising chain of i, f, o, r, n, i.
 p.fillStyle=ink
 p.fill(new Path2D('M80 48C90 17 110 -4 115 1Q117 11 88 45C80 70 108 34 114 36L115 40Q72 82 80 48ZM90 37Q97 20 111 6Q106 20 90 37Z'),'evenodd')
 line(p,'M109 40Q122 27 117 43Q111 70 149 31',ink,5)
 disk(p,124,17,3.3,ink)
 paint(p,'M122 85C127 64 149 -2 156 0C164 1 147 31 140 48C165 57 129 88 122 85ZM129 79Q144 64 138 55Z',ink)
 line(p,'M139 52C149 47 160 37 170 34M175 37Q191 33 199 27',ink,3.9)
 paint(p,'M166 59C152 58 161 29 177 30C190 31 181 60 166 59ZM167 53C173 55 181 38 175 36C170 36 161 52 167 53Z',ink)
 line(p,'M195 30Q210 21 203 35C191 68 214 47 223 37Q233 28 225 51Q257 15 251 43Q251 60 269 41Q286 23 282 42Q281 51 287 56',ink,5.7)
 disk(p,290,14,3.7,ink)
 a(292,28)
 line(p,'M319 40Q317 65 357 57',ink,4.2)
 p.restore()
}

function inscriptions(p:Pen,o:PlateOptions){
 const {template:id,header:a,footer:b,accent:c,ink}=o
 if(o.layout==='cn')return
 if(o.layout==='jdm'){
  caption(p,[a,o.series].filter(Boolean).join('  '),300,53,291,41,ink,{track:2})
  return
 }
 switch(id){
  case 'us-ca':
   if(a==='California')california(p,c)
   else caption(p,a,300,62,342,56,c,{font:'italic bold 100px "Segoe Script",Georgia'})
   caption(p,b,300,273,274,24,c,{track:4})
   break
  case 'us-black':
   pressedLabel(p,id,a,300,62,261,37,c)
   caption(p,b,300,272,292,18,ink,{track:4})
   break
  case 'us-ny':
   caption(p,a,300,43,282,39,c,{font:serif,track:1.5})
   caption(p,b,300,254,147,18,c,{font:serif,track:2})
   break
  case 'us-fl':
   caption(p,a,300,39,327,33,c,{font:serif,curve:24,stroke:.35})
   pressedLabel(p,id,b,300,258,299,32,ink)
   break
  case 'us-tx':
   caption(p,a,300,54,233,51,c,{font:'900 100px "Arial Black",Arial',track:-1})
   caption(p,b,300,269,285,18,ink,{font:'900 100px Arial',track:1})
   break
  case 'us-nv':
   caption(p,a,300,42,278,49,c,{font:'bold 100px Georgia,"Times New Roman"',track:-4,stroke:1.8,edge:'#FFFFFB'})
   caption(p,b,300,273,198,18,o.decoration?'#FFFFFF':ink,{font:'100 100px "Times New Roman"',track:1.4})
   break
  case 'us-az':
   caption(p,a,300,39,301,26,c,{font:'900 100px "Arial Black",Arial',stroke:1.7,edge:'#FFFFFF'})
   caption(p,b,443,234,204,20,ink,{font:'600 100px Bahnschrift,Arial',track:6})
   break
  case 'us-hi':
   caption(p,a,300,40,171,33,c,{track:3})
   caption(p,b,300,261,277,30,c,{track:2})
   break
  case 'us-wa':
   caption(p,a,210,67,317,34,c,{track:1})
   caption(p,b,300,270,276,21,c,{track:2})
   break
  case 'us-or':
   caption(p,a,300,43,220,54,c,{font:'bold 100px Georgia,serif',track:-3})
   caption(p,b,300,266,295,21,ink,{track:3})
   break
 }
}

function scenery(p:Pen,o:PlateOptions){
 switch(o.template){
  case 'us-black':
   if(o.layout==='cn'||o.layout==='split'){
    caption(p,'63',515,39,34,18,'#59564C',{track:4})
    caption(p,'63',514,38,34,18,'#121416',{track:4})
    break
   }
   line(p,'M28 100H130M468 100H570','#B5B19199',1.6)
   line(p,'M28 102H130M468 102H570','#020306',1.4)
   caption(p,'63',520,75,46,27,'#54534B',{track:4})
   caption(p,'63',519,73,46,27,'#101315',{track:4})
   break
  case 'us-ca':
   for(const x of [26,490]){
    line(p,'M'+x+' 75h84v-44','#AAAEAE64',1)
    line(p,'M'+x+' 30v46h84','#FFFFFF98',1.5)
   }
   break
  case 'us-ny':newYork(p,o);break
  case 'us-fl':florida(p);break
  case 'us-tx':
   if(o.layout==='cn'){p.translate(32,9);p.scale(.42,.42)}
   loneStar(p,o.accent);break
  case 'us-nv':nevada(p,o);break
  case 'us-az':arizona(p,o);break
  case 'us-hi':hawaii(p);break
  case 'us-wa':rainier(p,o);break
  case 'us-or':oregon(p,o);break
 }
}

let grain:HTMLCanvasElement|undefined
function finish(p:Pen,black:boolean){
 if(!grain){
  grain=document.createElement('canvas')
  grain.width=grain.height=96
  const g=grain.getContext('2d')!
  const image=g.createImageData(96,96)
  let n=471
  for(let i=0;i<image.data.length;i+=4){
   n=(Math.imul(n,1664525)+1013904223)>>>0
   image.data[i]=image.data[i+1]=image.data[i+2]=n>>>31?255:0
   image.data[i+3]=(n>>>24)%19
  }
  g.putImageData(image,0,0)
 }
 const noise=p.createPattern(grain,'repeat')
 if(noise)box(p,0,0,600,300,noise)
 const gloss=gradient(p,0,300,[0,'#1F243321'],[.09,'#FFFFFF0E'],[.36,'#FFFFFF03'],[1,'#2223301C'])
 box(p,0,0,600,300,gloss)
 const edge=p.createLinearGradient(0,0,600,300)
 edge.addColorStop(0,black?'#ffffff18':'#ffffff59')
 edge.addColorStop(.48,'#ffffff00')
 edge.addColorStop(1,'#21283a0b')
 box(p,0,0,600,300,edge)
}

function rim(p:Pen,o:PlateOptions,r:number){
 const black=o.template==='us-black'
 const stamp=corners(12,r-7)
 p.lineWidth=2.1;p.strokeStyle='#12192967';p.stroke(corners(1,r))
 if(o.border==='off')return
 const cut=new Path2D('M28 11H589V274L574 289H11V28Z')
 const frame=o.border==='cut'?cut:stamp
 p.save()
 p.lineWidth=3.8;p.translate(0,-1.35);p.strokeStyle=black?'#101115':'#151E2C2C';p.stroke(frame)
 p.translate(0,3);p.strokeStyle=black?'#B5B8AE55':'#ffffffAD';p.stroke(frame)
 p.restore()
 p.strokeStyle=o.trim;p.lineWidth=o.template==='us-ny'?2.6:2.1;p.stroke(frame)
 if(o.border==='double'){p.lineWidth=1.55;p.stroke(corners(18,r-11))}
}

function mounts(p:Pen,id:string){
 const round=['us-ca','us-black','us-wa','us-or','us-az','us-nv'].includes(id)
 const dark=id==='us-black'
 for(const x of [125,475])for(const y of id==='us-ca'?[35,269]:[31,269]){
  const w=round||(id==='us-hi'&&x===475&&y===31)?14:id==='us-ny'?22:id==='us-fl'?28:24
  const hole=new Path2D()
  hole.roundRect(x-w/2,y-6.8,w,13.6,6.8)
  p.save()
  p.strokeStyle=dark?'#050608':'#52504447';p.lineWidth=2.8;p.stroke(hole)
  p.translate(0,1.15);p.strokeStyle=dark?'#8D8C79':'#FFFFFF';p.lineWidth=1.9;p.stroke(hole)
  p.restore()
  paint(p,hole,gradient(p,y-7,y+7,[0,'#060709'],[.45,'#11151A'],[1,dark?'#262522':'#303239']))
 }
}

export function drawUS(p:Pen,o:PlateOptions,photo:()=>void):void{
 const radius=o.template==='us-black'?20:o.template==='us-ca'?28:24
 p.save()
 p.clip(corners(0,radius))
 box(p,0,0,600,300,o.paper)
 if(o.decoration){
  p.save()
  // Leave the print visible behind non-standard personalised numbers.
  if(o.showNumber&&['us-fl','us-or'].includes(o.template)&&
     (o.face!=='regional'||!/^\w{3} \w{3}$/.test(o.number)||o.tx!==0||o.size<85))p.globalAlpha=.54
  if(o.showNumber&&o.layout!=='regular'){
   if(o.template==='us-fl'||o.template==='us-or')p.globalAlpha=.37
  }
  if(['us-wa','us-az','us-nv','us-ny','us-or','us-hi'].includes(o.template))
   p.clip(corners(11,radius-7))
  scenery(p,o)
  p.restore()
 }
 finish(p,o.template==='us-black')
 photo()
 rim(p,o,radius)
 inscriptions(p,o)
 drawSerial(p,o)
 if(o.fasteners)mounts(p,o.template)
 p.restore()
}
