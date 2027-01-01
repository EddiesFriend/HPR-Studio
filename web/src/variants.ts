import {computed} from 'vue'
import {tr} from './locale'
import {basisName,files,hasChange,versionName,type Asset,type FileItem,type Variant} from './model'

// A video ID may have two different files. A single file must satisfy all
// predicates and supply the thumbnail, duration, actions and evidence label.
export function fileBasis(a:Asset,r:FileItem){
 if(a.basis==='game'&&a.kind==='video'&&!a.observation?.verifiedVariants?.includes(r.variant))return 'unchecked'
 return a.basis
}
export const evidenceLabel=(basis:string)=>basis==='unchecked'?tr('此目录未实测'):basisName[basis]||basis
export const folderQuery=(q:string):Variant|undefined=>{
 const dir=q.match(/(?:^|[\s/\\])movies(_4k)?(?=$|[\s/\\])/i)
 return dir?dir[1]?'4k':'std':undefined
}
export const stockDiff=()=>tr('接管前与清单不同'),stockUnknown=()=>tr('无清单依据')
export const states=computed(()=>[tr('已修改'),tr('待应用'),tr('未实测'),tr('游戏内实测'),tr('已收藏'),tr('外部改动'),tr('读取异常'),stockDiff(),stockUnknown(),tr('待识别'),tr('有备注'),tr('有标签')])

export function matchesState(a:Asset,r:FileItem,state:string){
 switch(state){
  case tr('已修改'):return hasChange(r)
  case tr('待应用'):return !!r.draft
  case tr('已收藏'):return !!a.note.favorite
  case tr('未实测'):return fileBasis(a,r)!=='game'
  case tr('游戏内实测'):return fileBasis(a,r)==='game'
  case tr('读取异常'):return !!(r.error||r.categoryIssue)
  case tr('外部改动'):return r.external
  case stockDiff():return !!r.baseline&&r.stock===false
  case stockUnknown():return !!r.baseline&&r.stock==null
  case tr('待识别'):return fileBasis(a,r)==='unidentified'
  case tr('有备注'):return !!a.note.note
  case tr('有标签'):return !!a.note.tags?.length
  default:return true
 }
}

export function chooseFile(a:Asset,state:string,edition:string,preferred:Variant,folder?:Variant,accept?:(r:FileItem)=>boolean){
 if(folder&&edition&&edition!==folder)return
 const required=(edition||folder) as Variant|undefined
 const first=a.files[required||preferred]
 const eligible=(r:FileItem)=>matchesState(a,r,state)&&(!accept||accept(r))
 if(first&&eligible(first))return first
 if(!required)return files(a).find(r=>r!==first&&eligible(r))
}

export function fileBadge(r:FileItem,compared:boolean){
 if(r.error||r.categoryIssue)return {name:tr('读取异常'),tone:'broken'}
 if(r.draft)return {name:tr('待应用'),tone:'draft'}
 if(r.external)return {name:tr('外部改动'),tone:'mod'}
 if(hasChange(r))return {name:r.modified?tr('已修改'):tr('图标已修改'),tone:'mod'}
 if(r.baseline&&r.stock===false)return {name:stockDiff(),tone:'prior'}
 if(r.baseline&&r.stock==null&&compared)return {name:stockUnknown(),tone:'unknown'}
}

export function fileDescription(a:Asset,r:FileItem){
 const list=[r.rel,evidenceLabel(fileBasis(a,r))]
 if(r.error||r.categoryIssue)list.push(tr('读取异常'))
 if(r.draft)list.push(tr('待应用'))
 if(r.external)list.push(tr('外部改动'))
 if(hasChange(r))list.push(tr('与接管前不同'))
 if(r.baseline)list.push(r.stock===false?stockDiff():r.stock===true?tr('接管前与清单一致'):stockUnknown())
 return list.join('  ·  ')
}
export function otherBadge(a:Asset,r:FileItem,compared:boolean){
 if(a.kind!=='video')return ''
 const other=a.files[r.variant==='std'?'4k':'std']
 const badge=other&&fileBadge(other,compared)
 return badge?versionName[other.variant]+tr(' 目录 · ')+badge.name:''
}
