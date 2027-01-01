import {localizeResponse,message} from './display'
import {tr} from './locale'
export type Result<T=unknown> = {ok:boolean;value:T;error?:string;conflict?:boolean}
export async function api<T=any>(action:string,data:object={}):Promise<T>{
  const response=await fetch('api',{method:'POST',priority:'high',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,data})})
  const result:Result<T>=await response.json()
  if(!result.ok)throw Object.assign(new Error(message(result.error||'')||tr('操作未完成')),{conflict:result.conflict})
  localizeResponse(action,result.value)
  return result.value
}
export const delay=(ms:number)=>new Promise<void>(resolve=>setTimeout(resolve,ms))
// Choose one of the cache sizes supported by the local thumbnail endpoint.
const widths=[128,224,320,480,640,720,960,1280,1600,1920,2048,2560,3840]
export function poster(key:string,variant:string,sha:string,width:number,from='current',options:Record<string,string>={}){
  return 'thumb?'+new URLSearchParams({key,variant,sha,width:String(widths.find(w=>w>=width)||2048),from,...options}).toString()
}
