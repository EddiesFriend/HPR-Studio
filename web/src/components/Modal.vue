<script setup lang="ts">
import {tr} from '../locale'
import {onMounted,onBeforeUnmount,ref,nextTick} from 'vue'
import {X} from 'lucide-vue-next'
const props=defineProps<{title:string,width?:number,locked?:boolean,compact?:boolean}>()
const emit=defineEmits<{close:[]}>()
const box=ref<HTMLElement>()
let previous:HTMLElement|null
function onKey(e:KeyboardEvent){
 if(Array.from(document.querySelectorAll('.scrim')).at(-1)!==box.value?.parentElement)return
 if(e.key==='Escape'){
  e.stopImmediatePropagation();e.preventDefault()
  if(!props.locked)emit('close')
 }
 if(e.key==='Tab'){
  const items=Array.from(box.value!.querySelectorAll<HTMLElement>('button:not([disabled]),input:not([disabled]),select,textarea,[tabindex="0"]')).filter(el=>el.getClientRects().length)
  if(!items.length)return
  const i=items.indexOf(document.activeElement as HTMLElement)
  if(i===-1||i===0&&e.shiftKey||i===items.length-1&&!e.shiftKey){
   e.preventDefault()
   ;(e.shiftKey?items.at(-1):items[0])?.focus()
  }
 }
}
onMounted(async()=>{
 previous=document.activeElement as HTMLElement
 document.addEventListener('keydown',onKey,true)
 await nextTick()
 ;(box.value?.querySelector<HTMLElement>('[autofocus]')||box.value)?.focus({preventScroll:true})
})
onBeforeUnmount(()=>{document.removeEventListener('keydown',onKey,true);previous?.focus({preventScroll:true})})
</script>
<template>
 <Teleport to="#layers">
  <div class="scrim" @click.self="!locked&&$emit('close')">
   <section ref="box" role="dialog" aria-modal="true" :aria-label="title" class="modal stack" :class="{compact}" :style="{width:(width||510)+'px'}" tabindex="-1">
    <div class="spread modal-heading"><h2 class="row"><slot name="icon"/>{{title}}</h2><button class="icon small" :title="tr('关闭  Esc')" :aria-label="tr('关闭')" :disabled="locked" @click="$emit('close')"><X/></button></div>
    <div class="modal-body scroll"><slot/></div>
    <footer v-if="$slots.actions" class="modal-footer row"><slot name="actions"/></footer>
   </section>
  </div>
 </Teleport>
</template>
<style>
.scrim{position:fixed;inset:0;z-index:50;background:#03040699;display:grid;place-items:center;padding:26px 20px;animation:fade var(--time)}
.modal{max-width:calc(100vw - 50px);max-height:calc(100vh - 52px);border:var(--rimline);background:var(--panel);border-radius:11px;gap:0;box-shadow:0 20px 90px #0009,0 2px 12px #0004;animation:scalein .19s var(--easing);outline:0}
.modal-heading{padding:17px 20px;flex:none}.modal-heading h2{font-size:1.15rem}
.modal-heading h2 svg{color:var(--brand);width:19px;height:19px}
.modal-body{padding:3px 21px 22px;user-select:text}
.modal-footer{padding:13px 20px;border-top:var(--line);justify-content:flex-end;background:#0001}
.modal.compact .modal-heading{display:none}
.modal.compact .modal-body{padding:0}
.modal label>span{font-size:.92rem;color:var(--muted);display:block;margin-bottom:7px}
@media(max-height:565px){
 .scrim:has(.intake){padding-block:8px}
 .modal:has(.intake){max-height:calc(100vh - 16px)}
 .modal:has(.intake) .modal-heading,.modal:has(.intake) .modal-footer{padding-block:8px}
 .modal-body:has(.intake){padding-bottom:10px}
}
</style>
