import {computed,ref,watchEffect} from 'vue'
import {uiEnglish,uiEnglishOne} from './uiEnglish'

export type Language='auto'|'zh'|'en'
export const isChinese=(locale:string)=>/^zh(?:[-_]|$)/i.test(locale)
// WebView's navigator.language can differ from Windows' display language.
// The desktop host supplies the user's Windows UI language before Vue mounts.
const host=new URLSearchParams(window.location.hash.slice(1))
const choice=host.get('choice')
export const systemLanguage=isChinese(host.get('ui')||navigator.language)?'zh':'en'
export const language=ref<Language>(choice==='zh'||choice==='en'?choice:'auto')
export const locale=computed(()=>language.value==='auto'?systemLanguage:language.value)
export const english=computed(()=>locale.value==='en')
watchEffect(()=>{document.documentElement.lang=english.value?'en':'zh-CN'})

export function tr(key:keyof typeof uiEnglish,quantity?:number):string{
 if(!english.value)return key
 return quantity===1?uiEnglishOne[key]??uiEnglish[key]:uiEnglish[key]
}
export const text=(zh:string,en:string)=>english.value?en:zh

