import type {CSSProperties} from 'vue'
import type {Framing,Info,Library,FileItem} from './model'

export function matchedFrame(db:Library|null|undefined,f:FileItem,info?:Info){
 const frame=db?.framing?.[f.key+'.'+f.variant]
 return frame&&info&&frame.width===info.width&&frame.height===info.height?frame:undefined
}

function box(x:number,y:number,w:number,h:number): CSSProperties {
 return {left:(x*100)+'%',top:(y*100)+'%',width:(w*100)+'%',height:(h*100)+'%'}
}

// The 16:9 screen is the viewport. Scale the complete encoded raster behind it.
// Dragging remains relative to the aperture instead of the magnified viewport.
export function projection(frame?:Framing){
 if(!frame)return
 const [x,y,right,bottom]=frame.visible,w=right-x,h=bottom-y
 return box(-x/w,-y/h,1/w,1/h)
}

export function innerBox(frame?:Framing){
 if(!frame)return
 const [x,y,right,bottom]=frame.aperture
 return box(x/frame.width,y/frame.height,(right-x)/frame.width,(bottom-y)/frame.height)
}

export function dragScale(screen?:Framing,conform?:Framing){
 const [l,t,r,b]=screen?.visible??[0,0,1,1]
 if(!conform)return {u:r-l,v:b-t}
 const [ax,ay,bx,by]=conform.aperture
 return {u:(r-l)*conform.width/(bx-ax),v:(b-t)*conform.height/(by-ay)}
}
