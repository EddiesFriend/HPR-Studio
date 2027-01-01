// Local samples only. An approximate match never enters a design until selected.
export const baseColours=['#FFFFFF','#32E9D1','#2CFF29','#FF66CC','#A855F7','#ED311C']
export const alertColours=[
 '#FFFFFF','#FFF5D8','#FC8539','#42B4FF','#00CC00','#FF0000',
 '#A5E1FF','#E3F2FF','#FFEEBA','#000000','#0000FF','#6BDBFF','#213451',
 '#9FC6ED','#73B3EB','#5690C3','#E6EDF2','#0C4C7C','#505050','#D6ECFF'
]
// D65 sRGB to Oklab. Match appearance rather than distance between sRGB codes.
function lab(hex:string){
 const [r,g,b]=[1,3,5].map(i=>{
   const v=parseInt(hex.slice(i,i+2),16)/255
   return v<=.04045?v/12.92:((v+.055)/1.055)**2.4
 })
 const l=Math.cbrt(.4122214708*r+.5363325363*g+.0514459929*b)
 const m=Math.cbrt(.2119034982*r+.6806995451*g+.1073969566*b)
 const s=Math.cbrt(.0883024619*r+.2817188376*g+.6299787005*b)
 return [.2104542553*l+.793617785*m-.0040720468*s,
   1.9779984951*l-2.428592205*m+.4505937099*s,
   .0259040371*l+.7827717662*m-.808675766*s]
}
const samples=alertColours.map(lab)
export function closestAlert(hex:string){
 if(!/^#[0-9a-f]{6}$/i.test(hex))return ''
 const input=lab(hex)
 let i=0,delta=Infinity
 for(const [index,p] of samples.entries()){
   const diff=p.reduce((sum,c,j)=>sum+(c-input[j])**2,0)
   if(diff<delta){delta=diff;i=index}
 }
 return alertColours[i]
}
export function rememberColour(previous:string[],colour:string){
 if(!/^#[0-9A-F]{6}$/.test(colour))return previous
 return [colour,...previous.filter(c=>c!==colour)].slice(0,6)
}
