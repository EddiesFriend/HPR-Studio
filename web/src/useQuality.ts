import {computed,ref,shallowRef,watch,type ComputedRef} from 'vue'
import {api} from './api'
import type {GameDisplay,QualityPlan} from './quality'

// Only IDs, parameters and catalog hashes go over the local loopback.
// The planner uses the same transform as the encoder but never decodes an image.
export function useQuality(items:ComputedRef<object[]>){
 const plan=shallowRef<QualityPlan>(),error=ref(''),pending=ref(false),refresh=ref(0)
 let display:GameDisplay|undefined
 watch([items,refresh],([payload],_,cleanup)=>{
  error.value=''
  if(!payload.length){plan.value=undefined;pending.value=false;return}
  pending.value=true
  let valid=true
  const timer=setTimeout(async()=>{
   try{
    const result=await api<QualityPlan>('quality_plan',{items:payload,display})
    if(valid){
     plan.value=result
     if(result.display)display=result.display
    }
   }catch(e){
    if(valid){plan.value=undefined;error.value=(e as Error).message}
   }finally{if(valid)pending.value=false}
  },plan.value?85:0)
  cleanup(()=>{valid=false;clearTimeout(timer)})
 },{immediate:true})
 return {plan,error,pending,
  blocked:computed(()=>!!items.value.length&&(pending.value||!plan.value?.space.enough)),
  retry(){display=undefined;refresh.value++}}
}
