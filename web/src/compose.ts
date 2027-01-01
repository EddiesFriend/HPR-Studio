import type {CSSProperties} from 'vue'
import type {RenderParams,Info} from './model'

export function placement(src:number,dst:number,p:RenderParams,movie:boolean){
 let w=1,h=1
 if(p.fit!=='stretch'){
  w=(p.fit==='cover'?Math.max:Math.min)(1,src/dst)
  h=w*dst/src
 }
 w*=p.zoom;h*=p.zoom
 const x=movie?(1-w)*p.x:.5+p.x-w/2
 const y=movie?(1-h)*p.y:.5+p.y-h/2
 const style:CSSProperties={
  width:w*100+'%',height:h*100+'%',objectFit:'fill',
  left:x*100+'%',top:y*100+'%',right:'auto',bottom:'auto',
  transform:p.angle?'rotate('+p.angle+'deg)':'none',
  transformOrigin:'center'
 }
 return {style,w,h}
}
export function ratio(i:Info){
 return i.width*(i.pixel_aspect||1)/i.height
}
export function clip(n:number,min:number,max:number){return Math.max(min,Math.min(max,n))}
export function beginDrag(e:PointerEvent,move:(x:number,y:number)=>void){
 if(e.button!==0)return
 const target=e.currentTarget as HTMLElement
 const {width,height}=target.getBoundingClientRect()
 target.setPointerCapture(e.pointerId)
 const step=(event:PointerEvent)=>move((event.clientX-e.clientX)/width,(event.clientY-e.clientY)/height)
 target.addEventListener('pointermove',step)
 target.addEventListener('lostpointercapture',()=>target.removeEventListener('pointermove',step),{once:true})
}